"""Identidad «Azul electrico» (la misma de Garra), clara y oscura, en QSS."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPixmap

from .paths import resource

LIGHT = {
    "bg": "#F3F6FB", "side": "#E8EEF9", "surface": "#FFFFFF", "card": "#FFFFFF", "field": "#FFFFFF",
    "border": "#D3DDEE", "sep": "#E4EAF5",
    "primary": "#2457C5", "primary_hover": "#1D49A8", "primary_press": "#173B75", "on_primary": "#FFFFFF",
    "accent": "#4385F5", "soft": "#E1EAFC", "soft_text": "#1D49A8",
    "text": "#0F1E38", "text2": "#55657F", "off": "#8E9BB3", "off_bg": "#EDF1F7",
    "ok": "#17855A", "ok_soft": "#DDF3E9", "err": "#C93838", "track": "#D6E0F2",
    "hl": "#FDE68A", "hl_text": "#3A2A00",
}
DARK = {
    "bg": "#0A111F", "side": "#0D1628", "surface": "#111A2E", "card": "#131D33", "field": "#0E1730",
    "border": "#263556", "sep": "#1B2742",
    "primary": "#4385F5", "primary_hover": "#5F99F8", "primary_press": "#2F6BE6", "on_primary": "#06122B",
    "accent": "#A9C7FF", "soft": "#182B54", "soft_text": "#A9C7FF",
    "text": "#E7EEFA", "text2": "#93A5C4", "off": "#5F6F8D", "off_bg": "#162036",
    "ok": "#3CCB8E", "ok_soft": "#113327", "err": "#FF6B6B", "track": "#26355A",
    "hl": "#8A6A10", "hl_text": "#FFF3C4",
}
# Un color por hablante (teclas 1-9)
SPEAKERS_LIGHT = ["#2457C5", "#17855A", "#A86400", "#C2457A", "#6D4AC9",
                  "#C2571A", "#0E7C86", "#55657F", "#C93838"]
SPEAKERS_DARK = ["#4385F5", "#3CCB8E", "#F0B23E", "#F472A8", "#A78BFA",
                 "#FB923C", "#2DD4BF", "#93A5C4", "#FF6B6B"]

_state = {"dark": False}


def is_dark() -> bool:
    return _state["dark"]


def current() -> dict:
    return DARK if _state["dark"] else LIGHT


def speaker_colors() -> list[str]:
    return SPEAKERS_DARK if _state["dark"] else SPEAKERS_LIGHT


def mix(colour: str, other: str, amount: float) -> str:
    a = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(a, b))


def system_is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


def icon(name: str, token: str = "text2", size: int = 18) -> QIcon:
    """Icono blanco sobre transparente (assets/ui) pintado con el color de un token."""
    img = QImage(str(resource("assets", "ui", f"{name}.png"))).convertToFormat(QImage.Format_ARGB32)
    img = img.scaledToHeight(size * 2, Qt.SmoothTransformation)
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode_SourceIn)
    p.fillRect(img.rect(), QColor(current().get(token, token)))
    p.end()
    return QIcon(QPixmap.fromImage(img))


MARK_COLOR = "#2457C5"   # color con el que se guarda scriba_marca.svg; se cambia por el del tema


def _logo_svg(tile: bool, size: int) -> str:
    if tile:
        name = "scriba_lisa.svg" if size <= 24 else "scriba.svg"   # en diminuto, las barras se emborronan
        return resource("assets", "logo", name).read_text(encoding="utf-8")
    colour = current()["accent"] if is_dark() else current()["primary"]
    return resource("assets", "logo", "scriba_marca.svg").read_text(encoding="utf-8").replace(MARK_COLOR, colour)


def logo(size: int, tile: bool = True) -> QPixmap:
    """Logo de Scriba (assets/logo): una S hecha de barras de onda con estela.
    Con baldosa azul (icono, bienvenida) o suelto con el color del tema (barra lateral)."""
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance()
    dpr = app.devicePixelRatio() if app else 1.0   # nitido tambien con la pantalla al 125-150 %
    px = max(1, round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(_logo_svg(tile, size).encode("utf-8"))).render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def app_icon() -> QIcon:
    """Icono de ventana y barra de tareas: el .ico trae cada tamano dibujado aparte (16-256)."""
    ico = QIcon(str(resource("assets", "logo", "scriba.ico")))
    return ico if not ico.isNull() else QIcon(logo(256))


QSS = """
* { font-family: "Segoe UI"; font-size: 13px; }
QMainWindow, QDialog, QWidget#central { background: @bg@; }
QFrame#side { background: @side@; }
QWidget#sideInner, QWidget#rows { background: transparent; }
QLabel { color: @text@; background: transparent; }
QLabel[role="muted"] { color: @text2@; }
QLabel[role="section"] { color: @text2@; font-size: 11px; font-weight: 600; letter-spacing: 1px; }
QLabel[role="title"] { font-size: 22px; font-weight: 600; }
QLabel[role="h2"] { font-size: 17px; font-weight: 600; }
QLabel[role="brand"] { font-size: 17px; font-weight: 600; }
QLabel[role="key"] { color: @text2@; font-size: 11px; font-weight: 600; }
QFrame[card="true"] { background: @card@; border: 1px solid @border@; border-radius: 12px; }
QFrame[card="soft"] { background: @soft@; border: none; border-radius: 12px; }
QFrame#switcher { background: @bg@; border-radius: 9px; }
QPushButton { background: @surface@; color: @text@; border: 1px solid @border@;
              border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { background: @soft@; border-color: @accent@; }
QPushButton:pressed { background: @soft@; }
QPushButton:disabled { color: @off@; background: @off_bg@; border-color: @border@; }
QPushButton[kind="primary"] { background: @primary@; color: @on_primary@; border: 1px solid @primary@;
                              font-weight: 600; }
QPushButton[kind="primary"]:hover { background: @primary_hover@; border-color: @primary_hover@; }
QPushButton[kind="primary"]:pressed { background: @primary_press@; }
QPushButton[kind="primary"]:disabled { background: @off_bg@; color: @off@; border-color: @border@; }
QPushButton[kind="ghost"] { background: transparent; border: none; text-align: left; padding: 8px 10px; }
QPushButton[kind="ghost"]:hover { background: @soft@; }
QPushButton[kind="seg"] { background: transparent; border: none; border-radius: 7px; padding: 6px; }
QPushButton[kind="seg"]:checked { background: @surface@; border: 1px solid @border@; }
QPushButton[kind="round"] { border-radius: 23px; padding: 0; }
QComboBox { background: @field@; color: @text@; border: 1px solid @border@; border-radius: 8px;
            padding: 6px 10px; }
QComboBox:hover { border-color: @accent@; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url(@down_img@); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: @surface@; color: @text@; border: 1px solid @border@;
                              selection-background-color: @soft@; selection-color: @soft_text@; outline: 0; }
QLineEdit { background: @field@; color: @text@; border: 1px solid @border@; border-radius: 7px;
            padding: 4px 8px; selection-background-color: @primary@; selection-color: @on_primary@; }
QLineEdit:focus { border-color: @primary@; }
QPlainTextEdit { background: @field@; color: @text@; border: 2px solid @primary@; border-radius: 8px;
                 padding: 4px 6px; selection-background-color: @primary@; selection-color: @on_primary@; }
QSlider::groove:horizontal { height: 6px; background: @track@; border-radius: 3px; }
QSlider::sub-page:horizontal { background: @primary@; border-radius: 3px; }
QSlider::handle:horizontal { background: @primary@; width: 14px; height: 14px; margin: -5px 0;
                             border-radius: 7px; border: 2px solid @surface@; }
QProgressBar { background: @track@; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
               color: transparent; }
QProgressBar::chunk { background: @primary@; border-radius: 3px; }
QTableWidget { background: @surface@; color: @text@; border: 1px solid @border@; border-radius: 12px;
               gridline-color: transparent; outline: 0; }
QHeaderView { background: @surface@; }
QHeaderView::section { background: @surface@; color: @text2@; border: none; border-bottom: 1px solid @sep@;
                       padding: 9px 12px; font-weight: 600; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: @border@; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: @off@; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollArea { border: none; background: transparent; }
QCheckBox { color: @text2@; spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 5px; border: 1px solid @border@;
                       background: @field@; }
QCheckBox::indicator:checked { background: @primary@; border-color: @primary@; image: url(@check_img@); }
QToolTip { background: @surface@; color: @text@; border: 1px solid @border@; padding: 5px; }
QMessageBox, QInputDialog { background: @bg@; }
"""


def _cache_icon(name: str, token: str) -> str:
    """Guarda un icono pintado en una carpeta de cache: QSS solo admite imagenes desde fichero."""
    from .settings import data_dir
    d = data_dir() / "ui_cache"
    d.mkdir(exist_ok=True)
    out = d / f"{name}_{token}_{int(_state['dark'])}.png"
    icon(name, token, 12).pixmap(24, 24).save(str(out))
    return out.as_posix()


def build_qss() -> str:
    text = QSS.replace("@down_img@", _cache_icon("down", "text2")).replace(
        "@check_img@", _cache_icon("check", "on_primary"))
    for key, value in current().items():
        text = text.replace(f"@{key}@", value)
    return text


def apply(app, mode: str) -> None:
    """mode: 'system' | 'light' | 'dark'."""
    _state["dark"] = system_is_dark() if mode == "system" else mode == "dark"
    app.setStyleSheet(build_qss())
