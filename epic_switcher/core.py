"""LÃ³gica del switcher: perfiles, detecciÃ³n de la cuenta activa, cambio y control del launcher.

Nunca se lee ni se registra el contenido del token: solo se copian archivos.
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

from . import paths

LAUNCHER_PROCESSES = ("EpicGamesLauncher.exe", "EpicWebHelper.exe")
MAX_BACKUPS = 5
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


# ---------------------------------------------------------------- cuenta activa

def current_account() -> dict | None:
    """Devuelve {email, display_name} de la sesiÃ³n activa, o None."""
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
    """Copia src sobre dst: primero a un temporal y despuÃ©s lo intercambia."""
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
        raise NoActiveSession("No hay ninguna sesiÃ³n de Epic activa.")
    pid = profile_id_for(acc["email"], acc["display_name"])
    profiles = list_profiles()
    existing = next((p for p in profiles if p.id == pid), None)
    _replace_dir(paths.auth_dir(), paths.profiles_dir() / pid / "auth")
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
    for old in sorted(p for p in root.iterdir() if p.is_dir())[:-MAX_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
    return dst


# ---------------------------------------------------------------- launcher

def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, creationflags=_NO_WINDOW)


def is_launcher_running() -> bool:
    for name in LAUNCHER_PROCESSES:
        out = _run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH", "/FO", "CSV"]).stdout
        if name.lower() in out.lower():
            return True
    return False


def close_launcher(timeout: float = 15) -> None:
    if not is_launcher_running():
        return
    for name in LAUNCHER_PROCESSES:
        _run(["taskkill", "/IM", name])
    deadline = time.monotonic() + timeout / 2
    while time.monotonic() < deadline:
        if not is_launcher_running():
            return
        time.sleep(0.5)
    for name in LAUNCHER_PROCESSES:
        _run(["taskkill", "/IM", name, "/F"])
    deadline = time.monotonic() + timeout / 2
    while time.monotonic() < deadline:
        if not is_launcher_running():
            time.sleep(1)  # margen para que se liberen los archivos
            return
        time.sleep(0.5)
    raise SwitcherError("No se pudo cerrar el Epic Games Launcher.")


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
        save_current()


def switch_to(profile_id: str, launch: bool = True) -> Profile:
    profile = get_profile(profile_id)
    src = paths.profiles_dir() / profile_id / "auth"
    if not (src / "auth.json").is_file():
        raise SwitcherError(f"La copia de '{profile.name}' estÃ¡ incompleta; guÃ¡rdala de nuevo.")
    if active_profile_id() == profile_id:
        # Ya es la cuenta activa: su token en uso es mÃ¡s nuevo que la copia, no se toca.
        if launch and not is_launcher_running():
            launch_launcher()
        return profile
    close_launcher()
    _save_active_if_any()
    backup_auth()
    _replace_dir(src, paths.auth_dir())
    if launch:
        launch_launcher()
    return profile


def prepare_add_account(launch: bool = True) -> None:
    close_launcher()
    _save_active_if_any()
    backup_auth()
    auth = paths.auth_dir()
    if auth.exists():
        shutil.rmtree(auth)
    if launch:
        launch_launcher()
