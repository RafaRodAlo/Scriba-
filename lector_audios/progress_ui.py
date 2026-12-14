"""Tarjeta de progreso en el centro de la lista: avisa de que la app esta trabajando
(modelo cargando, transcribiendo, detectando hablantes) con un porcentaje bien visible, la barra
y una CUENTA ATRAS del tiempo que queda."""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from . import theme

SMOOTHING = 0.35      # peso de cada estimacion nueva (las primeras son muy inestables)


def format_remaining(seconds: float) -> str:
    """Cuenta atras: 3:20, 0:45 o 1:02:05."""
    s = max(0, int(round(seconds)))
    return f"{s // 60}:{s % 60:02d}" if s < 3600 else f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def eta_seconds(elapsed: float, percent: int, start: int = 0):
    """Segundos que faltan segun lo avanzado hasta ahora; None si aun es pronto para saberlo.
    start: porcentaje del que se partio (al continuar una transcripcion a medias no se empieza en 0)."""
    done = percent - start
    if done < 3 or percent >= 100 or elapsed < 5:
        return None
    return elapsed * (100 - percent) / done


class ProgressCard(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("card", "true")
        self.setFixedWidth(460)
        self._cancel_cb = None
        self._t0 = 0.0
        self._percent = 0
        self._start = 0             # porcentaje inicial (al continuar no es 0)
        self._eta = None            # segundos que faltaban en el instante _eta_t
        self._eta_t = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(10)
        self.title = QLabel("")
        self.title.setProperty("role", "h2")
        self.message = QLabel("")
        self.message.setProperty("role", "muted")
        self.message.setWordWrap(True)
        # porcentaje grande + cuenta atras
        big = QHBoxLayout()
        self.pct = QLabel("…")
        self.pct.setProperty("role", "title")
        self.countdown = QLabel("Preparando…")
        self.countdown.setProperty("role", "h2")
        self.countdown.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        big.addWidget(self.pct)
        big.addStretch(1)
        big.addWidget(self.countdown)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)                  # «ocupado» hasta que haya un porcentaje real
        self.bar.setTextVisible(False)
        row = QHBoxLayout()
        self.hint = QLabel("")
        self.hint.setProperty("role", "muted")
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.setCursor(Qt.PointingHandCursor)
        self.cancel_btn.clicked.connect(lambda: self._cancel_cb and self._cancel_cb())
        row.addWidget(self.hint, 1)
        row.addWidget(self.cancel_btn)
        lay.addWidget(self.title)
        lay.addWidget(self.message)
        lay.addLayout(big)
        lay.addWidget(self.bar)
        lay.addLayout(row)
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)
        self.hide()

    # ---- ciclo de vida ----
    def begin(self, title: str, cancel=None, start_percent: int = 0):
        pal = theme.current()
        self.bar.setStyleSheet(
            f"QProgressBar {{ min-height:18px; max-height:18px; border-radius:9px; background:{pal['track']}; }}"
            f"QProgressBar::chunk {{ border-radius:9px; background:{pal['primary']}; }}")
        self._cancel_cb = cancel
        self.cancel_btn.setVisible(cancel is not None)
        self.title.setText(title)
        self.message.setText("Preparando…")
        self.bar.setRange(0, 0)
        self._percent = 0
        self._start = max(0, int(start_percent))
        self._eta = None
        self._t0 = time.time()
        self._tick()
        self._timer.start()
        self.adjustSize()
        self.show()
        self.raise_()
        self.place()

    def finish(self):
        self._timer.stop()
        self.hide()

    # ---- actualizaciones ----
    def set_title(self, text: str):
        self.title.setText(text)

    def set_message(self, text: str):
        self.message.setText(text)

    def set_busy(self):
        self.bar.setRange(0, 0)
        self._percent = 0
        self._eta = None
        self._tick()

    def set_percent(self, value: int):
        if value <= 0:
            return
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 100)
        self._percent = value
        self.bar.setValue(value)
        now = time.time()
        new = eta_seconds(now - self._t0, value, self._start)
        if new is not None:
            current = self.remaining(now)
            # se suaviza para que la cuenta atras no pegue saltos con cada estimacion
            self._eta = new if current is None else (1 - SMOOTHING) * current + SMOOTHING * new
            self._eta_t = now
        self._tick()

    def remaining(self, now=None):
        """Segundos que quedan segun la ultima estimacion, descontando el tiempo ya pasado (None si aun no hay)."""
        if self._eta is None:
            return None
        return max(0.0, self._eta - ((now or time.time()) - self._eta_t))

    def _tick(self):
        if self._percent:
            self.pct.setText(f"{self._percent} %")
        else:
            self.pct.setText("…")
        left = self.remaining()
        if left is None:
            self.countdown.setText("Calculando el tiempo que queda…" if self._percent else "Preparando…")
        elif left <= 0.5:
            self.countdown.setText("Terminando…")
        else:
            self.countdown.setText(f"Quedan {format_remaining(left)}")
        self.hint.setText("Estimación aproximada" if left is not None else "")

    def place(self):
        p = self.parentWidget()
        if p is not None:
            self.move(max(0, (p.width() - self.width()) // 2), max(0, (p.height() - self.height()) // 2))
