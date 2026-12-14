"""Busqueda de palabras y frases: sin distinguir mayusculas ni tildes ("cancion" encuentra "canción")."""
import unicodedata


def _norm_map(text: str):
    """Texto normalizado y, para cada caracter normalizado, su posicion en el original."""
    out, mp = [], []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFD", ch):
            if unicodedata.combining(c):
                continue
            for lc in c.lower():
                out.append(lc)
                mp.append(i)
    return "".join(out), mp


def normalize(query: str) -> str:
    return " ".join(_norm_map(query)[0].split())


def find_ranges(text: str, query_norm: str) -> list[tuple[int, int]]:
    """Posiciones (inicio, fin) de cada coincidencia, sobre el texto original."""
    if not query_norm:
        return []
    norm, mp = _norm_map(text)
    res, start = [], 0
    while True:
        k = norm.find(query_norm, start)
        if k < 0:
            break
        end = k + len(query_norm)
        res.append((mp[k], mp[end - 1] + 1))
        start = end
    return res
