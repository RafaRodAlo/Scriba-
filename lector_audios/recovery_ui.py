"""Ventana «Recuperar archivos»."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from . import recovery, shell, theme
from .export_ui import ask_and_export


class RecoveryDialog(QDialog):
    def __init__(self, parent, on_restore):
        super().__init__(parent)
        self.setWindowTitle("Recuperar archivos")
        self.resize(640, 460)
        self.on_restore = on_restore
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)
        title = QLabel("Recuperar archivos")
        title.setProperty("role", "title")
        info = QLabel("La app guarda sola una copia de cada transcripción mientras trabajas. "
                      "Si cerraste por error o se apagó el equipo, tu trabajo está aquí.")
        info.setProperty("role", "muted")
        info.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(info)

        self.list = QListWidget()
        self.list.setStyleSheet(
            f"QListWidget {{ background:{theme.current()['surface']}; border:1px solid {theme.current()['border']};"
            f" border-radius:12px; padding:6px; outline:0; }}"
            f"QListWidget::item {{ padding:10px 12px; border-radius:8px; color:{theme.current()['text']}; }}"
            f"QListWidget::item:selected {{ background:{theme.current()['soft']}; color:{theme.current()['soft_text']}; }}")
        self.list.itemDoubleClicked.connect(lambda _i: self.restore())
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.btn_restore = QPushButton("Recuperar en la app")
        self.btn_restore.setProperty("kind", "primary")
        self.btn_restore.clicked.connect(self.restore)
        self.btn_txt = QPushButton("Exportar…")
        self.btn_txt.clicked.connect(self.export)
        self.btn_show = QPushButton("Ver el archivo")
        self.btn_show.setToolTip("Muestra la copia (un .txt legible) en el Explorador")
        self.btn_show.clicked.connect(self.show_file)
        self.btn_del = QPushButton("Eliminar copia…")
        self.btn_del.clicked.connect(self.remove)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        row.addWidget(self.btn_restore)
        row.addWidget(self.btn_txt)
        row.addWidget(self.btn_show)
        row.addWidget(self.btn_del)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        self.list.clear()
        entries = recovery.list_entries()
        for e in entries:
            state = "ya exportada" if e.get("exported") else "SIN exportar"
            missing = "" if Path(e["audio"]).exists() else " · el audio original no está"
            it = QListWidgetItem(f"{e['audio_name']}\n{e['count']} frases · {recovery.pretty_date(e['saved_at'])}"
                                 f" · {state}{missing}")
            it.setData(Qt.UserRole, e)
            self.list.addItem(it)
        if entries:
            self.list.setCurrentRow(0)
        else:
            it = QListWidgetItem("Todavía no hay copias. Aparecerán aquí al transcribir o revisar un audio.")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
        for b in (self.btn_restore, self.btn_txt, self.btn_show, self.btn_del):
            b.setEnabled(bool(entries))

    def _current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def restore(self):
        e = self._current()
        if e:
            self.on_restore(e)
            self.accept()

    def export(self):
        e = self._current()
        if not e:
            return
        path = ask_and_export(self, e["audio"], e["segments"], e["speakers"], getattr(self.parent(), "prefs", None))
        if not path:
            return
        recovery.update_flags(e["file"], exported=True)
        QMessageBox.information(self, "Exportado", f"Exportado en:\n{path}")
        self.refresh()

    def show_file(self):
        e = self._current()
        if e:
            shell.reveal(e["file"])

    def remove(self):
        e = self._current()
        if not e:
            return
        ans = QMessageBox.question(
            self, "Eliminar copia",
            f"¿Eliminar la copia de recuperación de «{e['audio_name']}» "
            f"({e['count']} frases, {recovery.pretty_date(e['saved_at'])})?\n\n"
            "Solo se borra esta copia. El audio y lo que hayas exportado no se tocan.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans == QMessageBox.Yes:
            recovery.delete(e["file"])
            self.refresh()
