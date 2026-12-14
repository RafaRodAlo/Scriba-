"""Ventana principal: barra lateral, transcripcion sincronizada, reproductor."""
import bisect
import html
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QShortcut, QTextDocument
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QAbstractItemDelegate, QPlainTextEdit, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import APP_NAME, recovery, settings, shell, theme
from .search import find_ranges, normalize
from .widgets import SeekSlider
from .export_ui import ask_and_export
from .exporter import fmt_time
from .onboarding import WelcomeDialog
from .models_ui import MODEL_INFO, ModelsDialog, model_label
from .paths import download_dir, model_installed
from .recovery_ui import RecoveryDialog
from .project import MAX_SPEAKERS, default_speakers, load_session, save_session, session_complete
from .diarizer import DiarizeWorker, analyze
from .paths import diarization_models
from .player_ui import PlayerWindow
from .progress_ui import ProgressCard
from .transcriber import TranscribeWorker

COL_TIME, COL_SPK, COL_TEXT = 0, 1, 2
AUDIO_FILTER = "Audio (*.mp3 *.wav *.m4a *.flac *.ogg *.opus *.aac *.wma *.mp4);;Todos (*.*)"
SIDEBAR_W = 236
SILENCE_CHOICES = [("No mostrar", 0), ("De 1 s o más", 1), ("De 2 s o más", 2), ("De 3 s o más", 3), ("De 5 s o más", 5),
                   ("De 10 s o más", 10), ("De 30 s o más", 30)]


def silence_text(seconds: float) -> str:
    s = int(round(seconds))
    return f"Silencio · {s // 60} min {s % 60} s" if s >= 60 else f"Silencio · {s} s"


class SearchEdit(QLineEdit):
    """Intro = siguiente, Mayus+Intro = anterior, Esc = cerrar la busqueda."""
    next_hit = Signal()
    prev_hit = Signal()
    escape = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            (self.prev_hit if e.modifiers() & Qt.ShiftModifier else self.next_hit).emit()
        elif e.key() == Qt.Key_Escape:
            self.escape.emit()
        else:
            super().keyPressEvent(e)


class TextEditor(QPlainTextEdit):
    """Editor de una frase: Intro guarda, Esc cancela. Varias lineas visibles, sin barras."""
    committed = Signal()
    cancelled = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.committed.emit()
        elif e.key() == Qt.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(e)


