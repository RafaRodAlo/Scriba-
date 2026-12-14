"""Bienvenida de la primera vez: cuatro pasos para saber como se usa."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

from . import APP_NAME, theme

STEPS = [
    ("folder", "1 · Abre un audio",
     "Pulsa «Abrir audio» y elige un archivo mp3, wav, m4a, flac u ogg.\n\n"
     "Todo se queda en tu ordenador: no se envía nada a internet y no hace falta conexión."),
    ("bolt", "2 · Transcríbelo",
     "Pulsa «Transcribir». El texto irá apareciendo poco a poco y puedes empezar a escuchar mientras tanto.\n\n"
     "Modelo «small»: rápido (recomendado). Modelo «medium»: más preciso, pero bastante más lento."),
    ("user", "3 · Escucha y marca las voces",
     "La frase que suena se resalta sola. Con ella seleccionada, pulsa una tecla del 1 al 9 para decir quién habla.\n\n"
     "Ponles nombre en el panel «Hablantes». F2 corrige el texto, Espacio pausa y ← → saltan 5 segundos."),
    ("download", "4 · Exporta tu transcripción",
     "Pulsa «Exportar…», elige el nombre y el formato: .txt u .odt (Word y LibreOffice lo abren).\n\n"
     "Tu revisión se guarda sola junto al audio: si lo vuelves a abrir, continúas justo donde lo dejaste."),
]


class WelcomeDialog(QDialog):
    def __init__(self, parent=None, first_run: bool = True):
        super().__init__(parent)
        self.setWindowTitle("Cómo se usa")
        self.setModal(True)
        self.setFixedSize(560, 460)
        self.step = 0
        self.dont_show = QCheckBox("No volver a mostrar al abrir")
        self.dont_show.setChecked(True)
        self.dont_show.setVisible(first_run)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(theme.logo(34))
        title = QLabel(f"Bienvenido a {APP_NAME}" if first_run else "Cómo se usa")
        title.setProperty("role", "h2")
        head.addWidget(logo)
        head.addWidget(title)
        head.addStretch()
        root.addLayout(head)

        self.card = QFrame()
        self.card.setProperty("card", "true")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(26, 24, 26, 24)
        cl.setSpacing(12)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(56, 56)
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.step_title = QLabel()
        self.step_title.setProperty("role", "title")
        self.step_text = QLabel()
        self.step_text.setWordWrap(True)
        self.step_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        cl.addWidget(self.icon_lbl)
        cl.addWidget(self.step_title)
        cl.addWidget(self.step_text, 1)
        root.addWidget(self.card, 1)

        self.dots = QLabel()
        self.dots.setAlignment(Qt.AlignCenter)
        root.addWidget(self.dots)
        root.addWidget(self.dont_show)

        nav = QHBoxLayout()
        self.btn_skip = QPushButton("Saltar")
        self.btn_skip.setProperty("kind", "ghost")
        self.btn_skip.clicked.connect(self.accept)
        self.btn_prev = QPushButton("Anterior")
        self.btn_prev.clicked.connect(lambda: self.go(-1))
        self.btn_next = QPushButton("Siguiente")
        self.btn_next.setProperty("kind", "primary")
        self.btn_next.clicked.connect(lambda: self.go(1))
        nav.addWidget(self.btn_skip)
        nav.addStretch()
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.btn_next)
        root.addLayout(nav)
        self.show_step()

    def go(self, d: int):
        if d > 0 and self.step == len(STEPS) - 1:
            self.accept()
            return
        self.step = max(0, min(len(STEPS) - 1, self.step + d))
        self.show_step()

    def show_step(self):
        icon_name, title, text = STEPS[self.step]
        pal = theme.current()
        self.icon_lbl.setPixmap(theme.icon(icon_name, "primary", 28).pixmap(28, 28))
        self.icon_lbl.setStyleSheet(f"background:{pal['soft']}; border-radius:28px;")
        self.step_title.setText(title)
        self.step_text.setText(text)
        self.dots.setText(" ".join(
            f"<span style='color:{pal['primary'] if i == self.step else pal['border']};'>●</span>"
            for i in range(len(STEPS))))
        self.dots.setStyleSheet("font-size:16px;")
        last = self.step == len(STEPS) - 1
        self.btn_next.setText("Empezar" if last else "Siguiente")
        self.btn_prev.setEnabled(self.step > 0)
        self.btn_skip.setVisible(not last)
