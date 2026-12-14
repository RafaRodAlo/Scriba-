"""Reproductor con subtitulos: reproduce un audio o video y muestra solos, sobre la imagen,
los subtitulos de la transcripcion segun el tiempo. Con el panel «Editar» se puede corregir en directo el texto
y el hablante de la frase que suena, anadir la que falte (voces que se pisan) o eliminar una.
No usa ningun modelo: solo lee lo ya transcrito."""
import bisect
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, QSizeF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QPen, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QGraphicsVideoItem
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QGraphicsRectItem, QGraphicsScene, QGraphicsTextItem, QGraphicsView,
    QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QVBoxLayout, QWidget,
)

from . import APP_NAME, i18n, project, recovery, subtitles, theme
from .exporter import fmt_time
from .widgets import SeekSlider

MEDIA_FILTER = "Audio y vídeo (*.mp3 *.wav *.m4a *.flac *.ogg *.opus *.aac *.wma *.mp4 *.mkv *.mov *.webm *.avi);;Todos (*.*)"
NEW_PHRASE_SECONDS = 2.0


class SubtitleView(QGraphicsView):
    """Video con el subtitulo superpuesto, abajo y centrado (en un audio sin imagen, grande y al centro)."""
    double_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setBackgroundBrush(QBrush(QColor("#000000")))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.video = QGraphicsVideoItem()
        self.scene_.addItem(self.video)
        self.box = QGraphicsRectItem()
        self.box.setBrush(QBrush(QColor(0, 0, 0, 170)))
        self.box.setPen(QPen(Qt.NoPen))
        self.box.setZValue(10)
        self.scene_.addItem(self.box)
        self.text = QGraphicsTextItem()
        self.text.setDefaultTextColor(QColor("#FFFFFF"))
        self.text.setZValue(11)
        self.scene_.addItem(self.text)
        self.has_video = False
        self.enabled = True
        self.scale_factor = 1.0
        self._shown = ""
        self._layout()

    # ---- estado ----
    def set_has_video(self, has: bool):
        self.has_video = has
        self._layout()

    def set_enabled(self, on: bool):
        self.enabled = on
        self._apply()

    def set_scale(self, factor: float):
        self.scale_factor = max(0.6, min(2.5, factor))
        self._layout()

    def set_subtitle(self, text: str):
        self._shown = text
        self._apply()

    def shown_text(self) -> str:
        """Texto que se esta viendo ahora mismo (vacio si no hay subtitulo o estan desactivados)."""
        return self._shown if self.enabled and self.box.isVisible() else ""

    # ---- dibujo ----
    def _apply(self):
        show = bool(self._shown) and self.enabled
        self.text.setVisible(show)
        self.box.setVisible(show)
        if show:
            self.text.setPlainText(self._shown)
            self._layout()

    def _layout(self):
        w, h = max(self.viewport().width(), 1), max(self.viewport().height(), 1)
        self.scene_.setSceneRect(0, 0, w, h)
        self.video.setSize(QSizeF(w, h))
        px = max(14, int(h * (0.045 if self.has_video else 0.07) * self.scale_factor))
        self.text.setFont(QFont("Segoe UI", -1, QFont.DemiBold))
        font = self.text.font()
        font.setPixelSize(px)
        self.text.setFont(font)
        self.text.setTextWidth(w * 0.86)
        opt = self.text.document().defaultTextOption()
        opt.setAlignment(Qt.AlignCenter)
        self.text.document().setDefaultTextOption(opt)
        tr = self.text.boundingRect()
        x = (w - tr.width()) / 2
        y = h * 0.92 - tr.height() if self.has_video else (h - tr.height()) / 2
        self.text.setPos(x, max(0.0, y))
        pad = px * 0.35
        self.box.setRect(QRectF(x - pad, max(0.0, y) - pad / 2, tr.width() + 2 * pad, tr.height() + pad))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout()

    def mouseDoubleClickEvent(self, e):
        self.double_clicked.emit()