class RowDelegate(QStyledItemDelegate):
    """Dibuja cada frase como una fila con el color de su hablante."""

    def __init__(self, window):
        super().__init__(window.table)
        self.win = window

    def createEditor(self, parent, option, index):
        if index.column() != COL_TEXT:
            return None
        ed = TextEditor(parent)
        ed.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        ed.setPlaceholderText("Escribe aquí · Intro guarda · Esc cancela")
        ed.committed.connect(lambda: (self.commitData.emit(ed), self.closeEditor.emit(ed, QAbstractItemDelegate.NoHint)))
        ed.cancelled.connect(lambda: self.closeEditor.emit(ed, QAbstractItemDelegate.RevertModelCache))
        return ed

    def setEditorData(self, editor, index):
        editor.setPlainText(index.data(Qt.EditRole) or "")
        editor.selectAll()

    def setModelData(self, editor, model, index):
        model.setData(index, " ".join(editor.toPlainText().split()), Qt.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(2, 3, -4, -3))

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        return QSize(s.width(), max(s.height() + 18, 44))

    def paint(self, p, opt, idx):
        pal = theme.current()
        dark = theme.is_dark()
        sp = idx.data(Qt.UserRole)
        sil = bool(idx.data(Qt.UserRole + 1))
        sel = bool(opt.state & QStyle.State_Selected)
        r = opt.rect
        p.save()
        if sel:
            bg = QColor(pal["soft"])
        elif sil:
            bg = QColor(pal["off_bg"])
        elif sp is not None:
            bg = QColor(theme.mix(pal["surface"], theme.speaker_colors()[sp], 0.16 if dark else 0.10))
        else:
            bg = QColor(pal["surface"])
        p.fillRect(r, bg)
        p.setPen(QColor(pal["sep"]))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        col = idx.column()
        if sel and col == COL_TIME:
            p.fillRect(QRect(r.left(), r.top(), 4, r.height()), QColor(pal["primary"]))
        if col == COL_TIME:
            f = QFont("Cascadia Mono", 9)
            p.setFont(f)
            p.setPen(QColor(pal["text2"]))
            p.drawText(r.adjusted(14, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, idx.data() or "")
        elif col == COL_SPK:
            if sil:
                pass
            elif sp is None:
                p.setPen(QColor(pal["off"]))
                p.setFont(QFont("Segoe UI", 10))
                p.drawText(r.adjusted(12, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, "Sin asignar")
            else:
                f = QFont("Segoe UI", 9)
                f.setBold(True)
                p.setFont(f)
                text = p.fontMetrics().elidedText(idx.data() or "", Qt.ElideRight, r.width() - 40)
                w = p.fontMetrics().horizontalAdvance(text) + 22
                pill = QRect(r.left() + 8, r.center().y() - 12, w, 24)
                p.setRenderHint(p.RenderHint.Antialiasing)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(theme.speaker_colors()[sp]))
                p.drawRoundedRect(pill, 12, 12)
                p.setPen(QColor(pal["on_primary"]))
                p.drawText(pill, Qt.AlignCenter, text)
                x = pill.right() + 4
                for k in (idx.data(Qt.UserRole + 2) or [])[:3]:      # «+2»: tambien habla el 2 durante esta frase
                    small = QRect(x, pill.top(), 30, pill.height())
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(theme.speaker_colors()[k]))
                    p.drawRoundedRect(small, 12, 12)
                    p.setPen(QColor(pal["on_primary"]))
                    p.drawText(small, Qt.AlignCenter, f"+{k + 1}")
                    x += 34
        elif sil:
            f = QFont("Segoe UI", 10)
            f.setItalic(True)
            p.setFont(f)
            p.setPen(QColor(pal["text2"]))
            p.drawText(r.adjusted(10, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, idx.data() or "")
        elif self.win.search_norm and find_ranges(idx.data() or "", self.win.search_norm):
            text = idx.data() or ""
            parts, last = [], 0
            for a, b in find_ranges(text, self.win.search_norm):
                parts.append(html.escape(text[last:a]))
                parts.append(f'<span style="background-color:{pal["hl"]}; color:{pal["hl_text"]};">'
                             f'{html.escape(text[a:b])}</span>')
                last = b
            parts.append(html.escape(text[last:]))
            doc = QTextDocument()
            doc.setDefaultFont(opt.font)
            doc.setDocumentMargin(0)
            doc.setTextWidth(r.width() - 14)
            doc.setHtml(f'<div style="color:{pal["text"]};">{"".join(parts)}</div>')
            p.translate(r.left() + 7, r.top() + max(0, (r.height() - doc.size().height()) / 2))
            doc.drawContents(p)
        else:
            o = QStyleOptionViewItem(opt)
            self.initStyleOption(o, idx)
            o.state &= ~(QStyle.State_Selected | QStyle.State_HasFocus | QStyle.State_MouseOver)
            o.backgroundBrush = QBrush(Qt.NoBrush)
            o.rect = r.adjusted(4, 0, -6, 0)
            (opt.widget.style() if opt.widget else QApplication.style()).drawControl(
                QStyle.CE_ItemViewItem, o, p, opt.widget)
        p.restore()


class MainWindow(QMainWindow):
    def __init__(self, prefs: dict):
        super().__init__()
        self.prefs = prefs
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(self._app_icon())
        self.resize(1180, 780)
        self.setMinimumSize(980, 640)
        self.audio_path = None
        self.segments: list[dict] = []
        self.speakers = default_speakers()
        self.worker = None
        self._starts: list[float] = []
        self._slider_drag = False
        self._loading = False
        self._icon_slots = []   # (boton, nombre, token) para repintar al cambiar de tema
        self.duration_ms = 0
        self.silence_min = self.prefs.get("silence_min", 3)   # segundos; 0 = no mostrar silencios
        self._speech_end = 0.0
        self.diar_worker = None
        self._pending_turns = None  # turnos de voz listos antes de acabar la transcripcion
        self._detect_after = False  # detectar hablantes en cuanto termine esta transcripcion
        self.transcript_complete = None   # True: llego al final; False: quedo a medias (se puede continuar); None: no se sabe
        self._worker_error = False
        self.search_norm = ""       # consulta normalizada (vacia = sin busqueda)
        self.match_rows: list[int] = []
        self.dirty = False          # hay cambios que aun no estan en un .txt
        self.last_export = None        # ultimo archivo exportado (.txt u .odt)
        self.player_win = None      # ventana del reproductor con subtitulos (si esta abierta)
        self._player_refresh = QTimer(self, singleShot=True, interval=400)
        self._player_refresh.timeout.connect(self._refresh_player_window)
        self._autosave = QTimer(self, singleShot=True, interval=1500)
        self._autosave.timeout.connect(self._save_session)
        self._heartbeat = QTimer(self, interval=20000)   # red de seguridad: guarda cada 20 s si hay cambios
        self._heartbeat.timeout.connect(lambda: self.dirty and self._save_session())
        self._heartbeat.start()

        self.player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self.on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_play_state)

        self._relayout = QTimer(self, singleShot=True, interval=120)
        self._relayout.timeout.connect(lambda: self.table.resizeRowsToContents())

        self._build_ui()
        self._build_shortcuts()
        self.refresh_theme()
        self.show_empty_state()

    def _app_icon(self):
        return theme.app_icon()

    # ---------- helpers de construccion ----------
    def _button(self, text, slot, kind=None, icon=None, token="text2", tip=None, focus=False):
        b = QPushButton(text)
        if not focus:
            b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        if kind:
            b.setProperty("kind", kind)
        if tip:
            b.setToolTip(tip)
        if icon:
            self._icon_slots.append((b, icon, "on_primary" if kind == "primary" else token))
        if slot:
            b.clicked.connect(slot)
        return b

    def _label(self, text, role=None):
        lb = QLabel(text)
        if role:
            lb.setProperty("role", role)
        return lb

    def refresh_theme(self):
        for b, name, token in self._icon_slots:
            b.setIcon(theme.icon(name, token, 18))
            b.setIconSize(QSize(18, 18))
        self.logo_lbl.setPixmap(theme.logo(34, tile=False))
        pal = theme.current()
        for i, dot in enumerate(self.dots):
            dot.setStyleSheet(f"background:{theme.speaker_colors()[i]}; border-radius:6px;")
        self.empty_icon.setStyleSheet(f"background:{pal['soft']}; border-radius:36px;")
        self.empty_icon.setPixmap(theme.icon("music", "primary", 34).pixmap(34, 34))
        self.table.viewport().update()
        self._refresh_play_icon()

    def set_theme(self, mode):
        self.prefs["theme"] = mode
        settings.save(self.prefs)
        theme.apply(QApplication.instance(), mode)
        self.refresh_theme()

    # ---------- construccion ----------
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())
        root.addWidget(self._build_main(), 1)
        self.setCentralWidget(central)

    def _build_sidebar(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(SIDEBAR_W)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(8)

        brand = QHBoxLayout()
        self.logo_lbl = QLabel()
        brand.addWidget(self.logo_lbl)
        brand.addWidget(self._label(APP_NAME, "brand"))
        brand.addStretch()
        lay.addLayout(brand)
        lay.addSpacing(10)

        self.btn_open = self._button("  Abrir audio", self.open_audio, "primary", "folder")
        self.btn_open.setMinimumHeight(42)
        lay.addWidget(self.btn_open)

        lay.addSpacing(8)
        lay.addWidget(self._label("TRANSCRIPCIÓN", "section"))
        self.model_box = QComboBox()
        self.model_box.setFocusPolicy(Qt.NoFocus)
        self.model_box.setToolTip("Modelo de voz: small (rápido) o medium (más preciso, hay que descargarlo)")
        for name in MODEL_INFO:
            self.model_box.addItem("", name)
        self._refresh_model_labels()
        self.model_box.view().setMinimumWidth(210)
        saved = self.model_box.findData(self.prefs.get("model", "small"))
        self.model_box.setCurrentIndex(max(saved, 0))
        self.model_box.currentIndexChanged.connect(
            lambda _i: (self.prefs.__setitem__("model", self.model_box.currentData()), settings.save(self.prefs)))
        model_row = QHBoxLayout()
        model_row.setSpacing(6)
        model_row.addWidget(self.model_box, 1)
        self.btn_model_help = self._button("?", self.show_models_help, None, None, "text2",
                                           "¿Qué es cada modelo? Para qué sirve y dónde se guarda")
        self.btn_model_help.setFixedSize(34, 34)
        self.btn_model_help.setStyleSheet("padding:0; border-radius:17px; font-weight:700;")
        model_row.addWidget(self.btn_model_help)
        lay.addLayout(model_row)
        self.lang_box = QComboBox()
        self.lang_box.setFocusPolicy(Qt.NoFocus)
        self.lang_box.setToolTip("Idioma en el que se habla en el audio. Si está en inglés, elige Inglés o «Detectar solo».")
        for label, code in (("Audio en español", "es"), ("Audio en inglés", "en"), ("Detectar idioma solo", "")):
            self.lang_box.addItem(label, code)
        self.lang_box.setCurrentIndex(max(self.lang_box.findData(self.prefs.get("language", "es")), 0))
        self.lang_box.currentIndexChanged.connect(
            lambda _i: (self.prefs.__setitem__("language", self.lang_box.currentData()), settings.save(self.prefs)))
        lay.addWidget(self.lang_box)
        self.chk_translate = QCheckBox("Subtítulos en inglés (traducir)")
        self.chk_translate.setToolTip("Genera el texto traducido al inglés aunque el audio esté en otro idioma. "
                                      "Traduce solo al inglés, y acierta más con el modelo medium (hay que descargarlo).")
        self.chk_translate.setFocusPolicy(Qt.NoFocus)
        self.chk_translate.setChecked(bool(self.prefs.get("translate", False)))
        self.chk_translate.toggled.connect(
            lambda on: (self.prefs.__setitem__("translate", on), settings.save(self.prefs)))
        lay.addWidget(self.chk_translate)
        self.chk_sensitive = QCheckBox("Captar voces de fondo")
        self.chk_sensitive.setToolTip("Apunta también las interjecciones («sí», «ajá») y voces bajas de fondo que normalmente se pierden. "
                                      "Puede añadir frases sueltas de más y cortar el texto en trozos más cortos. "
                                      "Funciona mejor con el modelo small.")
        self.chk_sensitive.setFocusPolicy(Qt.NoFocus)
        self.chk_sensitive.setChecked(bool(self.prefs.get("sensitive", False)))
        self.chk_sensitive.toggled.connect(
            lambda on: (self.prefs.__setitem__("sensitive", on), settings.save(self.prefs)))
        lay.addWidget(self.chk_sensitive)
        self.silence_box = QComboBox()
        self.silence_box.setFocusPolicy(Qt.NoFocus)
        self.silence_box.setToolTip("Pausas largas: añade en la lista una fila gris «Silencio · 40 s» donde nadie habla durante "
                                    "al menos ese tiempo, para ver cuánto dura cada pausa. No se exportan.")
        for _label, secs in SILENCE_CHOICES:
            self.silence_box.addItem("Pausas: no mostrar" if secs == 0 else f"Pausas de {secs} s o más", secs)
        self.silence_box.setCurrentIndex(max(self.silence_box.findData(self.silence_min), 0))
        self.silence_box.currentIndexChanged.connect(self._silence_changed)
        lay.addWidget(self.silence_box)
        self.btn_transcribe = self._button("  Transcribir", self.start_transcription, None, "bolt", "primary")
        lay.addWidget(self.btn_transcribe)
        self.chk_auto_detect = QCheckBox("Detectar hablantes al terminar")
        self.chk_auto_detect.setToolTip("En cuanto acaba la transcripción, detecta sola quién habla en cada frase. "
                                        "Es una propuesta que tú revisas.")
        self.chk_auto_detect.setFocusPolicy(Qt.NoFocus)
        self.chk_auto_detect.setChecked(bool(self.prefs.get("auto_detect", False)))
        self.chk_auto_detect.toggled.connect(
            lambda on: (self.prefs.__setitem__("auto_detect", on), settings.save(self.prefs)))
        lay.addWidget(self.chk_auto_detect)

        lay.addSpacing(8)
        lay.addWidget(self._label("HABLANTES · TECLAS 1-9", "section"))
        det_row = QHBoxLayout()
        det_row.setSpacing(6)
        self.people_box = QComboBox()
        self.people_box.setFocusPolicy(Qt.NoFocus)
        self.people_box.setToolTip("Cuántas personas hablan. Si lo sabes, acierta más; si no, déjalo en automático.")
        self.people_box.addItem("Auto", 0)
        for n in range(2, 10):
            self.people_box.addItem(f"{n} personas", n)
        det_row.addWidget(self.people_box)
        self.btn_detect = self._button("  Detectar", self.start_diarization, None, "user", "primary",
                                       "Propone quién habla en cada frase (tú lo revisas y corriges)")
        self.btn_detect.setStyleSheet("padding: 8px 8px;")
        det_row.addWidget(self.btn_detect, 1)
        lay.addLayout(det_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rows = QWidget()
        rows.setObjectName("rows")
        rl = QVBoxLayout(rows)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(5)
        self.dots, self.name_edits = [], []
        for i in range(MAX_SPEAKERS):
            row = QHBoxLayout()
            row.setSpacing(8)
            key = self._label(str(i + 1), "key")
            key.setFixedWidth(10)
            dot = QLabel()
            dot.setFixedSize(12, 12)
            edit = QLineEdit(self.speakers[i])
            edit.setPlaceholderText(f"Hablante {i + 1}")
            edit.textChanged.connect(lambda _t, i=i: self._speaker_renamed(i))
            edit.editingFinished.connect(self._save_session)
            row.addWidget(key)
            row.addWidget(dot)
            row.addWidget(edit, 1)
            rl.addLayout(row)
            self.dots.append(dot)
            self.name_edits.append(edit)
        rl.addStretch()
        scroll.setWidget(rows)
        lay.addWidget(scroll, 1)

        self.btn_recover = self._button("  Recuperar archivos", self.open_recovery, "ghost", "clock",
                                        tip="Copias automáticas de tu trabajo, por si cierras sin querer")
        lay.addWidget(self.btn_recover)
        self.btn_help = self._button("  Cómo se usa", self.show_help, "ghost", "list")
        lay.addWidget(self.btn_help)

        switcher = QFrame()
        switcher.setObjectName("switcher")
        sl = QHBoxLayout(switcher)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.theme_group = QButtonGroup(self)
        current = self.prefs.get("theme", "system")
        for mode, icon_name, tip in (("system", "monitor", "Tema del sistema"),
                                     ("light", "sun", "Tema claro"), ("dark", "moon", "Tema oscuro")):
            b = self._button("", None, "seg", icon_name, "text2", tip)
            b.setCheckable(True)
            b.setChecked(mode == current)
            b.clicked.connect(lambda _c=False, m=mode: self.set_theme(m))
            self.theme_group.addButton(b)
            sl.addWidget(b, 1)
        lay.addWidget(switcher)
        return side

    def _build_main(self):
        main = QWidget()
        lay = QVBoxLayout(main)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.title = self._label(APP_NAME, "title")
        self.subtitle = self._label("", "muted")
        titles.addWidget(self.title)
        titles.addWidget(self.subtitle)
        head.addLayout(titles, 1)
        self.btn_player = self._button("  Reproductor", self.open_player, None, "play",
                                       tip="Abre un reproductor: ves el audio o vídeo con los subtítulos de la transcripción")
        self.btn_player.setMinimumHeight(38)
        head.addWidget(self.btn_player, 0, Qt.AlignTop)
        self.btn_search = self._button("  Buscar", self.toggle_search, None, "search",
                                       tip="Buscar palabras o frases dichas (Ctrl+F)")
        self.btn_search.setMinimumHeight(38)
        head.addWidget(self.btn_search, 0, Qt.AlignTop)
        self.btn_folder = self._button("  Abrir carpeta", self.open_folder, None, "folder",
                                       tip="Muestra en el Explorador el último archivo exportado (o el audio)")
        self.btn_folder.setMinimumHeight(38)
        head.addWidget(self.btn_folder, 0, Qt.AlignTop)
        self.btn_save = self._button("  Exportar…", self.export_transcript, "primary", "download",
                                     tip="Exportar la transcripción a .txt o .odt")
        self.btn_save.setMinimumHeight(38)
        head.addWidget(self.btn_save, 0, Qt.AlignTop)
        lay.addLayout(head)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        lay.addWidget(self._build_search_bar())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_empty())
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Hora", "Hablante", "Texto"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setFrameShape(QFrame.NoFrame)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.table.setWordWrap(True)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setColumnWidth(COL_TIME, 96)
        self.table.setColumnWidth(COL_SPK, 160)
        self.table.setItemDelegate(RowDelegate(self))
        self.table.cellClicked.connect(self.on_cell_clicked)
        self.table.currentCellChanged.connect(lambda *_: self._update_search_count())
        self.table.itemChanged.connect(self.on_item_changed)
        self.stack.addWidget(self.table)
        self.card = ProgressCard(self.stack)
        self.stack.installEventFilter(self)
        lay.addWidget(self.stack, 1)

        lay.addWidget(self._build_player())
        return main

    def _build_search_bar(self):
        bar = QFrame()
        bar.setProperty("card", "true")
        bar.setVisible(False)
        self.search_bar = bar
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 10, 8)
        row.setSpacing(8)
        self.search_edit = SearchEdit()
        self.search_edit.setPlaceholderText("Buscar una palabra o una frase dicha…")
        self.search_edit.setMinimumHeight(32)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._on_search_text)
        self.search_edit.next_hit.connect(lambda: self.search_step(1))
        self.search_edit.prev_hit.connect(lambda: self.search_step(-1))
        self.search_edit.escape.connect(self.close_search)
        row.addWidget(self.search_edit, 1)
        self.search_count = self._label("", "muted")
        self.search_count.setMinimumWidth(110)
        self.search_count.setAlignment(Qt.AlignCenter)
        row.addWidget(self.search_count)
        for name, delta, tip in (("up", -1, "Anterior (Mayús+Intro o Mayús+F3)"), ("down", 1, "Siguiente (Intro o F3)")):
            b = self._button("", lambda _c=False, d=delta: self.search_step(d), None, name, "text2", tip)
            b.setFixedSize(34, 32)
            row.addWidget(b)
        self.chk_only = QCheckBox("Solo las que coinciden")
        self.chk_only.setFocusPolicy(Qt.NoFocus)
        self.chk_only.toggled.connect(lambda _c: self._refresh_search(jump=False))
        row.addWidget(self.chk_only)
        close = self._button("", self.close_search, "ghost", "x", "text2", "Cerrar la búsqueda (Esc)")
        close.setFixedSize(32, 32)
        row.addWidget(close)
        return bar

    def _build_empty(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(10)
        self.empty_icon = QLabel()
        self.empty_icon.setFixedSize(72, 72)
        self.empty_icon.setAlignment(Qt.AlignCenter)
        self.empty_title = self._label("", "title")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_text = self._label("", "muted")
        self.empty_text.setAlignment(Qt.AlignCenter)
        self.empty_text.setWordWrap(True)
        self.empty_text.setFixedWidth(520)
        self.empty_text.setMinimumHeight(48)
        self.empty_text.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.empty_btn = self._button("", None, "primary")
        self.empty_btn.setMinimumHeight(42)
        self.empty_btn.setMinimumWidth(200)
        lay.addStretch()
        lay.addWidget(self.empty_icon, 0, Qt.AlignHCenter)
        lay.addWidget(self.empty_title)
        lay.addWidget(self.empty_text, 0, Qt.AlignHCenter)
        lay.addSpacing(8)
        lay.addWidget(self.empty_btn, 0, Qt.AlignHCenter)
        lay.addSpacing(18)

        steps = QHBoxLayout()
        steps.setSpacing(12)
        for n, (t, d) in enumerate([
                ("Abre un audio", "mp3, wav, m4a, flac…"),
                ("Transcríbelo", "En tu PC, sin internet"),
                ("Marca las voces", "Teclas 1 a 9"),
                ("Exporta", "A .txt u .odt, con tu nombre")], 1):
            card = QFrame()
            card.setProperty("card", "true")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(2)
            num = self._label(f"PASO {n}", "section")
            cl.addWidget(num)
            cl.addWidget(self._label(t, "h2"))
            cl.addWidget(self._label(d, "muted"))
            steps.addWidget(card)
        lay.addLayout(steps)
        lay.addStretch()
        return page

    def _build_player(self):
        card = QFrame()
        card.setProperty("card", "true")
        lay = QHBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)
        self.btn_play = self._button("", self.toggle_play, "primary", "play", tip="Reproducir / pausa (Espacio)")
        self.btn_play.setProperty("kind", "primary")
        self.btn_play.setFixedSize(46, 46)
        self.btn_play.setStyleSheet("border-radius:23px; padding:0;")
        self._icon_slots = [s for s in self._icon_slots if s[0] is not self.btn_play]
        lay.addWidget(self.btn_play)
        lay.addWidget(self._button("−5 s", lambda: self.seek_rel(-5000), tip="Retroceder 5 s (←)"))
        lay.addWidget(self._button("+5 s", lambda: self.seek_rel(5000), tip="Avanzar 5 s (→)"))
        self.slider = SeekSlider(Qt.Horizontal)
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_slider_drag", True))
        self.slider.sliderReleased.connect(self._slider_released)
        self.slider.sliderMoved.connect(self.player.setPosition)     # se oye/ve mientras arrastras
        lay.addWidget(self.slider, 1)
        self.lbl_time = self._label("00:00:00 / 00:00:00", "muted")
        self.lbl_time.setMinimumWidth(150)
        lay.addWidget(self.lbl_time)
        self.speed = QComboBox()
        self.speed.setFocusPolicy(Qt.NoFocus)
        self.speed.setToolTip("Velocidad de reproducción")
        for s in ["0.5x", "0.75x", "1x", "1.25x", "1.5x", "2x"]:
            self.speed.addItem(s.replace(".", ","), float(s[:-1]))
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(lambda: self.player.setPlaybackRate(self.speed.currentData()))
        lay.addWidget(self.speed)
        self.chk_follow = QCheckBox("Seguir el audio")
        self.chk_follow.setChecked(True)
        self.chk_follow.setFocusPolicy(Qt.NoFocus)
        lay.addWidget(self.chk_follow)
        return card

    def _build_shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self.table)
            s.setContext(Qt.WidgetShortcut)
            s.activated.connect(fn)
        for i in range(MAX_SPEAKERS):
            sc(str(i + 1), lambda i=i: self.assign_speaker(i))
        sc("0", lambda: self.assign_speaker(None))
        sc("Return", self.edit_current)
        for key, fn in (("Ctrl+F", self.toggle_search), ("F3", lambda: self.search_step(1)),
                        ("Shift+F3", lambda: self.search_step(-1))):
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        sc("Space", self.toggle_play)
        sc("Left", lambda: self.seek_rel(-5000))
        sc("Right", lambda: self.seek_rel(5000))

    # ---------- estados de la pantalla ----------
    def say(self, text):
        self.subtitle.setText(text)
        self.subtitle.setToolTip(text)      # si no cabe junto a los botones, se lee entero al pasar el raton

    def _update_save_state(self):
        self.btn_save.setEnabled(bool(self.segments))
        self.btn_search.setEnabled(bool(self.segments))
        busy = bool(getattr(self, "diar_worker", None) and self.diar_worker.isRunning())
        self.btn_detect.setEnabled(self._speech_count() > 0 and not busy)
        self.btn_folder.setEnabled(bool(self.audio_path or self.last_export))
        self._update_recover_button()

    def _update_recover_button(self):
        try:
            n = len(recovery.pending())
        except OSError:
            n = 0
        self.btn_recover.setText(f"  Recuperar archivos ({n})" if n else "  Recuperar archivos")

    def show_empty_state(self):
        self._update_save_state()
        loaded = bool(self.audio_path)
        self.stack.setCurrentIndex(0)
        try:
            self.empty_btn.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        if loaded:
            self.empty_title.setText("Audio listo")
            self.empty_text.setText("Pulsa «Transcribir» para convertirlo en texto. "
                                    "Tarda un rato en audios largos; puedes ir escuchando mientras trabaja.")
            self.empty_btn.setText("Transcribir")
            self.empty_btn.clicked.connect(self.start_transcription)
        else:
            self.empty_title.setText("Abre un audio para empezar")
            self.empty_text.setText("Transcribe en tu ordenador, sin internet, y marca quién habla "
                                    "mientras lo escuchas.")
            self.empty_btn.setText("Abrir audio…")
            self.empty_btn.clicked.connect(self.open_audio)
            self.title.setText(APP_NAME)
            self.say("Sin audio abierto")

    def show_help(self):
        WelcomeDialog(self, first_run=False).exec()

    def first_run_welcome(self):
        if self.prefs.get("welcome_done"):
            return
        dlg = WelcomeDialog(self, first_run=True)
        dlg.exec()
        if dlg.dont_show.isChecked():
            self.prefs["welcome_done"] = True
            settings.save(self.prefs)

    # ---------- archivo ----------
    def open_audio(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir audio", "", AUDIO_FILTER)
        if not path:
            return
        self._stop_worker()
        self._save_session()   # lo que hubiera abierto queda a salvo en «Recuperar archivos»
        self.close_search()
        self.player.stop()
        self.audio_path = path
        self.dirty = False
        self.player.setSource(QUrl.fromLocalFile(path))
        self.title.setText(Path(path).name)
        self.segments = []
        self._starts = []
        self._speech_end = 0.0
        self.table.setRowCount(0)
        session = load_session(path)
        if session:
            self.speakers, segs = session
            self._sync_name_edits()
            for s in segs:
                self.add_segment(s["start"], s["end"], s["text"], s.get("speaker"))
            self.stack.setCurrentIndex(1)
            prev = recovery.get(path)
            self.dirty = bool(prev and not prev.get("exported"))
            self.transcript_complete = session_complete(path)
            self._rebuild_silences()
            self.say(f"Recuperada · {len(segs)} frases · " + self._resume_hint())
            self._update_save_state()
        else:
            self.transcript_complete = None
            self.speakers = default_speakers()
            self._sync_name_edits()
            self.show_empty_state()
            self.say("Audio cargado")
        self._refresh_transcribe_button()

    def _resume_hint(self) -> str:
        if self.transcript_complete is False:     # el boton ya dice «Continuar transcripción»
            return f"a medias, hasta {fmt_time(self._resume_point())}"
        return "doble clic o F2 para corregir"

    def export_transcript(self) -> bool:
        """Exportar a Word, PDF, .odt, .txt o subtitulos."""
        if not self.segments:
            QMessageBox.information(self, "Exportar", "Todavía no hay transcripción que exportar.")
            return False
        path = ask_and_export(self, self.audio_path, self.segments, self.speakers, self.prefs)
        if not path:
            return False
        self.last_export = path
        self.dirty = False
        self._save_session()
        self._update_save_state()
        self.say(f"Exportado en {path} · pulsa «Abrir carpeta» para verlo")
        return True

    def open_folder(self):
        target = self.last_export if self.last_export and Path(self.last_export).exists() else self.audio_path
        if not target or not Path(target).exists():
            QMessageBox.information(self, "Abrir carpeta", "Todavía no hay ningún archivo que mostrar.")
            return
        shell.reveal(target)

    def edit_current(self):
        r = self.table.currentRow()
        if 0 <= r < len(self.segments):
            self.table.editItem(self.table.item(r, COL_TEXT))

    def _changed(self):
        """Algo cambio: se marca pendiente y se guarda enseguida (copia junto al audio + recuperacion)."""
        self.dirty = True
        self._autosave.start()
        self._player_refresh.start()

    def _save_session(self):
        self._autosave.stop()
        speech = [s for s in self.segments if not s.get("silence")]
        if not (self.audio_path and speech):
            return
        try:
            save_session(self.audio_path, self.speakers, speech, self.transcript_complete)
        except OSError:
            pass
        try:
            recovery.write(self.audio_path, self.speakers, speech, exported=not self.dirty,
                           complete=self.transcript_complete)
        except OSError:
            pass
        self._update_recover_button()

    # ---------- transcripcion ----------
    def _refresh_model_labels(self):
        for i in range(self.model_box.count()):
            self.model_box.setItemText(i, model_label(self.model_box.itemData(i)))

    def show_models_help(self):
        ModelsDialog(self).exec()
        self._refresh_model_labels()

    def start_transcription(self):
        if not self.audio_path:
            QMessageBox.information(self, "Transcribir", "Abre primero un audio.")
            return
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            return
        resume_at = 0.0
        if self.segments:
            if self._is_unfinished():
                choice = self._ask_resume()
                if choice is None:
                    return
                if choice == "resume":
                    resume_at = self._resume_point()
            elif QMessageBox.question(
                    self, "Transcribir", "Se reemplazará la transcripción actual. ¿Continuar?"
            ) != QMessageBox.Yes:
                return
        model = self.model_box.currentData()
        if not model_installed(model):
            ans = QMessageBox.question(
                self, "Hay que descargar el modelo",
                f"El modelo «{model}» no está en este equipo. Hay que descargarlo "
                f"({MODEL_INFO[model]['size']}, solo la primera vez y necesita internet).<br><br>"
                f"Se guardará en esta carpeta de tu equipo:<br><b>{download_dir()}</b><br><br>¿Descargarlo y transcribir ahora?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                return
        self.close_search()
        prompt = ""
        if resume_at:
            # se conserva lo que ya hay (con correcciones y hablantes); solo se quitan las filas de silencio del final
            while self.segments and self.segments[-1].get("silence"):
                self.segments.pop()
                self._starts.pop()
                self.table.removeRow(self.table.rowCount() - 1)
            self._speech_end = max(self._speech_end, resume_at)
            prompt = next((s["text"] for s in reversed(self.segments) if not s.get("silence")), "")
        else:
            self.segments = []
            self._starts = []
            self._speech_end = 0.0
            self.table.setRowCount(0)
        self.transcript_complete = False
        self._worker_error = False
        self.worker = TranscribeWorker(self.audio_path, model, self.lang_box.currentData() or None,
                                       "translate" if self.chk_translate.isChecked() else "transcribe",
                                       sensitive=self.chk_sensitive.isChecked(), start_at=resume_at, prompt=prompt)
        self.worker.segment.connect(self._on_segment)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.progress.connect(self.card.set_percent)
        self.worker.status.connect(self.say)
        self.worker.status.connect(self.card.set_message)
        self.worker.failed.connect(self._worker_failed)
        self.worker.finished.connect(self._worker_done)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.btn_transcribe.setText("  Cancelar")
        self.say("Preparando…")
        self.stack.setCurrentIndex(1)       # lista vacia: la tarjeta de progreso queda en el centro
        total = self.duration_ms / 1000
        start_pct = int(resume_at / total * 100) if resume_at and total > 0 else 0
        self.card.begin(f"Continuando desde {fmt_time(resume_at)}" if resume_at else "Transcribiendo",
                        cancel=self.start_transcription, start_percent=start_pct)
        # La deteccion NO se lanza a la vez: sherpa-onnx retiene el GIL mientras calcula y paraba la transcripcion
        # y la ventana (las frases no aparecian hasta el final y todo tardaba mas). Se lanza al terminar.
        self._detect_after = self.chk_auto_detect.isChecked()
        self.worker.start()

    def _on_segment(self, a, b, t):
        self.stack.setCurrentIndex(1)
        if self.silence_min and a - self._speech_end >= self.silence_min:
            self.add_segment(self._speech_end, a, "(silencio)", None, silence=True)
        self.add_segment(a, b, t, None)
        self._changed()
        if self.table.currentRow() < 0:
            self.table.selectRow(0)

    def _worker_failed(self, msg):
        self._worker_error = True
        QMessageBox.critical(self, "Error al transcribir", msg)

    # ---------- continuar una transcripcion a medias ----------
    UNFINISHED_MARGIN = 20      # s: en copias antiguas (sin la marca), si falta mas que esto del final, quedo a medias

    def _resume_point(self) -> float:
        """Donde acaba la ultima frase transcrita (0 si no hay)."""
        return max((s["end"] for s in self.segments if not s.get("silence")), default=0.0)

    def _is_unfinished(self) -> bool:
        """La transcripcion quedo a medias: lo dice la copia o, en copias antiguas, falta el final del audio."""
        if not self._speech_count():
            return False
        if self.transcript_complete is not None:
            return not self.transcript_complete
        total = self.duration_ms / 1000
        return total > 0 and self._resume_point() < total - self.UNFINISHED_MARGIN

    def _ask_resume(self):
        """'resume' (continuar), 'restart' (empezar de nuevo) o None (cancelar)."""
        at = fmt_time(self._resume_point())
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Transcribir")
        box.setText(f"La transcripción de este audio quedó a medias: llega hasta {at}.")
        box.setInformativeText("Puedes continuar desde ahí (se conserva lo que ya tienes, con tus correcciones "
                               "y hablantes) o empezar de nuevo (se reemplaza todo).")
        b_resume = box.addButton(f"Continuar desde {at}", QMessageBox.AcceptRole)
        b_restart = box.addButton("Empezar de nuevo", QMessageBox.DestructiveRole)
        b_cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(b_resume)
        box.setEscapeButton(b_cancel)
        box.exec()
        clicked = box.clickedButton()
        return "resume" if clicked is b_resume else "restart" if clicked is b_restart else None

    def _refresh_transcribe_button(self, running=None):
        if running is None:
            running = bool(self.worker and self.worker.isRunning())
        text = "  Cancelar" if running else "  Continuar transcripción" if self._is_unfinished() else "  Transcribir"
        self.btn_transcribe.setText(text)
        self.btn_transcribe.setToolTip(f"Sigue desde {fmt_time(self._resume_point())}, donde se quedó"
                                       if text.strip().startswith("Continuar") else "")

    def _worker_done(self):
        self._refresh_model_labels()
        diar_busy = bool(self.diar_worker and self.diar_worker.isRunning())
        if diar_busy:
            self.progress.setRange(0, 0)       # barra «ocupado» mientras acaba la deteccion
            self.card.set_title("Terminando de detectar hablantes")
            self.card.set_message("La transcripción ya está; falta asignar las voces a cada frase…")
            self.card.set_busy()
        else:
            self.progress.setVisible(False)
            self.card.finish()
        stopped = bool(self.worker and self.worker.cancelled) or self._worker_error
        self.transcript_complete = not stopped
        self._refresh_transcribe_button(running=False)
        self._rebuild_silences()
        if self.segments and stopped:
            self.say(f"Transcripción a medias · {self._speech_count()} frases, hasta {fmt_time(self._resume_point())}")
        elif self.segments:
            self.say(f"Transcripción terminada · {self._speech_count()} frases · "
                     + ("terminando de detectar hablantes…" if diar_busy else "doble clic o F2 para corregir una frase"))
        if self._pending_turns is not None:
            turns, self._pending_turns = self._pending_turns, None
            self._apply_turns(turns)
        self._save_session()
        self.table.resizeRowsToContents()
        detect, self._detect_after = self._detect_after, False
        if detect and self._speech_count() and not stopped:
            self.start_diarization()     # si ya habia hablantes marcados (al continuar), pregunta antes
        if not self.segments:
            self.show_empty_state()

    def _stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        d = getattr(self, "diar_worker", None)
        if d and d.isRunning():
            d.cancel()          # la deteccion va en otro proceso: se puede parar al momento (antes habia que esperarla)
            d.wait(5000)

    # ---------- tabla y hablantes ----------
    def add_segment(self, start, end, text, speaker, silence=False):
        self._loading = True
        seg = {"start": start, "end": end, "text": text, "speaker": speaker}
        if silence:
            seg["silence"] = True
        else:
            self._speech_end = max(self._speech_end, end)
        self.segments.append(seg)
        self._starts.append(start)
        r = self.table.rowCount()
        self.table.insertRow(r)
        t = QTableWidgetItem(fmt_time(start))
        sp = QTableWidgetItem()
        tx = QTableWidgetItem(silence_text(end - start) if silence else text)
        for it in (t, sp) + ((tx,) if silence else ()):
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
        for it in (t, sp, tx):
            it.setData(Qt.UserRole + 1, bool(silence))
        self.table.setItem(r, COL_TIME, t)
        self.table.setItem(r, COL_SPK, sp)
        self.table.setItem(r, COL_TEXT, tx)
        self._paint_row(r)
        self.table.resizeRowToContents(r)
        self._loading = False
        if self.search_norm:
            self._index_new_row(r)
        self._update_save_state()

    def start_diarization(self):
        if not (self.audio_path and self._speech_count()):
            return
        if not diarization_models():
            QMessageBox.information(self, "Detectar hablantes",
                                    "Faltan los modelos de detección de hablantes (carpeta models/diarization).")
            return
        if any(s.get("speaker") is not None for s in self.segments) and QMessageBox.question(
                self, "Detectar hablantes",
                "Ya hay frases con hablante marcado. Se reemplazarán por la detección automática. ¿Continuar?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._start_diar_worker(self.people_box.currentData())

    def _start_diar_worker(self, people):
        if not diarization_models():
            self.say("Faltan los modelos de detección de hablantes: se transcribe sin detectarlos")
            return
        self.diar_worker = DiarizeWorker(self.audio_path, people, threads=0)   # 0 = los hilos que el equipo aguante
        self.diar_worker.progress.connect(self.progress.setValue)
        self.diar_worker.progress.connect(self.card.set_percent)
        self.diar_worker.finished_ok.connect(self._diarization_done)
        self.diar_worker.failed.connect(self._diarization_failed)
        self.diar_worker.finished.connect(self._diarization_finished)
        self._pending_turns = None
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.say("Detectando hablantes… (tarda; puedes seguir escuchando)")
        self.card.begin("Detectando hablantes")
        self.card.set_message("Analizando las voces del audio. Tarda un rato en audios largos.")
        self.btn_detect.setText("  Detectando…")
        self._update_save_state()
        self.diar_worker.start()

    def _diarization_done(self, turns):
        if self.worker and self.worker.isRunning():     # aun se esta transcribiendo: se aplica al terminar
            self._pending_turns = turns
            return
        self._apply_turns(turns)

    def _apply_turns(self, turns):
        speakers, alsos, n = analyze(self.segments, turns)
        for r, (spk, also) in enumerate(zip(speakers, alsos)):
            if not self.segments[r].get("silence"):
                self.segments[r]["speaker"] = spk
                if also:
                    self.segments[r]["also"] = also
                else:
                    self.segments[r].pop("also", None)
                self._paint_row(r)
        self._changed()
        extra = " (hay más de 9: las últimas se agrupan en el 9)" if n > 9 else ""
        hint = (f" Si no son {n}, elige el número real en la lista y pulsa Detectar otra vez."
                if not self.people_box.currentData() else "")
        self.say(f"Hablantes detectados: {n} personas{extra}. Es una propuesta: revísala y corrige con las teclas 1-9.{hint}")

    def _diarization_failed(self, msg):
        QMessageBox.critical(self, "No se pudo detectar", msg)
        self.say("No se pudo detectar a los hablantes")

    def _diarization_finished(self):
        if not (self.worker and self.worker.isRunning()):
            self.progress.setRange(0, 100)
            self.progress.setVisible(False)
            self.card.finish()
        self.btn_detect.setText("  Detectar")
        self._update_save_state()

    def _speech_count(self):
        return sum(1 for s in self.segments if not s.get("silence"))

    def _silence_changed(self, _i):
        self.silence_min = self.silence_box.currentData()
        self.prefs["silence_min"] = self.silence_min
        settings.save(self.prefs)
        self._rebuild_silences()

    def _rebuild_silences(self, force=False):
        """Recoloca las filas de silencio (tramos sin voz de la duracion elegida) entre las frases."""
        if not hasattr(self, "silence_box") or self._loading:
            return
        speech = [s for s in self.segments if not s.get("silence")]
        thr = self.silence_min
        total = self.duration_ms / 1000
        running = bool(self.worker and self.worker.isRunning())
        cur = self.table.currentRow()
        keep = (self.segments[cur]["start"], bool(self.segments[cur].get("silence"))) if 0 <= cur < len(self.segments) else None

        def gap(a, b):
            return {"start": a, "end": b, "text": "(silencio)", "speaker": None, "silence": True}

        new, prev = [], 0.0
        for s in speech:
            if thr and s["start"] - prev >= thr:
                new.append(gap(prev, s["start"]))
            new.append(s)
            prev = max(prev, s["end"])
        if thr and speech and not running and total and total - prev >= thr:
            new.append(gap(prev, total))
        if not force and [(x["start"], bool(x.get("silence"))) for x in new] == [(x["start"], bool(x.get("silence"))) for x in self.segments]:
            return   # nada que cambiar
        self.table.setUpdatesEnabled(False)
        self.segments, self._starts, self._speech_end = [], [], 0.0
        self.table.setRowCount(0)
        self.match_rows = []
        for x in new:
            self.add_segment(x["start"], x["end"], x["text"], x["speaker"], silence=bool(x.get("silence")))
        self.table.resizeRowsToContents()
        self.table.setUpdatesEnabled(True)
        if keep:
            for r, x in enumerate(self.segments):
                if (x["start"], bool(x.get("silence"))) == keep:
                    self.table.selectRow(r)
                    break
        if self.search_norm:
            self._refresh_search(jump=False)

    def _paint_row(self, r):
        idx = None if self.segments[r].get("silence") else self.segments[r]["speaker"]
        self.table.item(r, COL_SPK).setText(self.speakers[idx] if idx is not None else "")
        also = [] if idx is None else list(self.segments[r].get("also") or [])
        for c in range(3):
            self.table.item(r, c).setData(Qt.UserRole, idx)
            self.table.item(r, c).setData(Qt.UserRole + 2, also)
        self.table.item(r, COL_SPK).setToolTip(
            "También habla: " + ", ".join(self.speakers[a] for a in also) + " (se pisan o cambian de turno en esta frase)" if also else "")
        self.table.viewport().update()

    def _sync_name_edits(self):
        for e, n in zip(self.name_edits, self.speakers):
            e.blockSignals(True)
            e.setText(n)
            e.blockSignals(False)

    def _speaker_renamed(self, i):
        text = self.name_edits[i].text().strip()
        self.speakers[i] = text or default_speakers()[i]
        if self.segments:
            self._changed()
        for r, seg in enumerate(self.segments):
            if seg["speaker"] == i:
                self._paint_row(r)

    def on_item_changed(self, item):
        if self._loading or item.column() != COL_TEXT:
            return
        self.segments[item.row()]["text"] = item.text()
        self.table.resizeRowToContents(item.row())
        if self.search_norm:
            self._refresh_search(jump=False)
        self._changed()

    def assign_speaker(self, idx):
        r = self.table.currentRow()
        if r < 0 or r >= len(self.segments) or self.segments[r].get("silence"):
            return
        self.segments[r]["speaker"] = idx
        self._paint_row(r)
        self._changed()
        # avanzar a la siguiente frase (no silencio) si no esta sonando: flujo rapido de revision
        if self.player.playbackState() != QMediaPlayer.PlayingState:
            nxt = r + 1
            while nxt < len(self.segments) and self.segments[nxt].get("silence"):
                nxt += 1
            if nxt < len(self.segments):
                self.table.selectRow(nxt)

    # ---------- reproduccion ----------
    def toggle_play(self):
        if not self.audio_path:
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _on_play_state(self, _state):
        self._refresh_play_icon()

    def _refresh_play_icon(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.btn_play.setIcon(theme.icon("pause" if playing else "play", "on_primary", 22))
        self.btn_play.setIconSize(QSize(22, 22))

    def _on_duration(self, d):
        self.duration_ms = d
        if self.segments and not (self.worker and self.worker.isRunning()):
            self._rebuild_silences()
            self._refresh_transcribe_button()
        self.slider.setRange(0, d)
        self._update_time(self.player.position())

    def _update_time(self, ms):
        self.lbl_time.setText(f"{fmt_time(ms / 1000)} / {fmt_time(self.duration_ms / 1000)}")

    def seek_rel(self, ms):
        self.player.setPosition(max(0, self.player.position() + ms))

    def _slider_released(self):
        self._slider_drag = False
        self.player.setPosition(self.slider.value())

    def on_cell_clicked(self, row, _col):
        if row < len(self.segments):
            self.player.setPosition(int(self.segments[row]["start"] * 1000))

    def on_position(self, ms):
        if not self._slider_drag:
            self.slider.setValue(ms)
        self._update_time(ms)
        if not self._starts or not self.chk_follow.isChecked():
            return
        i = bisect.bisect_right(self._starts, ms / 1000) - 1
        if i >= 0 and i != self.table.currentRow():
            if isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit)):
                return  # el usuario esta escribiendo
            self.table.selectRow(i)
            self.table.scrollToItem(self.table.item(i, COL_TEXT), QAbstractItemView.PositionAtCenter)

    # ---------- busqueda ----------
    def toggle_search(self):
        if not self.segments:
            return
        self.search_bar.setVisible(True)
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def close_search(self):
        self.search_bar.setVisible(False)
        had = bool(self.search_norm)
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self.search_norm = ""
        self.match_rows = []
        if had:
            for r in range(self.table.rowCount()):
                self.table.setRowHidden(r, False)
            self.table.resizeRowsToContents()
            self.table.viewport().update()
            self.table.setFocus()
        self._update_search_count()

    def _on_search_text(self, text):
        self.search_norm = normalize(text)
        self._refresh_search(jump=True)

    def _row_matches(self, r):
        if self.segments[r].get("silence"):
            return False
        return bool(find_ranges(self.segments[r]["text"], self.search_norm))

    def _refresh_search(self, jump):
        """Recalcula las frases que coinciden; opcionalmente salta a la mas cercana."""
        q = self.search_norm
        self.match_rows = [r for r in range(len(self.segments)) if q and self._row_matches(r)]
        only = self.chk_only.isChecked() and bool(q)
        hits = set(self.match_rows)
        for r in range(self.table.rowCount()):
            self.table.setRowHidden(r, only and r not in hits)
        self.table.resizeRowsToContents()
        self.table.viewport().update()
        if jump and self.match_rows:
            cur = self.table.currentRow()
            pos = bisect.bisect_left(self.match_rows, max(cur, 0))
            self._goto_match(self.match_rows[pos % len(self.match_rows)], seek=False)
        self._update_search_count()

    def _index_new_row(self, r):
        """Fila nueva mientras se transcribe: se anota sin recalcular todo."""
        if self._row_matches(r):
            self.match_rows.append(r)
        elif self.chk_only.isChecked():
            self.table.setRowHidden(r, True)
        self._update_search_count()

    def _goto_match(self, row, seek):
        self.table.selectRow(row)
        self.table.scrollToItem(self.table.item(row, COL_TEXT), QAbstractItemView.PositionAtCenter)
        if seek:
            self.player.setPosition(int(self.segments[row]["start"] * 1000))

    def search_step(self, delta):
        if not self.search_norm:
            self.toggle_search()
            return
        if not self.match_rows:
            return
        cur = self.table.currentRow()
        if delta > 0:
            pos = bisect.bisect_right(self.match_rows, cur)
        else:
            pos = bisect.bisect_left(self.match_rows, cur) - 1
        self._goto_match(self.match_rows[pos % len(self.match_rows)], seek=True)

    def _update_search_count(self):
        if not self.search_norm:
            self.search_count.setText("")
            return
        n = len(self.match_rows)
        if not n:
            self.search_count.setText("Sin resultados")
            self.search_count.setStyleSheet(f"color:{theme.current()['err']};")
            return
        self.search_count.setStyleSheet("")
        cur = self.table.currentRow()
        pos = bisect.bisect_left(self.match_rows, cur)
        here = pos < n and self.match_rows[pos] == cur
        self.search_count.setText(f"{pos + 1} de {n} frases" if here else f"{n} frases")

    # ---------- reproductor con subtitulos ----------
    def _speech(self):
        return [s for s in self.segments if not s.get("silence")]

    def open_player(self):
        if self.player_win is None:
            self.player_win = PlayerWindow()
            self.player_win.closed.connect(lambda: setattr(self, "player_win", None))
            self.player_win.edited.connect(self._on_player_edited)
        win = self.player_win
        win.owner_path = self.audio_path      # los cambios de este archivo los guarda esta ventana
        if self.audio_path:
            pos = self.player.position()
            self.player.pause()          # evita que suenen los dos a la vez
            win.open_media(self.audio_path, self._speech() or None, self.speakers, position_ms=pos)
        win.show()
        win.raise_()
        win.activateWindow()
        if not self.audio_path:
            win.choose_file()

    def _on_player_edited(self, kind):
        """El usuario corrigio texto/hablantes (o anadio/elimino una frase) en el reproductor: la lista lo refleja."""
        w = self.player_win
        if w is None or not (w.path and self.audio_path and Path(w.path) == Path(self.audio_path)):
            return                              # otro archivo: el reproductor ya lo guardo por su cuenta
        if kind == "structure":
            self.segments = list(w.segments)     # solo frases: los silencios se recolocan
            self._rebuild_silences(force=True)
        else:
            self._refresh_rows()
        self._changed()

    def _refresh_rows(self):
        """Repinta texto y hablante de todas las filas a partir de los datos (tras editar fuera de la lista)."""
        self._loading = True
        for r, seg in enumerate(self.segments):
            if not seg.get("silence"):
                self.table.item(r, COL_TEXT).setText(seg["text"])
                self._paint_row(r)
        self._loading = False
        self.table.resizeRowsToContents()
        if self.search_norm:
            self._refresh_search(jump=False)

    def _refresh_player_window(self):
        """Si el reproductor esta abierto con este mismo archivo, sus subtitulos siguen las ediciones."""
        w = self.player_win
        if w is not None and w.path and self.audio_path and Path(w.path) == Path(self.audio_path):
            w.set_transcript(self._speech(), self.speakers)

    # ---------- recuperacion ----------
    def open_recovery(self):
        self._save_session()
        RecoveryDialog(self, self.restore_entry).exec()
        self._update_recover_button()

    def restore_entry(self, entry):
        self._stop_worker()
        self._save_session()
        self.close_search()
        self.player.stop()
        self.audio_path = entry["audio"]
        audio_ok = Path(self.audio_path).exists()
        self.player.setSource(QUrl.fromLocalFile(self.audio_path) if audio_ok else QUrl())
        self.speakers = (entry["speakers"] + default_speakers())[:MAX_SPEAKERS]
        self._sync_name_edits()
        self.segments = []
        self._starts = []
        self._speech_end = 0.0
        self.table.setRowCount(0)
        for sg in entry["segments"]:
            self.add_segment(sg["start"], sg["end"], sg["text"], sg.get("speaker"))
        self.title.setText(Path(self.audio_path).name)
        self.stack.setCurrentIndex(1)
        self.dirty = not entry.get("exported")
        self.transcript_complete = entry.get("complete")
        self.table.resizeRowsToContents()
        note = "" if audio_ok else " · el audio original ya no está en su sitio (puedes revisar y guardar el texto)"
        self._rebuild_silences()
        self.say(f"Recuperada · {self._speech_count()} frases{note}"
                 + (" · " + self._resume_hint() if audio_ok and self.transcript_complete is False else ""))
        self._update_save_state()
        self._refresh_transcribe_button()

    def startup(self):
        self.first_run_welcome()
        self.offer_recovery()

    def offer_recovery(self):
        fresh = [e for e in recovery.pending() if not e.get("offered")]
        if not fresh:
            return
        for e in fresh:
            recovery.update_flags(e["file"], offered=True)
        QMessageBox.information(
            self, "Trabajo sin guardar",
            f"La última vez quedó sin exportar: «{fresh[0]['audio_name']}»"
            + (f" y {len(fresh) - 1} más" if len(fresh) > 1 else "") +
            ".\n\nTe abro «Recuperar archivos» para que lo recuperes.")
        self.open_recovery()

    def eventFilter(self, obj, ev):
        if obj is self.stack and ev.type() == QEvent.Resize:
            self.card.place()
        return super().eventFilter(obj, ev)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout.start()

    def closeEvent(self, e):
        busy = bool(self.worker and self.worker.isRunning())
        detecting = bool(self.diar_worker and self.diar_worker.isRunning())
        if self.segments and (self.dirty or busy or detecting):
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(f"¿Cerrar {APP_NAME}?")
            box.setText("Hay una transcripción que no has exportado (a Word, PDF, .odt o .txt)."
                        + ("\nLa transcripción sigue en marcha y se interrumpirá." if busy else "")
                        + ("\nLa detección de hablantes sigue en marcha y se interrumpirá." if detecting else ""))
            box.setInformativeText("Si cierras, se guarda una copia y podrás recuperarla desde "
                                   "«Recuperar archivos» al volver a abrir la app.")
            b_save = box.addButton("Exportar…", QMessageBox.AcceptRole)
            b_close = box.addButton("Cerrar", QMessageBox.DestructiveRole)
            b_cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
            box.setDefaultButton(b_cancel)
            box.setEscapeButton(b_cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_save:
                if not self.export_transcript():
                    e.ignore()
                    return
            elif clicked is not b_close:
                e.ignore()
                return
        if self.player_win is not None:
            self.player_win.close()
        self._stop_worker()
        self._save_session()
        self.player.stop()
        super().closeEvent(e)
