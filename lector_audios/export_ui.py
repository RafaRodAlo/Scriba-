"""Dialogo comun de «Exportar»: primero el formato (Word, PDF, .odt, .txt o subtitulos) y como van los tiempos;
despues, donde guardarlo. La eleccion se recuerda para la proxima vez."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from . import i18n, settings
from .exporter import (SUBTITLE_FORMATS, TIMES_BLOCK, TIMES_NONE, TIMES_PHRASE, block_line, build_rows, export_file,
                       normalize_times)

# (extension, nombre en la lista, filtro del dialogo de guardar)
FORMATS = [
    (".docx", "Word (.docx)", "Documento de Word (*.docx)"),
    (".pdf", "PDF (.pdf)", "PDF (*.pdf)"),
    (".odt", "OpenDocument (.odt) · LibreOffice, Word…", "Documento de texto OpenDocument (*.odt)"),
    (".txt", "Texto (.txt)", "Texto (*.txt)"),
    (".srt", "Subtítulos SubRip (.srt)", "Subtítulos SubRip (*.srt)"),
    (".vtt", "Subtítulos WebVTT (.vtt)", "Subtítulos WebVTT (*.vtt)"),
]
EXTENSIONS = tuple(f[0] for f in FORMATS)
DEFAULT_FORMAT = ".docx"
TIMINGS = [
    (TIMES_PHRASE, "Cada intervalo con su hora"),
    (TIMES_BLOCK, "Intervenciones unidas, con inicio y fin"),
    (TIMES_NONE, "Sin tiempos"),
]
PREVIEW_LINES = 3


def saved_timing(prefs) -> str:
    """El modo de tiempos recordado. Antes se guardaba solo «con/sin tiempos» (export_times): sin tiempos se respeta."""
    if "export_timing" in prefs:
        return normalize_times(prefs["export_timing"])
    return TIMES_NONE if prefs.get("export_times") is False else TIMES_PHRASE


class ExportDialog(QDialog):
    def __init__(self, parent, segments, speakers, fmt: str = DEFAULT_FORMAT, timing: str = TIMES_PHRASE):
        super().__init__(parent)
        self.setWindowTitle("Exportar transcripción")
        self.setMinimumWidth(500)
        self._segments, self._speakers = segments, speakers
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(8)
        head = QLabel("Formato")
        head.setProperty("role", "h2")
        self.fmt = QComboBox()
        for ext, label, _f in FORMATS:
            self.fmt.addItem(label, ext)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(fmt)))
        head2 = QLabel("Tiempos")
        head2.setProperty("role", "h2")
        self.timing = QComboBox()
        for mode, label in TIMINGS:
            self.timing.addItem(label, mode)
        self.timing.setCurrentIndex(max(0, self.timing.findData(normalize_times(timing))))
        self.preview = QLabel()
        self.preview.setProperty("role", "muted")
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.PlainText)
        lay.addWidget(head)
        lay.addWidget(self.fmt)
        lay.addSpacing(6)
        lay.addWidget(head2)
        lay.addWidget(self.timing)
        lay.addSpacing(4)
        lay.addWidget(self.preview)
        lay.addSpacing(6)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Guardar como…")
        ok.setProperty("kind", "primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        self.fmt.currentIndexChanged.connect(self._refresh)
        self.timing.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _preview_lines(self, mode: str) -> list[str]:
        rows = build_rows(self._segments, self._speakers, mode)[:PREVIEW_LINES if mode == TIMES_PHRASE else 1]
        if not rows:
            rows = [{"start": 4, "end": 9, "name": "Hablante 1", "text": "Buenos días, empezamos."},
                    {"start": 9, "end": 14, "name": "Hablante 1", "text": "Hoy revisamos el presupuesto."}]
            rows = rows[:PREVIEW_LINES if mode == TIMES_PHRASE else 1]
        return [(ln if len(ln) <= 90 else ln[:87] + "…") for ln in (block_line(r, mode) for r in rows)]

    def _refresh(self):
        subs = self.fmt.currentData() in SUBTITLE_FORMATS
        self.timing.setEnabled(not subs)
        if subs:
            self.preview.setText("Los subtítulos siempre llevan tiempos: cada frase aparece en su momento.")
            return
        self.preview.setText("Así queda:\n" + "\n".join(self._preview_lines(self.timing.currentData())))

    def choice(self) -> dict:
        return {"format": self.fmt.currentData(), "times": self.timing.currentData()}


def choose_options(parent, segments, speakers, prefs=None):
    """Formato y tiempos elegidos ({'format': '.docx', 'times': 'phrase'}) o None si se cancela."""
    prefs = prefs if prefs is not None else {}
    dlg = ExportDialog(parent, segments, speakers, prefs.get("export_format", DEFAULT_FORMAT), saved_timing(prefs))
    if dlg.exec() != QDialog.Accepted:
        return None
    return dlg.choice()


def ask_and_export(parent, audio_path, segments, speakers, prefs=None):
    """Pide formato, tiempos y nombre; guarda y devuelve la ruta (o None si se cancela).
    prefs: las preferencias de la ventana principal, para recordar la eleccion (None = no se recuerda)."""
    opts = choose_options(parent, segments, speakers, prefs)
    if not opts:
        return None
    if prefs is not None:
        prefs["export_format"], prefs["export_timing"] = opts["format"], opts["times"]
        prefs.pop("export_times", None)
        settings.save(prefs)
    ext = opts["format"]
    filt = next(f for e, _l, f in FORMATS if e == ext)
    stem = str(Path(audio_path).with_suffix("")) if audio_path else "transcripcion"
    path, _chosen = QFileDialog.getSaveFileName(parent, "Exportar transcripción", stem + ext, filt)
    if not path:
        return None
    if not path.lower().endswith(EXTENSIONS):     # si escribe otra extension conocida, se respeta
        path += ext
    title = Path(audio_path).stem if audio_path else "Transcripción"
    try:
        export_file(path, segments, speakers, title, times=opts["times"])
    except OSError as exc:
        QMessageBox.critical(parent, "No se pudo exportar", i18n.explain(exc))
        return None
    return path