class PlayerWindow(QMainWindow):
    closed = Signal()
    edited = Signal(str)          # «fields» (texto/hablante) o «structure» (se anadio o elimino una frase)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Reproductor · {APP_NAME}")
        self.resize(1080, 660)
        self.track = subtitles.Track([])
        self.segments: list[dict] = []        # frases (sin silencios), ordenadas; los dict se comparten con la ventana principal
        self.speakers = project.default_speakers()
        self.path = None
        self.owner_path = None                # archivo de la ventana principal: ella guarda los cambios de ese archivo
        self._slider_drag = False
        self._pending_pos = 0
        self._autoplay = False
        self._cur = None                      # frase cargada en el panel de edicion
        self._new = None                      # (inicio, fin) si se esta escribiendo una frase nueva
        self._loading_panel = False

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.view = SubtitleView()
        self.player.setVideoOutput(self.view.video)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.hasVideoChanged.connect(self.view.set_has_video)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_player_error)
        self.view.double_clicked.connect(self.toggle_fullscreen)
        self.view.viewport().installEventFilter(self)

        central = QWidget()
        central.setObjectName("central")
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(self.view, 1)
        self.controls = self._build_controls()
        left.addWidget(self.controls)
        outer.addLayout(left, 1)
        self.panel = self._build_panel()
        outer.addWidget(self.panel)
        self.setCentralWidget(central)

        self._hide_controls = QTimer(self, singleShot=True, interval=2500)
        self._hide_controls.timeout.connect(self._hide_controls_in_fullscreen)

        for key, fn in (("Space", self.toggle_play), ("Left", lambda: self.seek_rel(-5000)),
                        ("Right", lambda: self.seek_rel(5000)), ("S", lambda: self.btn_subs.click()),
                        ("E", lambda: self.btn_edit.click()), ("F", self.toggle_fullscreen), ("Esc", self.exit_fullscreen),
                        ("Ctrl++", lambda: self.view.set_scale(self.view.scale_factor + 0.15)),
                        ("Ctrl+=", lambda: self.view.set_scale(self.view.scale_factor + 0.15)),
                        ("Ctrl+-", lambda: self.view.set_scale(self.view.scale_factor - 0.15)),
                        ("0", lambda: self._assign_speaker(None))):
            QShortcut(QKeySequence(key), self).activated.connect(fn)
        for k in range(9):
            QShortcut(QKeySequence(str(k + 1)), self).activated.connect(lambda k=k: self._assign_speaker(k))
        self._refresh_play_icon()

    # ---------- construccion ----------
    def _btn(self, text, slot, icon=None, tip=None, checkable=False):
        b = QPushButton(text)
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        if icon:
            b.setIcon(theme.icon(icon, "text2", 18))
        if tip:
            b.setToolTip(tip)
        b.setCheckable(checkable)
        b.clicked.connect(slot)
        return b

    def _build_controls(self):
        bar = QFrame()
        bar.setProperty("card", "true")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(8)
        self.slider = SeekSlider(Qt.Horizontal)
        self.slider.setFocusPolicy(Qt.NoFocus)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_slider_drag", True))
        self.slider.sliderReleased.connect(self._slider_released)
        self.slider.sliderMoved.connect(self.player.setPosition)     # se oye/ve mientras arrastras
        outer.addWidget(self.slider)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_play = self._btn("", self.toggle_play, tip="Reproducir / pausa (Espacio)")
        self.btn_play.setProperty("kind", "primary")
        self.btn_play.setFixedSize(42, 42)
        self.btn_play.setStyleSheet("border-radius:21px; padding:0;")
        row.addWidget(self.btn_play)
        row.addWidget(self._btn("−5 s", lambda: self.seek_rel(-5000), tip="Retroceder 5 s (←)"))
        row.addWidget(self._btn("+5 s", lambda: self.seek_rel(5000), tip="Avanzar 5 s (→)"))
        self.lbl_time = QLabel("00:00:00 / 00:00:00")
        self.lbl_time.setProperty("role", "muted")
        row.addWidget(self.lbl_time)
        row.addStretch(1)
        self.info = QLabel("")
        self.info.setProperty("role", "muted")
        row.addWidget(self.info)
        row.addStretch(1)
        self.btn_edit = self._btn("Editar", self._toggle_panel, tip="Corregir en directo el texto y el hablante (E)", checkable=True)
        row.addWidget(self.btn_edit)
        self.btn_subs = self._btn("Subtítulos", self._toggle_subs, tip="Mostrar u ocultar los subtítulos (S)", checkable=True)
        self.btn_subs.setChecked(True)
        row.addWidget(self.btn_subs)
        row.addWidget(self._btn("A−", lambda: self.view.set_scale(self.view.scale_factor - 0.15), tip="Letra más pequeña (Ctrl −)"))
        row.addWidget(self._btn("A+", lambda: self.view.set_scale(self.view.scale_factor + 0.15), tip="Letra más grande (Ctrl +)"))
        self.speed = QComboBox()
        self.speed.setFocusPolicy(Qt.NoFocus)
        for s in ["0.5x", "0.75x", "1x", "1.25x", "1.5x", "2x"]:
            self.speed.addItem(s.replace(".", ","), float(s[:-1]))
        self.speed.setCurrentIndex(2)
        self.speed.currentIndexChanged.connect(lambda: self.player.setPlaybackRate(self.speed.currentData()))
        row.addWidget(self.speed)
        self.volume = QSlider(Qt.Horizontal)
        self.volume.setFocusPolicy(Qt.NoFocus)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(90)
        self.volume.setToolTip("Volumen")
        self.volume.valueChanged.connect(lambda v: self.audio.setVolume(v / 100))
        self.audio.setVolume(0.8)
        row.addWidget(self.volume)
        row.addWidget(self._btn("Pantalla completa", self.toggle_fullscreen, tip="Pantalla completa (F o doble clic; Esc para salir)"))
        row.addWidget(self._btn("Abrir…", self.choose_file, "folder", "Abrir otro audio o vídeo"))
        outer.addLayout(row)
        return bar

    def _build_panel(self):
        panel = QFrame()
        panel.setProperty("card", "true")
        panel.setFixedWidth(340)
        panel.setVisible(False)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        title = QLabel("Editar en directo")
        title.setProperty("role", "h2")
        lay.addWidget(title)
        self.lbl_when = QLabel("")
        self.lbl_when.setProperty("role", "muted")
        self.lbl_when.setWordWrap(True)
        lay.addWidget(self.lbl_when)
        lay.addWidget(self._small("Hablante"))
        self.cmb_speaker = QComboBox()
        self.cmb_speaker.setFocusPolicy(Qt.NoFocus)
        self.cmb_speaker.activated.connect(self._speaker_chosen)
        lay.addWidget(self.cmb_speaker)
        self.lbl_also = QLabel("")
        self.lbl_also.setProperty("role", "muted")
        self.lbl_also.setWordWrap(True)
        lay.addWidget(self.lbl_also)
        lay.addWidget(self._small("Texto"))
        self.txt = QPlainTextEdit()
        self.txt.setPlaceholderText("Aquí aparece la frase que suena. Escribe para corregirla.")
        self.txt.installEventFilter(self)
        self.txt.textChanged.connect(self._text_changed)
        lay.addWidget(self.txt, 1)
        self.btn_save = self._btn("Guardar texto", self._save_text, tip="Guarda el texto (Ctrl+Intro)")
        self.btn_save.setProperty("kind", "primary")
        lay.addWidget(self.btn_save)
        QShortcut(QKeySequence("Ctrl+Return"), self.txt).activated.connect(self._save_text)
        nav = QHBoxLayout()
        nav.addWidget(self._btn("◀ Anterior", lambda: self._jump(-1), tip="Ir a la frase anterior"))
        nav.addWidget(self._btn("Siguiente ▶", lambda: self._jump(1), tip="Ir a la frase siguiente"))
        lay.addLayout(nav)
        self.btn_add = self._btn("Añadir frase aquí", self._start_new,
                                 tip="Para lo que Whisper no oyó (por ejemplo, una voz de fondo que se pisa): añade una frase en este instante")
        lay.addWidget(self.btn_add)
        self.btn_del = self._btn("Eliminar frase…", self._delete_current, tip="Elimina la frase actual (pide confirmación)")
        lay.addWidget(self.btn_del)
        hint = QLabel("Con la ventana activa (y sin escribir): teclas 1 a 9 = hablante, 0 = sin asignar. "
                      "Al escribir, el vídeo se pausa solo.")
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        return panel

    def _small(self, text):
        lb = QLabel(text)
        lb.setProperty("role", "section")
        return lb

    # ---------- abrir ----------
    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Abrir audio o vídeo", "", MEDIA_FILTER)
        if path:
            self.open_media(path)

    def open_media(self, path, segments=None, speakers=None, position_ms=0, autoplay=False):
        """Abre el archivo. Si no se dan las frases, busca la transcripcion guardada de ese archivo."""
        self.path = str(path)
        self._pending_pos = int(position_ms)
        self._autoplay = autoplay
        self._new = None
        self.setWindowTitle(f"{Path(path).name} · Reproductor")
        if segments is None:
            segments, speakers = self._saved_transcript(self.path)
        self.set_transcript(segments, speakers)
        self.player.setSource(QUrl.fromLocalFile(self.path))

    @staticmethod
    def _saved_transcript(path):
        session = project.load_session(path)
        if session:
            return session[1], session[0]
        entry = recovery.get(path)
        if entry:
            return entry["segments"], entry["speakers"]
        return [], project.default_speakers()

    def set_transcript(self, segments, speakers):
        self.speakers = list(speakers or project.default_speakers())
        self.segments = sorted(segments or [], key=lambda s: s["start"])
        self._rebuild_track()
        self._fill_speaker_combo()
        self._sync_panel(force=False)

    def _rebuild_track(self):
        self.track = subtitles.Track(subtitles.build_cues(self.segments, self.speakers))
        self.info.setText(f"{len(self.track)} subtítulos" if len(self.track) else "Este archivo aún no está transcrito")
        self.refresh_text()

    # ---------- reproduccion ----------
    def toggle_play(self):
        self._poke_controls()
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def seek_rel(self, ms):
        self._poke_controls()
        self.player.setPosition(max(0, self.player.position() + ms))

    def _slider_released(self):
        self._slider_drag = False
        self.player.setPosition(self.slider.value())

    def _on_player_error(self, error, message):
        """El motivo en español; el mensaje original de Qt (a veces en inglés) queda en la ayuda emergente."""
        self.info.setText(f"No se pudo reproducir: {i18n.player_error(error)}")
        self.info.setToolTip(message)

    def _on_status(self, status):
        if status == QMediaPlayer.LoadedMedia:
            if self._pending_pos:
                self.player.setPosition(self._pending_pos)
                self._pending_pos = 0
            if self._autoplay:
                self._autoplay = False
                self.player.play()

    def _on_state(self, _state):
        self._refresh_play_icon()
        if self.isFullScreen():
            self._poke_controls()

    def _on_duration(self, d):
        self.slider.setRange(0, d)
        self._update_time(self.player.position())

    def _on_position(self, ms):
        if not self._slider_drag:
            self.slider.setValue(ms)
        self._update_time(ms)
        self.refresh_text()
        if self.panel.isVisible():
            self._sync_panel(force=False)

    def _update_time(self, ms):
        self.lbl_time.setText(f"{fmt_time(ms / 1000)} / {fmt_time(self.player.duration() / 1000)}")

    def refresh_text(self):
        self.view.set_subtitle(self.track.at(self.player.position() / 1000))

    def _refresh_play_icon(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.btn_play.setIcon(theme.icon("pause" if playing else "play", "on_primary", 22))

    def _toggle_subs(self):
        self.view.set_enabled(self.btn_subs.isChecked())

    # ---------- edicion en directo ----------
    def _toggle_panel(self):
        on = self.btn_edit.isChecked()
        self.panel.setVisible(on and not self.isFullScreen())
        if on:
            self._sync_panel(force=True)

    def _seg_at(self, t):
        starts = [s["start"] for s in self.segments]
        i = bisect.bisect_right(starts, t) - 1
        return self.segments[i] if i >= 0 and t < self.segments[i]["end"] else None

    def _editing(self) -> bool:
        return self.txt.hasFocus() or self._new is not None

    def _sync_panel(self, force):
        """El panel sigue a la frase que suena, salvo que estes escribiendo (para no pisarte el texto)."""
        if not self.panel.isVisible() or (self._editing() and not force):
            return
        if force:
            self._new = None
        seg = self._seg_at(self.player.position() / 1000)
        if seg is self._cur and not force:
            return
        self._cur = seg
        self._load_panel()

    def _load_panel(self):
        self._loading_panel = True
        seg = self._cur
        if self._new is not None:
            a, b = self._new
            self.lbl_when.setText(f"Frase NUEVA · {fmt_time(a)} – {fmt_time(b)}")
            self.txt.setPlainText("")
            self.cmb_speaker.setCurrentIndex(0)
            self.lbl_also.setText("Escribe lo que se dice y pulsa «Guardar texto».")
        elif seg is None:
            self.lbl_when.setText("No hay ninguna frase en este instante. Puedes añadir una con «Añadir frase aquí».")
            self.txt.setPlainText("")
            self.cmb_speaker.setCurrentIndex(0)
            self.lbl_also.setText("")
        else:
            self.lbl_when.setText(f"Frase actual · {fmt_time(seg['start'])} – {fmt_time(seg['end'])}")
            self.txt.setPlainText(seg["text"])
            idx = seg.get("speaker")
            self.cmb_speaker.setCurrentIndex(0 if idx is None else idx + 1)
            also = seg.get("also") or []
            self.lbl_also.setText("También habla: " + ", ".join(self.speakers[a] for a in also) if also else "")
        has_seg = seg is not None and self._new is None
        self.btn_del.setEnabled(has_seg)
        self.btn_save.setEnabled(self._new is not None or has_seg)
        self.btn_add.setEnabled(self._new is None)
        self.cmb_speaker.setEnabled(self._new is not None or has_seg)
        self.txt.setReadOnly(not (self._new is not None or has_seg))
        self._loading_panel = False
        self._text_changed()

    def _fill_speaker_combo(self):
        self.cmb_speaker.blockSignals(True)
        self.cmb_speaker.clear()
        self.cmb_speaker.addItem("Sin asignar", None)
        for i, n in enumerate(self.speakers):
            self.cmb_speaker.addItem(f"{i + 1} · {n}", i)
        self.cmb_speaker.blockSignals(False)

    def _text_changed(self):
        if self._loading_panel:
            return
        dirty = self._new is not None or (self._cur is not None and self.txt.toPlainText() != self._cur["text"])
        self.btn_save.setText("Guardar texto  ●" if dirty else "Guardar texto")

    def _speaker_chosen(self, _i):
        idx = self.cmb_speaker.currentData()
        if self._new is None:
            self._assign_speaker(idx)

    def _assign_speaker(self, idx):
        if not self.panel.isVisible() or self._cur is None or self._new is not None or self.txt.hasFocus():
            return
        self._cur["speaker"] = idx
        self.cmb_speaker.setCurrentIndex(0 if idx is None else idx + 1)
        self._finish_edit("fields")

    def _save_text(self):
        text = " ".join(self.txt.toPlainText().split())
        if self._new is not None:
            if not text:
                return
            a, b = self._new
            seg = {"start": a, "end": b, "text": text, "speaker": self.cmb_speaker.currentData()}
            self._new = None
            self.segments.append(seg)
            self.segments.sort(key=lambda s: s["start"])
            self._cur = seg
            self._finish_edit("structure")
        elif self._cur is not None:
            self._cur["text"] = text
            self._finish_edit("fields")
        self.txt.clearFocus()

    def _start_new(self):
        self.player.pause()
        t = self.player.position() / 1000
        nxt = [s["start"] for s in self.segments if s["start"] > t]
        end = min(t + NEW_PHRASE_SECONDS, nxt[0]) if nxt else t + NEW_PHRASE_SECONDS
        self._new = (t, max(end, t + 0.3))
        self._load_panel()
        self.txt.setFocus()

    def _delete_current(self):
        seg = self._cur
        if seg is None or self._new is not None:
            return
        resumen = seg["text"] if len(seg["text"]) <= 70 else seg["text"][:67] + "…"
        ans = QMessageBox.question(
            self, "Eliminar frase",
            f"¿Eliminar la frase de {fmt_time(seg['start'])} «{resumen}»?\n\nSolo se quita de la transcripción; el audio o vídeo no se toca.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return
        self.segments.remove(seg)
        self._cur = None
        self._finish_edit("structure")

    def _jump(self, direction):
        if self._cur is not None and self._new is None and self.txt.toPlainText() != self._cur["text"]:
            self._save_text()
        t = self.player.position() / 1000
        starts = [s["start"] for s in self.segments]
        if direction > 0:
            i = bisect.bisect_right(starts, t + 0.05)
        else:
            cur = self._seg_at(t)
            ref = cur["start"] if cur is not None and t - cur["start"] < 1.0 else t
            i = bisect.bisect_left(starts, ref - 0.001) - 1
        if 0 <= i < len(self.segments):
            self._new = None
            self.player.setPosition(int(self.segments[i]["start"] * 1000))
            self._cur = None
            self._sync_panel(force=True)

    def _finish_edit(self, kind):
        self._rebuild_track()
        self._load_panel()
        self._persist()
        self.edited.emit(kind)

    def _persist(self):
        """Archivo suelto (no el de la ventana principal): se guarda aqui. Si es el de la principal, ella lo guarda."""
        if self.path and (self.owner_path is None or Path(self.path) != Path(self.owner_path)):
            try:
                project.save_session(self.path, self.speakers, self.segments)
                recovery.write(self.path, self.speakers, self.segments, exported=False)
            except OSError:
                pass

    def eventFilter(self, obj, ev):
        txt = getattr(self, "txt", None)           # el filtro se instala antes de crear el panel
        if txt is not None and obj is txt and ev.type() == QEvent.FocusIn and not txt.isReadOnly():
            self.player.pause()                       # al escribir, el video se detiene
        elif obj is self.view.viewport() and ev.type() == QEvent.MouseMove:
            self._poke_controls()
        return super().eventFilter(obj, ev)

    # ---------- pantalla completa ----------
    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.exit_fullscreen()
        else:
            self.panel.setVisible(False)
            self.showFullScreen()
            self._poke_controls()

    def exit_fullscreen(self):
        if self.isFullScreen():
            self._hide_controls.stop()
            self.showNormal()
            self.controls.setVisible(True)
            self.panel.setVisible(self.btn_edit.isChecked())

    def _poke_controls(self):
        """En pantalla completa los controles aparecen al mover el raton o pulsar una tecla y se esconden solos."""
        if self.isFullScreen():
            self.controls.setVisible(True)
            self._hide_controls.start()

    def _hide_controls_in_fullscreen(self):
        if self.isFullScreen() and self.player.playbackState() == QMediaPlayer.PlayingState and not self.slider.isSliderDown():
            self.controls.setVisible(False)

    def closeEvent(self, e):
        if self._cur is not None and self._new is None and self.txt.toPlainText() != self._cur["text"]:
            self._save_text()                          # no perder una correccion a medio escribir
        self.player.stop()
        self.closed.emit()
        super().closeEvent(e)
