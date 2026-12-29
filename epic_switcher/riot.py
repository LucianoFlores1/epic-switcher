"""Cambio de cuenta del Riot Client (VALORANT, League of Legends, TFT, 2XKO...).

Con "Mantener sesión iniciada", el Riot Client guarda la sesión en
%LOCALAPPDATA%\\Riot Games\\Riot Client\\Data\\RiotGamesPrivateSettings.yaml:
  - formato actual: bloque `psl: authorization: riot-client:` con id_token y refresh_token
  - formato antiguo: bloque `riot-login: persist:` con las cookies de sesión
Sin esa casilla, la sesión vive solo en memoria (persistLogin=false) y no hay nada que guardar.

Para cambiar: cerrar el cliente y los juegos, poner el archivo de la cuenta elegida y abrir el cliente.
Nunca se muestran ni registran los tokens: la cuenta se identifica por un hash del PUUID.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import urllib.request
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from . import paths
from .core import NoActiveSession, Profile, ProfileNotFound, SwitcherError, close_processes, running_processes

SESSION_FILE = "RiotGamesPrivateSettings.yaml"
MAX_BACKUPS = 5

CLIENT_PROCESSES = (
    "RiotClientServices.exe",
    "Riot Client.exe",
    "RiotClientUx.exe",
    "RiotClientUxRender.exe",
)
GAME_PROCESSES = (
    "VALORANT.exe",
    "VALORANT-Win64-Shipping.exe",
    "LeagueClient.exe",
    "LeagueClientUx.exe",
    "LeagueClientUxRender.exe",
    "League of Legends.exe",
)
ALL_PROCESSES = GAME_PROCESSES + CLIENT_PROCESSES

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TOP_LEVEL = re.compile(r"^\S[^:\n]*:", re.M)


# ---------------------------------------------------------------- lectura del archivo de sesión

def _top_block(text: str, name: str) -> str:
    """Texto del bloque de nivel superior `name:` (vacío si no existe)."""
    m = re.search(rf"^{re.escape(name)}:[^\n]*\n", text, re.M)
    if not m:
        return ""
    nxt = _TOP_LEVEL.search(text, m.end())
    return text[m.start(): nxt.start() if nxt else len(text)]


def _riot_login_block(text: str) -> str:
    return _top_block(text, "riot-login")


def _psl_block(text: str) -> str:
    return _top_block(text, "psl")


def _has_psl_session(text: str) -> bool:
    """Formato actual del cliente: psl.authorization.riot-client con refresh_token."""
    return bool(re.search(r'^\s+refresh_token:\s*"?[A-Za-z0-9_\-]', _psl_block(text), re.M))


def _has_legacy_session(text: str) -> bool:
    """Formato antiguo: riot-login.persist con cookies."""
    block = _riot_login_block(text)
    return bool(block) and not re.search(r"^\s+persist:\s*(null|~)\s*$", block, re.M)


def _has_session(text: str) -> bool:
    return _has_psl_session(text) or _has_legacy_session(text)


def _cookie(text: str, name: str) -> str | None:
    """Valor de la cookie `name` dentro de riot-login (lista de entradas con name:/value:)."""
    for item in re.split(r"\n\s*-\s+", _riot_login_block(text)):
        n = re.search(r'^\s*name:\s*"?([^"\n]+?)"?\s*$', item, re.M)
        v = re.search(r'^\s*value:\s*"?([^"\n]+?)"?\s*$', item, re.M)
        if n and v and n.group(1) == name:
            return v.group(1)
    return None


def _id_token_claims(text: str) -> dict:
    """Claims (sin verificar firma) del id_token guardado en psl. Solo se usan sub y el Riot ID."""
    m = re.search(r'^\s+id_token:\s*"?([A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]*)', _psl_block(text), re.M)
    if not m:
        return {}
    payload = m.group(1).split(".")[1]
    try:
        return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (ValueError, TypeError):
        return {}


def _puuid(text: str) -> str | None:
    if _has_psl_session(text):
        sub = _id_token_claims(text).get("sub")
        if sub:
            return sub
    if _has_legacy_session(text):
        return _cookie(text, "sub")
    return None


def riot_id_from_text(text: str) -> str | None:
    acct = _id_token_claims(text).get("acct") or {}
    name, tag = acct.get("game_name"), acct.get("tag_line")
    return (f"{name}#{tag}" if tag else name) if name else None


def account_key_from_text(text: str) -> str | None:
    """Identificador estable de la cuenta: hash del PUUID. Nunca el valor en claro."""
    sub = _puuid(text)
    return hashlib.sha256(sub.encode()).hexdigest()[:16] if sub else None


def _read_session_text() -> str | None:
    try:
        return paths.riot_settings_file().read_text(encoding="utf-8")
    except OSError:
        return None


def current_account() -> dict | None:
    """{key, display_name} de la sesión guardada por el cliente, o None."""
    text = _read_session_text()
    key = account_key_from_text(text) if text else None
    return {"key": key, "display_name": riot_id_from_text(text) or ""} if key else None


def clear_session_text(text: str) -> str:
    """Quita la sesión guardada (psl y riot-login) conservando el resto (p. ej. el id de dispositivo)."""
    for name, empty in (("psl", "psl:\n    authorization:\n        riot-client: null\n"),
                        ("riot-login", "riot-login:\n    persist: null\n")):
        block = _top_block(text, name)
        text = text.replace(block, empty) if block else text.rstrip("\n") + "\n" + empty
    return text


# ---------------------------------------------------------------- nombre (Riot ID) por la API local

def _local_get(path: str, timeout: float = 3):
    """GET a la API local del Riot Client (datos del lockfile). Devuelve el JSON o None."""
    try:
        parts = paths.riot_lockfile().read_text(encoding="utf-8").strip().split(":")
        port, password, proto = parts[2], parts[3], parts[4]
    except (OSError, IndexError):
        return None
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # certificado autofirmado del cliente local
    auth = base64.b64encode(f"riot:{password}".encode()).decode()
    req = urllib.request.Request(f"{proto}://127.0.0.1:{port}{path}", headers={"Authorization": f"Basic {auth}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return json.loads(r.read().decode())
    except (OSError, ValueError):
        return None


def session_status() -> str:
    """'saved' (sesión guardada en disco), 'not_saved' (abierta pero sin 'Mantener sesión iniciada'),
    'logged_out' (cliente abierto sin sesión) o 'closed' (cliente cerrado)."""
    if current_account():
        return "saved"
    data = _local_get("/rso-auth/v1/session")
    if not isinstance(data, dict):
        return "closed" if not running_processes(CLIENT_PROCESSES) else "logged_out"
    if data.get("type") == "authenticated" and not data.get("persistLogin"):
        return "not_saved"
    return "logged_out"


def fetch_riot_id(timeout: float = 3) -> str | None:
    """Riot ID (nombre#tag) de la sesión abierta, vía la API local del cliente. None si no está disponible."""
    for path in ("/player-account/aliases/v1/active", "/riot-client-auth/v1/userinfo"):
        data = _local_get(path, timeout)
        if not isinstance(data, dict):
            continue
        if isinstance(data, dict) and isinstance(data.get("userInfo"), str):
            try:
                data = json.loads(data["userInfo"]).get("acct", {})
            except ValueError:
                continue
        name, tag = data.get("game_name"), data.get("tag_line")
        if name:
            return f"{name}#{tag}" if tag else name
    return None


# ---------------------------------------------------------------- perfiles

def _profiles_file() -> Path:
    return paths.riot_data_dir() / "profiles.json"


def _profile_dir(profile_id: str) -> Path:
    return paths.riot_data_dir() / "profiles" / profile_id


def list_profiles() -> list[Profile]:
    try:
        raw = json.loads(_profiles_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [Profile(**p) for p in raw if isinstance(p, dict)]


def _write_profiles(profiles: list[Profile]) -> None:
    f = _profiles_file()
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
    return next((p.id for p in list_profiles() if p.account_key == acc["key"]), None)


def profile_is_complete(profile_id: str) -> bool:
    return (_profile_dir(profile_id) / SESSION_FILE).is_file()


def _atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def save_current(name: str | None = None) -> Profile:
    text = _read_session_text()
    if not text or not _has_session(text):
        raise NoActiveSession(
            "El Riot Client no tiene una sesión guardada. Inicia sesión marcando "
            "'Mantener sesión iniciada' y vuelve a intentarlo."
        )
    key = account_key_from_text(text)
    if not key:
        raise SwitcherError("No se pudo identificar la cuenta de Riot de la sesión actual.")
    pid = f"riot-{key[:10]}"
    profiles = list_profiles()
    existing = next((p for p in profiles if p.id == pid), None)
    _atomic_copy(paths.riot_settings_file(), _profile_dir(pid) / SESSION_FILE)
    riot_id = riot_id_from_text(text) or (fetch_riot_id() if running_processes(CLIENT_PROCESSES) else None)
    now = datetime.now().isoformat(timespec="seconds")
    if existing:
        existing.saved_at = now
        if riot_id:
            existing.display_name = riot_id
        if name:
            existing.name = name
        profile = existing
    else:
        default = riot_id or f"Cuenta Riot {len(profiles) + 1}"
        profile = Profile(pid, name or default, "", riot_id or "", now, account_key=key)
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
    shutil.rmtree(_profile_dir(profile_id), ignore_errors=True)
    _write_profiles(remaining)


def backup_session() -> Path | None:
    src = paths.riot_settings_file()
    if not src.is_file():
        return None
    root = paths.riot_data_dir() / "backups"
    dst = root / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    _atomic_copy(src, dst / SESSION_FILE)
    for old in sorted(p for p in root.iterdir() if p.is_dir())[:-MAX_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
    return dst


# ---------------------------------------------------------------- cliente

def running_games() -> list[str]:
    return running_processes(GAME_PROCESSES)


def is_client_running() -> bool:
    return bool(running_processes(ALL_PROCESSES))


def close_client(timeout: float = 20) -> None:
    close_processes(ALL_PROCESSES, "el Riot Client", timeout)


def launch_client() -> None:
    exe = paths.riot_client_exe()
    if not exe:
        raise SwitcherError("No se encontró el Riot Client (RiotClientServices.exe).")
    # ShellExecute (como un doble clic): RiotClientServices.exe puede requerir elevación y
    # subprocess.Popen falla en ese caso con WinError 740.
    os.startfile(str(exe))  # type: ignore[attr-defined]


# ---------------------------------------------------------------- operaciones

def _save_active_if_any() -> None:
    if current_account():
        save_current()


def switch_to(profile_id: str, launch: bool = True) -> Profile:
    profile = get_profile(profile_id)
    src = _profile_dir(profile_id) / SESSION_FILE
    if not src.is_file():
        raise SwitcherError(f"La copia de '{profile.name}' no existe; inicia sesión con ella y guárdala de nuevo.")
    if active_profile_id() == profile_id:
        if launch and not is_client_running():
            launch_client()
        return profile
    close_client()
    _save_active_if_any()
    backup_session()
    _atomic_copy(src, paths.riot_settings_file())
    if launch:
        launch_client()
    return profile


def prepare_add_account(launch: bool = True) -> None:
    close_client()
    _save_active_if_any()
    backup_session()
    f = paths.riot_settings_file()
    text = _read_session_text()
    if text is not None:
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(clear_session_text(text), encoding="utf-8")
        os.replace(tmp, f)
    if launch:
        launch_client()
