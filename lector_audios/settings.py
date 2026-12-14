"""Preferencias del usuario (tema, modelo, si ya vio la bienvenida)."""
import json
import os
from pathlib import Path

from . import DATA_FOLDER


def data_dir() -> Path:
    """Carpeta de datos de la app para el usuario de Windows (preferencias, copias de recuperacion)."""
    d = Path(os.environ.get("APPDATA") or Path.home()) / DATA_FOLDER   # nombre antiguo a proposito (ver __init__.py)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(data: dict) -> None:
    try:
        _file().write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError:
        pass
