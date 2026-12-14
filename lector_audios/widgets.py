"""Controles propios reutilizados por la ventana principal y el reproductor."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSlider, QStyle


class SeekSlider(QSlider):
    """Barra de reproduccion: un clic en cualquier punto salta alli y se puede arrastrar
    (el QSlider normal solo avanza «por paginas» al hacer clic en la barra)."""

    def _value_at(self, e) -> int:
        x = max(0, min(int(e.position().x()), self.width()))
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), x, max(self.width(), 1))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setSliderDown(True)                      # emite sliderPressed
            self.setSliderPosition(self._value_at(e))     # emite sliderMoved
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.setSliderPosition(self._value_at(e))
            e.accept()
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.isSliderDown():
            self.setSliderDown(False)                     # emite sliderReleased
            e.accept()
        else:
            super().mouseReleaseEvent(e)
