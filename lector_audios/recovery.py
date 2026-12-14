"""Copias de recuperacion en texto plano (.txt) en %APPDATA%: la transcripcion se guarda aparte
para no perderla si se cierra la app por error o se va la luz. Nunca se borra nada solo."""
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from . import settings, textfile


def folder() -> Path:
    d = settings.data_dir() / "recuperacion"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key(audio_path: str) -> str:
    norm = os.path.normcase(os.path.abspath(audio_path))
    h = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:8]
    stem = "".join(ch if ch.isalnum() or ch in " ._-" else "_" for ch in Path(audio_path).stem)[:50]
    return f"{stem}_{h}"


def _file(audio_path: str) -> Path:
    return folder() / f"{_key(audio_path)}.txt"


def _dump(path: Path, data: dict) -> None:
    if path.suffix == ".json":      # copia antigua: se conserva en su formato
        text = json.dumps(data, ensure_ascii=False, indent=1)
    else:
        text = textfile.dumps(data["audio"], data["saved_at"], data["exported"], data.get("offered", False),
                              data["speakers"], data["segments"], data.get("complete"))
    textfile.write_atomic(path, text)


def write(audio_path: str, speakers: list, segments: list, exported: bool = False, complete=None):
    """complete=None: se conserva lo que dijera la copia anterior (terminada o a medias)."""
    if not segments:
        return None
    path = _file(audio_path)
    if complete is None and path.exists():
        complete = (_read(path) or {}).get("complete")
    _dump(path, {
        "audio": os.path.abspath(audio_path),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "exported": exported,
        "offered": False,
        "speakers": speakers,
        "segments": segments,
        "complete": complete,
    })
    return path


def _read(path: Path):
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw) if path.suffix == ".json" else textfile.loads(raw)
        data["file"] = str(path)
        data["audio_name"] = Path(data["audio"]).name
        data["count"] = len(data["segments"])
        return data
    except (OSError, ValueError, KeyError):
        return None


def get(audio_path: str):
    for p in (_file(audio_path), folder() / f"{_key(audio_path)}.json"):
        if p.exists():
            return _read(p)
    return None


def list_entries() -> list[dict]:
    paths = list(folder().glob("*.txt"))
    have = {p.stem for p in paths}
    paths += [p for p in folder().glob("*.json") if p.stem not in have]   # antiguas, si no hay una nueva
    items = [x for x in (_read(p) for p in paths) if x]
    return sorted(items, key=lambda x: x.get("saved_at", ""), reverse=True)


def update_flags(file: str, **flags) -> None:
    p = Path(file)
    data = _read(p)
    if not data:
        return
    for k in ("file", "audio_name", "count"):
        data.pop(k, None)
    data.update(flags)
    _dump(p, data)


def delete(file: str) -> None:
    Path(file).unlink(missing_ok=True)


def pending() -> list[dict]:
    return [e for e in list_entries() if not e.get("exported")]


def pretty_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if dt.date() == datetime.now().date():
        return f"hoy {dt:%H:%M}"
    return f"{dt:%d/%m/%Y %H:%M}"
