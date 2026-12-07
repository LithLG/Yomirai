from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QRubberBand, QWidget

from capture.window_z_order import ensure_native_topmost


class RegionSelector(QWidget):
    region_selected = Signal(QRect)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Selecione a região do diálogo")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.CrossCursor)

        screens = QGuiApplication.screens()
        geometry = QRect()
        for screen in screens:
            geometry = geometry.united(screen.geometry())
        self.setGeometry(geometry)
        self._ensure_topmost_on_show = True

        self._origin = None
        self._finished = False
        self._rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self)
        self._rubber_band.setStyleSheet("border: 2px solid #46a1ff; background: rgba(70,161,255,35);")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._ensure_topmost_on_show:
            self._ensure_topmost_on_show = False
            ensure_native_topmost(self)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 55))
        painter.setPen(QPen(QColor(255, 255, 255, 230)))
        painter.drawText(24, 42, "Arraste para selecionar a área do diálogo • Esc para cancelar")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._rubber_band.setGeometry(QRect(self._origin, self._origin))
            self._rubber_band.show()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._origin is not None:
            current = event.position().toPoint()
            self._rubber_band.setGeometry(QRect(self._origin, current).normalized())

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return
        local_rect = self._rubber_band.geometry().normalized()
        global_top_left = self.mapToGlobal(local_rect.topLeft())
        global_rect = QRect(global_top_left, local_rect.size())
        self._rubber_band.hide()
        self._finished = True
        self.close()
        self.region_selected.emit(global_rect)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._finished = True
            self.close()
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        super().closeEvent(event)
        if not self._finished:
            self._finished = True
            self.cancelled.emit()
