"""Formato de las copias de recuperacion: un .txt que cualquiera puede abrir y leer,
y que la app sabe volver a cargar tal cual (cada linea es una frase con sus tiempos y su hablante)."""
import json
import os
import re
from pathlib import Path

HEADER = "# Scriba · copia de recuperación (texto plano: se puede abrir con cualquier editor)"
# Cabeceras que se aceptan al leer: la actual y la de antes de llamarse Scriba (copias antiguas, de Sonora y de Lector de audios).
KNOWN_HEADERS = ("# Scriba", "# Sonora", "# Lector de audios")
_TS = r"(\d+):(\d\d):(\d\d(?:\.\d+)?)"
# «(#1) Ana: texto» con hablante; «(#-): texto» sin hablante (antes «(#-) Sin asignar: texto», que se sigue leyendo).
_LINE = re.compile(rf"^\[{_TS} - {_TS}\] \(#(\d|-)((?:\+\d)*)\)(: | )(.*)$")


def write_atomic(path: Path, text: str) -> None:
    """Escribe el fichero entero o nada: si algo falla a medias, la copia anterior sigue intacta."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def fmt_ts(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:05.2f}"


def _secs(h, m, s) -> float:
    return int(h) * 3600 + int(m) * 60 + float(s)


def dumps(audio: str, saved_at: str, exported: bool, offered: bool, speakers: list, segments: list,
          complete=None) -> str:
    """complete: True si la transcripcion llego al final, False si quedo a medias (se puede continuar), None si no se sabe."""
    out = [
        HEADER,
        f"# audio: {audio}",
        f"# guardado: {saved_at}",
        f"# exportado: {'si' if exported else 'no'}",
        f"# avisado: {'si' if offered else 'no'}",
        f"# hablantes: {json.dumps(speakers, ensure_ascii=False)}",
    ]
    if complete is not None:
        out.append(f"# completa: {'si' if complete else 'no (se puede continuar desde la ultima frase)'}")
    out += [
        "# Cada linea siguiente es una frase: [inicio - fin] (#numero de hablante, +otros que tambien hablan) Nombre: texto;",
        "# sin hablante: [inicio - fin] (#-): texto",
        "# Para recuperarla: en la app, «Recuperar archivos».",
        "",
    ]
    for seg in segments:
        if seg.get("silence"):
            continue
        idx = seg.get("speaker")
        text = " ".join(str(seg["text"]).split())
        span = f"[{fmt_ts(seg['start'])} - {fmt_ts(seg['end'])}]"
        if idx is None:
            out.append(f"{span} (#-): {text}")
            continue
        tag = str(idx + 1) + "".join(f"+{a + 1}" for a in seg.get("also") or [])
        out.append(f"{span} (#{tag}) {speakers[idx]}: {text}")
    return "\n".join(out) + "\n"


def loads(text: str) -> dict:
    lines = text.splitlines()
    if not lines or not lines[0].startswith(KNOWN_HEADERS):
        raise ValueError("no es una copia de Scriba (ni de Sonora ni de Lector de audios)")
    meta: dict[str, str] = {}
    for ln in lines:
        m = re.match(r"^# (audio|guardado|exportado|avisado|hablantes|completa): (.*)$", ln)
        if m:
            meta[m.group(1)] = m.group(2)
    speakers = json.loads(meta.get("hablantes", "[]"))
    segments = []
    for ln in lines:
        m = _LINE.match(ln)
        if not m:
            continue
        g = m.groups()
        tag, extra, sep, rest = g[6], g[7], g[8], g[9]
        idx = None if tag == "-" else int(tag) - 1
        also = [int(x) - 1 for x in extra.split("+") if x]
        if sep == ": ":                      # sin hablante: «(#-): texto»
            body = rest
        else:                                # «(#1) Ana: texto» o el antiguo «(#-) Sin asignar: texto»
            name = speakers[idx] if idx is not None and idx < len(speakers) else "Sin asignar"
            prefix = f"{name}: "
            body = rest[len(prefix):] if rest.startswith(prefix) else rest.partition(": ")[2]
        seg = {"start": _secs(*g[0:3]), "end": _secs(*g[3:6]), "text": body, "speaker": idx}
        if also:
            seg["also"] = also
        segments.append(seg)
    return {
        "audio": meta.get("audio", ""),
        "saved_at": meta.get("guardado", ""),
        "exported": meta.get("exportado") == "si",
        "offered": meta.get("avisado") == "si",
        "complete": None if "completa" not in meta else meta["completa"].startswith("si"),
        "speakers": speakers,
        "segments": segments,
    }
