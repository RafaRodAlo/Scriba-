"""Genera el logo final de Scriba (C2: S de barras de onda con estela) y sus variantes."""
from PySide6.QtGui import QPainterPath, QPainterPathStroker
from PySide6.QtCore import Qt, QPointF

DEFS = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#3D8BFF"/><stop offset="1" stop-color="#1A47D1"/></linearGradient></defs>')
TILE = '<rect x="8" y="8" width="240" height="240" rx="56" fill="url(#g)"/>'
SKEW = 'transform="translate(128 128) skewX(-12) translate(-128 -128)"'
CURVE = [(166,62,140,54,120,56),(92,58,78,80,86,100),(94,118,122,122,138,128),
         (160,136,178,150,172,172),(166,196,138,202,116,200),(96,198,84,188,78,174)]

def s_path(dx):
    p = QPainterPath(); p.moveTo(176+dx, 86)
    for c in CURVE: p.cubicTo(c[0]+dx, c[1], c[2]+dx, c[3], c[4]+dx, c[5])
    return p

def s_outline(dx, width=36):
    st = QPainterPathStroker(); st.setWidth(width); st.setCapStyle(Qt.RoundCap); st.setJoinStyle(Qt.RoundJoin)
    return st.createStroke(s_path(dx)).simplified()

def vbars(outline, color, pitch=14, w=9, fade=True, min_op=0.45):
    b = outline.boundingRect(); lo, hi = b.left(), b.right()
    n = int((hi - lo) // pitch) + 1; start = (lo + hi) / 2 - (n - 1) * pitch / 2
    out = ""
    for i in range(n):
        x = start + i * pitch; op = min_op + (1 - min_op) * (x - lo) / (hi - lo) if fade else 1
        run = None; t = 0.0
        while t <= 256:
            inside = outline.contains(QPointF(x, t))
            if inside and run is None: run = t
            if not inside and run is not None:
                if t - run >= w:
                    out += (f'<rect x="{x-w/2:.1f}" y="{run:.1f}" width="{w}" height="{t-run:.1f}" rx="{w/2}" '
                            f'fill="{color}" fill-opacity="{op:.2f}"/>')
                run = None
            t += 0.5
    return out

def streaks(color, op=0.55):
    return "".join(f'<line x1="{a}" y1="{y}" x2="{b}" y2="{y}" stroke="{color}" stroke-opacity="{op}" '
                   f'stroke-width="9" stroke-linecap="round"/>' for a, b, y in [(30, 54, 108), (22, 54, 128), (34, 54, 148)])

def svg(body, defs=True):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">{DEFS if defs else ""}{body}</svg>'

def master(color="#fff", tile=True, lines=True):
    return svg((TILE if tile else "") + f'<g {SKEW}>' + (streaks(color) if lines else "") +
               vbars(s_outline(10 if lines else 0), color) + '</g>', defs=tile)

def solid(color="#fff", tile=True):
    d = "M176 86 " + " ".join(f"C{a} {b} {c} {d_} {e} {f}" for a, b, c, d_, e, f in CURVE)
    return svg((TILE if tile else "") + f'<g {SKEW}><path d="{d}" fill="none" stroke="{color}" stroke-width="30" '
               'stroke-linecap="round"/></g>', defs=tile)
