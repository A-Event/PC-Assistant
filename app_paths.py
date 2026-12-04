"""Portable paths for PC Assistant user data."""
import os
from pathlib import Path


APP_DIRECTORY_NAME = "PC Assistant"


def get_app_data_dir():
    """Return a writable per-user data directory and create it."""
    if os.name == "nt":
        base = (
            os.environ.get("LOCALAPPDATA")
            or os.environ.get("APPDATA")
            or str(Path.home() / "AppData" / "Local")
        )
        directory = Path(base) / APP_DIRECTORY_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME")
        directory = (
            Path(base) / "pc-assistant"
            if base
            else Path.home() / ".local" / "share" / "pc-assistant"
        )

    try:
        directory.mkdir(parents=True, exist_ok=True)
        return directory
    except OSError:
        fallback = Path.home() / ".pc-assistant"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_database_path():
    return get_app_data_dir() / "pc_assistant.db"


def get_settings_path():
    return get_app_data_dir() / "settings.json"
