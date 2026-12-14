"""Subtitulos (.srt y .vtt). A diferencia del .txt/.odt, aqui NO se unen las frases del mismo hablante:
cada subtitulo conserva su tiempo. Las frases largas se parten en subtitulos de lectura comoda
(maximo 2 lineas de 42 caracteres y unos 7 segundos)."""
import bisect
import math
import textwrap

LINE_CHARS = 42
MAX_CHARS = LINE_CHARS * 2
MAX_SECONDS = 7.0
MIN_SECONDS = 0.5


def _stamp(seconds: float, sep: str) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, rest = divmod(ms, 3_600_000)
    m, rest = divmod(rest, 60_000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _chunks(text: str, parts: int) -> list[str]:
    """Reparte las palabras en al menos `parts` trozos, ninguno de mas de MAX_CHARS."""
    words = text.split()
    target = max(parts, math.ceil(len(text) / MAX_CHARS))
    per = max(1, math.ceil(len(words) / target))
    out, cur = [], []
    for w in words:
        too_long = cur and len(" ".join(cur + [w])) > MAX_CHARS
        if too_long or len(cur) >= per:
            out.append(" ".join(cur))
            cur = []
        cur.append(w)
    if cur:
        out.append(" ".join(cur))
    return out


def build_cues(segments: list[dict], speakers: list[str]) -> list[tuple[float, float, str]]:
    """[(inicio, fin, texto)] listo para escribir. El nombre del hablante sale cuando cambia."""
    cues: list[tuple[float, float, str]] = []
    last = object()
    for seg in segments:
        if seg.get("silence"):
            continue
        text = " ".join(seg["text"].split())
        if not text:
            continue
        start, end = float(seg["start"]), float(seg["end"])
        end = max(end, start + MIN_SECONDS)
        idx = seg.get("speaker")
        chunks = _chunks(text, math.ceil((end - start) / MAX_SECONDS))
        total = sum(len(c) for c in chunks)
        t = start
        for i, chunk in enumerate(chunks):
            t_end = end if i == len(chunks) - 1 else t + (end - start) * len(chunk) / total
            also = tuple(seg.get("also") or ())
            who = " + ".join([speakers[idx]] + [speakers[a] for a in also]) if idx is not None else ""
            label = f"{who}: " if idx is not None and (idx, also) != last and i == 0 else ""
            cues.append((t, t_end, "\n".join(textwrap.wrap(label + chunk, LINE_CHARS)) or chunk))
            t = t_end
        last = (idx, tuple(seg.get("also") or ()))
    return cues


def build_srt(segments, speakers) -> str:
    blocks = [f"{n}\n{_stamp(a, ',')} --> {_stamp(b, ',')}\n{text}" for n, (a, b, text) in
              enumerate(build_cues(segments, speakers), 1)]
    return "\n\n".join(blocks) + "\n"


def build_vtt(segments, speakers) -> str:
    blocks = [f"{_stamp(a, '.')} --> {_stamp(b, '.')}\n{text}" for a, b, text in build_cues(segments, speakers)]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + "\n"


class Track:
    """Subtitulos ordenados por inicio: dice cual toca en cada instante (para el reproductor)."""

    def __init__(self, cues):
        self.cues = sorted(cues)
        self.starts = [c[0] for c in self.cues]

    def __len__(self):
        return len(self.cues)

    def at(self, seconds: float) -> str:
        """Texto del subtitulo que esta activo en ese instante, o cadena vacia."""
        i = bisect.bisect_right(self.starts, seconds) - 1
        if i >= 0 and seconds < self.cues[i][1]:
            return self.cues[i][2]
        return ""
