"""Resolución de rutas. Se evalúan en cada llamada para que las pruebas puedan sobrescribirlas."""
from __future__ import annotations

import os
from pathlib import Path

LAUNCHER_PROTOCOL = "com.epicgames.launcher://"


def _env_path(var: str) -> Path | None:
    value = os.environ.get(var)
    return Path(value) if value else None


def egl_dir() -> Path:
    return _env_path("EPIC_SWITCHER_EGL_DIR") or Path(os.environ["LOCALAPPDATA"]) / "com.epicgames.eglv2"


def auth_dir() -> Path:
    return egl_dir() / "auth"


def data_dir() -> Path:
    return _env_path("EPIC_SWITCHER_DATA_DIR") or Path(os.environ["APPDATA"]) / "EpicSwitcher"


def profiles_dir() -> Path:
    return data_dir() / "profiles"


def profiles_file() -> Path:
    return data_dir() / "profiles.json"


def backups_dir() -> Path:
    return data_dir() / "backups"


def launcher_exe() -> Path | None:
    """Ruta del ejecutable del launcher, o None (entonces se usa el protocolo)."""
    override = _env_path("EPIC_SWITCHER_LAUNCHER")
    if override:
        return override
    candidates = []
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Epic Games" / "Launcher" / "EpicGamesLauncher.exe")
    for pf in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(pf):
            candidates.append(
                Path(os.environ[pf]) / "Epic Games" / "Launcher" / "Portal" / "Binaries" / "Win64" / "EpicGamesLauncher.exe"
            )
    return next((c for c in candidates if c.is_file()), None)


# ---------------------------------------------------------------- Riot

def riot_client_dir() -> Path:
    return _env_path("EPIC_SWITCHER_RIOT_DIR") or Path(os.environ["LOCALAPPDATA"]) / "Riot Games" / "Riot Client"


def riot_settings_file() -> Path:
    """Archivo con la sesión persistida del Riot Client (cookies de 'Mantener sesión iniciada')."""
    return riot_client_dir() / "Data" / "RiotGamesPrivateSettings.yaml"


def riot_lockfile() -> Path:
    return riot_client_dir() / "Config" / "lockfile"


def riot_data_dir() -> Path:
    return data_dir() / "riot"


def riot_client_exe() -> Path | None:
    override = _env_path("EPIC_SWITCHER_RIOT_CLIENT")
    if override:
        return override
    candidates = []
    installs = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Riot Games" / "RiotClientInstalls.json"
    try:
        import json

        data = json.loads(installs.read_text(encoding="utf-8"))
        candidates += [Path(data[k]) for k in ("rc_default", "rc_live") if data.get(k)]
    except (OSError, ValueError):
        pass
    candidates.append(Path(r"C:\Riot Games\Riot Client\RiotClientServices.exe"))
    return next((c for c in candidates if c.is_file()), None)
