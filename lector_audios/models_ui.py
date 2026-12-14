"""Ayuda sobre los modelos de voz (small / medium): para que sirve cada uno y donde se guardan."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout)

from . import EXE_NAME, theme
from .paths import bundled_models_dir, download_dir, model_installed, model_root

MODEL_INFO = {
    "small": {
        "short": "rápido",
        "size": "unos 460 MB",
        "use": "Para casi todo: reuniones, entrevistas, clases. Rápido y con buena precisión. Es el recomendado.",
        "speed": "Suele tardar parecido a lo que dura el audio, o menos (en un PC sin tarjeta gráfica).",
    },
    "medium": {
        "short": "más preciso",
        "size": "unos 1,5 GB",
        "use": "Para audios difíciles: ruido, acentos marcados, voces poco claras o mala grabación. "
               "Más preciso, pero tarda bastante más.",
        "speed": "Tarda bastante más que «small» (en una prueba, unas 2,5 veces más). Úsalo solo si «small» comete muchos errores.",
    },
}


def model_label(name: str) -> str:
    info = MODEL_INFO[name]
    if model_installed(name):
        return f"{name} · {info['short']}"
    return f"{name} · sin descargar"


class ModelsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Modelos de transcripción")
        self.setMinimumWidth(620)
        pal = theme.current()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 20)
        lay.setSpacing(12)
        title = QLabel("¿Qué modelo elijo?")
        title.setProperty("role", "title")
        intro = QLabel("El modelo es el «cerebro» que convierte la voz en texto. Todo funciona en tu ordenador. "
                       "Un modelo más grande acierta más, pero pesa más y tarda más.")
        intro.setProperty("role", "muted")
        intro.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(intro)

        for name, info in MODEL_INFO.items():
            card = QFrame()
            card.setProperty("card", "true")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(6)
            head = QHBoxLayout()
            h = QLabel(name)
            h.setProperty("role", "h2")
            head.addWidget(h)
            if model_installed(name):
                state, color = ("Incluido en la app ✔" if model_root(name) == bundled_models_dir() else "Descargado ✔"), pal["ok"]
            else:
                state, color = "Hay que descargarlo", pal["err"]
            badge = QLabel(state)
            badge.setStyleSheet(f"color:{color}; font-weight:600;")
            head.addStretch()
            head.addWidget(badge)
            cl.addLayout(head)
            for text in (info["use"], f"Tamaño: {info['size']}.  {info['speed']}"):
                lb = QLabel(text)
                lb.setWordWrap(True)
                cl.addWidget(lb)
            lay.addWidget(card)

        target = download_dir()
        beside_exe = target == bundled_models_dir()
        where = (f"la carpeta <b>models</b>, al lado de {EXE_NAME}" if beside_exe else
                 f"tu carpeta de usuario de Windows (la de al lado de {EXE_NAME} no se puede escribir)")
        how = QLabel(
            "<b>Cómo descargar «medium»:</b> elígelo en la lista y pulsa «Transcribir». La app te avisará y "
            "lo descargará sola (hace falta internet, solo la primera vez). Después funciona sin conexión.<br><br>"
            f"<b>En tu equipo se guardará en</b> {where}:"
        )
        how.setWordWrap(True)
        how.setTextFormat(Qt.RichText)
        lay.addWidget(how)
        path = QLabel(str(target))
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path.setWordWrap(True)
        path.setStyleSheet(f"background:{pal['soft']}; color:{pal['soft_text']}; border-radius:8px; padding:8px 10px;")
        lay.addWidget(path)
        note = QLabel("Si no tienes internet, copia dentro de esa carpeta la subcarpeta "
                      "«models--Systran--faster-whisper-medium» desde otro ordenador donde ya lo tengas. "
                      "Los tamaños son aproximados.")
        note.setProperty("role", "muted")
        note.setWordWrap(True)
        lay.addWidget(note)

        row = QHBoxLayout()
        open_btn = QPushButton("Abrir esa carpeta")
        open_btn.clicked.connect(lambda: os.startfile(str(download_dir())))
        copy_btn = QPushButton("Copiar ruta")
        copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(str(download_dir())))
        close = QPushButton("Entendido")
        close.setProperty("kind", "primary")
        close.clicked.connect(self.accept)
        row.addWidget(open_btn)
        row.addWidget(copy_btn)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)
