import sys, struct
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont, QImageReader
app = QGuiApplication([])
import scriba_logo as L
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QByteArray, QRectF, Qt, QBuffer, QIODevice

out = Path(sys.argv[1]); out.mkdir(exist_ok=True)
docs = {"scriba.svg": L.master(), "scriba_lisa.svg": L.solid(),
        "scriba_marca.svg": L.master("#2457C5", tile=False)}
for n, d in docs.items(): (out / n).write_text(d, encoding="utf-8")

def render(doc, sz):
    img = QImage(sz, sz, QImage.Format_ARGB32); img.fill(Qt.transparent)
    p = QPainter(img); p.setRenderHint(QPainter.Antialiasing); QSvgRenderer(QByteArray(doc.encode())).render(p, QRectF(0, 0, sz, sz)); p.end()
    return img

def png_bytes(img):
    buf = QBuffer(); buf.open(QIODevice.WriteOnly); img.save(buf, "PNG"); return bytes(buf.data())

sizes = [(256, docs["scriba.svg"]), (128, docs["scriba.svg"]), (64, docs["scriba.svg"]), (48, docs["scriba.svg"]),
         (32, docs["scriba.svg"]), (24, docs["scriba_lisa.svg"]), (16, docs["scriba_lisa.svg"])]
blobs = [(sz, png_bytes(render(d, sz))) for sz, d in sizes]
head = struct.pack("<HHH", 0, 1, len(blobs)); off = 6 + 16 * len(blobs); entries = b""; data = b""
for sz, b in blobs:
    entries += struct.pack("<BBBBHHII", sz % 256, sz % 256, 0, 0, 1, 32, len(b), off + len(data)); data += b
(out / "scriba.ico").write_bytes(head + entries + data)
render(docs["scriba.svg"], 512).save(str(out / "scriba_512.png"))
render(docs["scriba.svg"], 256).save(str(out / "scriba_256.png"))

def wordmark(bg, fg, name):
    img = QImage(560, 160, QImage.Format_ARGB32); img.fill(QColor(bg) if bg else Qt.transparent)
    p = QPainter(img); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.TextAntialiasing)
    QSvgRenderer(QByteArray(docs["scriba.svg"].encode())).render(p, QRectF(16, 16, 128, 128))
    p.setPen(QColor(fg)); p.setFont(QFont("Segoe UI", 64, QFont.DemiBold)); p.drawText(QRectF(168, 0, 392, 160), Qt.AlignVCenter, "Scriba")
    p.end(); img.save(str(out / name))
wordmark(None, "#0F1E38", "scriba_nombre_fondo_claro.png"); wordmark(None, "#FFFFFF", "scriba_nombre_fondo_oscuro.png")

# comprobación: Qt vuelve a leer el .ico
r = QImageReader(str(out / "scriba.ico")); got = []
for i in range(r.imageCount()):
    r.jumpToImage(i); got.append(r.read().width())
print("ico:", got)

# lámina de revisión
sheet = QImage(1100, 620, QImage.Format_ARGB32); sheet.fill(QColor("#F3F6FB"))
p = QPainter(sheet); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.TextAntialiasing)
p.fillRect(550, 0, 550, 620, QColor("#0A111F"))
p.drawImage(QRectF(55, 30, 220, 220), render(docs["scriba.svg"], 440))
mark = render(docs["scriba_marca.svg"], 440); p.drawImage(QRectF(305, 70, 140, 140), mark)
p.drawImage(QRectF(30, 280, 490, 140), QImage(str(out / "scriba_nombre_fondo_claro.png")))
p.drawImage(QRectF(580, 280, 490, 140), QImage(str(out / "scriba_nombre_fondo_oscuro.png")))
p.drawImage(QRectF(605, 30, 220, 220), render(docs["scriba.svg"], 440))
tint = render(L.master("#A9C7FF", tile=False), 440); p.drawImage(QRectF(855, 70, 140, 140), tint)
x = 40
for sz, b in blobs:
    img = QImage(); img.loadFromData(b)
    p.drawImage(x, 470 + (256 - 256) + (64 - min(sz, 64)) // 2, img if sz <= 64 else img.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.drawImage(x + 550, 470 + (64 - min(sz, 64)) // 2, img if sz <= 64 else img.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.setFont(QFont("Segoe UI", 9)); p.setPen(QColor("#55657F")); p.drawText(QRectF(x - 8, 545, 80, 18), Qt.AlignCenter, f"{sz}")
    p.setPen(QColor("#93A5C4")); p.drawText(QRectF(x + 542, 545, 80, 18), Qt.AlignCenter, f"{sz}")
    x += 72
p.setFont(QFont("Segoe UI", 10)); p.setPen(QColor("#55657F"))
p.drawText(QRectF(20, 580, 520, 30), Qt.AlignCenter, "Tamaños del .ico (256-48 reducidos a 64 para la lámina; 24 y 16 = S lisa)")
p.end(); sheet.save(str(out / "lamina_logo_final.png")); print("ok")
