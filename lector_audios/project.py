"""Copia de la revision junto al audio (texto plano .recuperable.txt) para no perder el trabajo."""
import json
from datetime import datetime
from pathlib import Path

from . import textfile

MAX_SPEAKERS = 9


def session_path(audio_path: str) -> Path:
    p = Path(audio_path)
    return p.with_name(p.name + ".recuperable.txt")


def _legacy_path(audio_path: str) -> Path:
    p = Path(audio_path)
    return p.with_name(p.name + ".transcripcion.json")   # formato de versiones anteriores


def default_speakers() -> list[str]:
    return [f"Hablante {i}" for i in range(1, MAX_SPEAKERS + 1)]


def save_session(audio_path: str, speakers: list[str], segments: list[dict], complete=None) -> None:
    """complete=None: se conserva lo que dijera la copia (p. ej. al guardar desde el reproductor)."""
    if complete is None:
        complete = session_complete(audio_path)
    text = textfile.dumps(str(Path(audio_path).resolve()), datetime.now().isoformat(timespec="seconds"),
                          False, False, speakers, segments, complete)
    textfile.write_atomic(session_path(audio_path), text)


def session_complete(audio_path: str):
    """True si la transcripcion guardada llego al final, False si quedo a medias, None si no se sabe (copias antiguas)."""
    try:
        p = session_path(audio_path)
        return textfile.loads(p.read_text(encoding="utf-8")).get("complete") if p.exists() else None
    except (OSError, ValueError):
        return None


def load_session(audio_path: str):
    try:
        p = session_path(audio_path)
        if p.exists():
            data = textfile.loads(p.read_text(encoding="utf-8"))
        else:
            old = _legacy_path(audio_path)
            if not old.exists():
                return None
            data = json.loads(old.read_text(encoding="utf-8"))
        speakers = (data.get("speakers") or default_speakers()) + default_speakers()
        return speakers[:MAX_SPEAKERS], data.get("segments", [])
    except (OSError, ValueError):
        return None
