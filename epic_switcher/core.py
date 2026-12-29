"""Lógica del switcher: perfiles, detección de la cuenta activa, cambio y control del launcher.

La sesión de EGL v2 tiene dos partes y ambas se intercambian:
  - la carpeta auth\ (caché del access token + datos de la cuenta)
  - la credencial de Windows con el refresh token (la que usa Epic para restaurar la sesión)
Nunca se interpreta ni se registra el contenido de los tokens: solo se copian bytes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from . import paths, wincred

LAUNCHER_PROCESSES = ("EpicGamesLauncher.exe", "EpicWebHelper.exe")
MAX_BACKUPS = 5
CREDENTIAL_FILE = "credential.dpapi"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class SwitcherError(Exception):
    pass


class NoActiveSession(SwitcherError):
    pass


class ProfileNotFound(SwitcherError):
    pass


@dataclass
class Profile:
    id: str
    name: str
    email: str
    display_name: str
    saved_at: str
    account_key: str = ""  # identificador estable no sensible (Riot: hash del PUUID)


# ---------------------------------------------------------------- cuenta activa

def current_account() -> dict | None:
    """Devuelve {email, display_name} de la sesión activa, o None."""
    try:
        data = json.loads((paths.auth_dir() / "auth.json").read_text(encoding="utf-8"))
        info = data["prod"]["account_info"]
        email = info.get("email") or ""
        if not email:
            return None
        return {"email": email, "display_name": info.get("display_name") or email.split("@")[0]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def profile_id_for(email: str, display_name: str = "") -> str:
    base = display_name or email.split("@")[0]
    slug = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-") or "cuenta"
    return f"{slug}-{hashlib.sha1(email.lower().encode()).hexdigest()[:8]}"


# ---------------------------------------------------------------- credencial de Windows

def _cred_read() -> dict | None:
    return wincred.read()


def _cred_write(cred: dict) -> None:
    wincred.write(cred)


def _cred_delete() -> None:
    wincred.delete()


def _seal(cred: dict) -> bytes:
    return wincred.seal(cred)


def _unseal(data: bytes) -> dict:
    return wincred.unseal(data)


def _store_credential(dest_dir: Path) -> bool:
    """Guarda (cifrada) la credencial actual de Epic en dest_dir. Devuelve False si no existe."""
    cred = _cred_read()
    if cred is None:
        return False
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest_dir / (CREDENTIAL_FILE + ".tmp")
    tmp.write_bytes(_seal(cred))
    os.replace(tmp, dest_dir / CREDENTIAL_FILE)
    return True


def profile_is_complete(profile_id: str) -> bool:
    d = paths.profiles_dir() / profile_id
    return (d / "auth" / "auth.json").is_file() and (d / CREDENTIAL_FILE).is_file()


# ---------------------------------------------------------------- perfiles

def list_profiles() -> list[Profile]:
    try:
        raw = json.loads(paths.profiles_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Profile(**p) for p in raw if isinstance(p, dict)]


def _write_profiles(profiles: list[Profile]) -> None:
    f = paths.profiles_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps([asdict(p) for p in profiles], indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def get_profile(profile_id: str) -> Profile:
    for p in list_profiles():
        if p.id == profile_id:
            return p
    raise ProfileNotFound(profile_id)


def active_profile_id() -> str | None:
    acc = current_account()
    if not acc:
        return None
    email = acc["email"].lower()
    return next((p.id for p in list_profiles() if p.email.lower() == email), None)


def _replace_dir(src: Path, dst: Path) -> None:
    """Copia src sobre dst: primero a un temporal y después lo intercambia."""
    tmp = dst.with_name(dst.name + ".tmp")
    old = dst.with_name(dst.name + ".old")
    for leftover in (tmp, old):
        if leftover.exists():
            shutil.rmtree(leftover)
    shutil.copytree(src, tmp)
    if dst.exists():
        os.replace(dst, old)
    os.replace(tmp, dst)
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)


def save_current(name: str | None = None) -> Profile:
    acc = current_account()
    if not acc:
        raise NoActiveSession("No hay ninguna sesión de Epic activa.")
    pid = profile_id_for(acc["email"], acc["display_name"])
    profiles = list_profiles()
    existing = next((p for p in profiles if p.id == pid), None)
    if _cred_read() is None:
        raise NoActiveSession(
            "Epic no tiene la sesión guardada en el Administrador de credenciales. "
            "Abre Epic, inicia sesión y vuelve a intentarlo."
        )
    _replace_dir(paths.auth_dir(), paths.profiles_dir() / pid / "auth")
    _store_credential(paths.profiles_dir() / pid)
    now = datetime.now().isoformat(timespec="seconds")
    if existing:
        existing.saved_at = now
        existing.display_name = acc["display_name"]
        if name:
            existing.name = name
        profile = existing
    else:
        profile = Profile(pid, name or acc["display_name"], acc["email"], acc["display_name"], now)
        profiles.append(profile)
    _write_profiles(profiles)
    return profile


def rename_profile(profile_id: str, name: str) -> None:
    profiles = list_profiles()
    for p in profiles:
        if p.id == profile_id:
            p.name = name.strip() or p.name
            _write_profiles(profiles)
            return
    raise ProfileNotFound(profile_id)


def delete_profile(profile_id: str) -> None:
    profiles = list_profiles()
    remaining = [p for p in profiles if p.id != profile_id]
    if len(remaining) == len(profiles):
        raise ProfileNotFound(profile_id)
    shutil.rmtree(paths.profiles_dir() / profile_id, ignore_errors=True)
    _write_profiles(remaining)


# ---------------------------------------------------------------- backups

def backup_auth() -> Path | None:
    src = paths.auth_dir()
    if not src.exists():
        return None
    root = paths.backups_dir()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dst = root / stamp
    shutil.copytree(src, dst / "auth")
    _store_credential(dst)
    for old in sorted(p for p in root.iterdir() if p.is_dir())[:-MAX_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
    return dst


# ---------------------------------------------------------------- launcher

def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, creationflags=_NO_WINDOW)


def running_processes(names) -> list[str]:
    """Nombres (de `names`) que están en ejecución. Una sola llamada a tasklist."""
    out = _run(["tasklist", "/NH", "/FO", "CSV"]).stdout.lower()
    running = {line.split('","')[0].strip('"') for line in out.splitlines() if line.startswith('"')}
    return [n for n in names if n.lower() in running]


def close_processes(names, label: str, timeout: float = 15) -> None:
    """Cierra los procesos por nombre (sin /T: no mata hijos como juegos lanzados desde ellos)."""
    if not running_processes(names):
        return
    for force in (False, True):
        for name in running_processes(names):
            _run(["taskkill", "/IM", name] + (["/F"] if force else []))
        deadline = time.monotonic() + timeout / 2
        while time.monotonic() < deadline:
            if not running_processes(names):
                time.sleep(1)  # margen para que se liberen los archivos
                return
            time.sleep(0.5)
    raise SwitcherError(f"No se pudo cerrar {label}.")


def is_launcher_running() -> bool:
    return bool(running_processes(LAUNCHER_PROCESSES))


def close_launcher(timeout: float = 15) -> None:
    close_processes(LAUNCHER_PROCESSES, "el Epic Games Launcher", timeout)


def launch_launcher() -> None:
    exe = paths.launcher_exe()
    if exe:
        subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=_NO_WINDOW)
    else:
        os.startfile(paths.LAUNCHER_PROTOCOL)  # type: ignore[attr-defined]


# ---------------------------------------------------------------- operaciones

def _save_active_if_any() -> None:
    """Guarda la cuenta activa (los tokens rotan) para no perderla al cambiar."""
    if current_account():
        try:
            save_current()
        except NoActiveSession:
            pass  # sin credencial no hay sesión restaurable que guardar; el backup la conserva


def switch_to(profile_id: str, launch: bool = True) -> Profile:
    profile = get_profile(profile_id)
    pdir = paths.profiles_dir() / profile_id
    src = pdir / "auth"
    if not profile_is_complete(profile_id):
        raise SwitcherError(
            f"La copia de '{profile.name}' está incompleta (se guardó con una versión anterior). "
            "Inicia sesión con esa cuenta en Epic y pulsa 'Guardar cuenta actual'."
        )
    target_cred = _unseal((pdir / CREDENTIAL_FILE).read_bytes())  # falla antes de tocar nada
    if active_profile_id() == profile_id:
        # Ya es la cuenta activa: su token en uso es más nuevo que la copia, no se toca.
        if launch and not is_launcher_running():
            launch_launcher()
        return profile
    close_launcher()
    _save_active_if_any()
    backup_auth()
    _cred_write(target_cred)
    _replace_dir(src, paths.auth_dir())
    if launch:
        launch_launcher()
    return profile


def prepare_add_account(launch: bool = True) -> None:
    close_launcher()
    _save_active_if_any()
    backup_auth()
    _cred_delete()  # solo en local: no cierra la sesión en el servidor
    auth = paths.auth_dir()
    if auth.exists():
        shutil.rmtree(auth)
    if launch:
        launch_launcher()
