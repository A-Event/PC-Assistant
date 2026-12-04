"""Small, resilient user-preference storage."""
import json
import os
from pathlib import Path

from pc_assistant.app_paths import get_settings_path
from pc_assistant.explanation_styles import normalize_style


DEFAULT_SETTINGS = {
    "explanation_style": None,
}


def load_settings(path=None):
    target = Path(path) if path is not None else get_settings_path()
    settings = dict(DEFAULT_SETTINGS)

    try:
        with target.open("r", encoding="utf-8") as file:
            stored = json.load(file)
    except (OSError, ValueError, TypeError):
        return settings

    if isinstance(stored, dict):
        style = stored.get("explanation_style")
        if style is not None:
            settings["explanation_style"] = normalize_style(style)

    return settings


def save_settings(settings, path=None):
    """Atomically save supported settings; return False on storage errors."""
    target = Path(path) if path is not None else get_settings_path()

    if not isinstance(settings, dict):
        return False

    style = settings.get("explanation_style")
    payload = {
        "explanation_style": (
            normalize_style(style) if style is not None else None
        )
    }

    temporary = target.with_suffix(target.suffix + ".tmp")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, target)
        return True
    except OSError:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return False
