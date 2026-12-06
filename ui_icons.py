from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def arrow_asset_paths() -> tuple[str, str]:
    assets = Path(__file__).resolve().parent / "assets" / "icons"
    return (
        (assets / "chevron-down.svg").as_posix(),
        (assets / "chevron-up.svg").as_posix(),
    )


def icon(name: str, color: str = "#dce7f7") -> QIcon:
    """Draw compact, consistent vector-like icons without external assets."""
    pixmap = QPixmap(QSize(24, 24))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if name == "lock":
        painter.drawRoundedRect(QRectF(5, 10, 14, 10), 2, 2)
        painter.drawArc(QRectF(8, 3, 8, 12), 0, 180 * 16)
    elif name == "unlock":
        painter.drawRoundedRect(QRectF(5, 10, 14, 10), 2, 2)
        painter.drawArc(QRectF(8, 3, 8, 12), 35 * 16, 145 * 16)
    elif name == "settings":
        for y, x in ((6, 9), (12, 15), (18, 7)):
            painter.drawLine(3, y, 21, y)
            painter.drawEllipse(QRectF(x - 2, y - 2, 4, 4))
    elif name == "capture":
        painter.drawLine(4, 9, 4, 4); painter.drawLine(4, 4, 9, 4)
        painter.drawLine(15, 4, 20, 4); painter.drawLine(20, 4, 20, 9)
        painter.drawLine(4, 15, 4, 20); painter.drawLine(4, 20, 9, 20)
        painter.drawLine(15, 20, 20, 20); painter.drawLine(20, 20, 20, 15)
    elif name == "pointer":
        path = QPainterPath()
        path.moveTo(5, 2); path.lineTo(5, 20); path.lineTo(9, 16)
        path.lineTo(13, 22); path.lineTo(16, 20); path.lineTo(12, 14)
        path.lineTo(20, 14); path.closeSubpath()
        painter.setBrush(QColor(color))
        painter.drawPath(path)
    elif name == "translate":
        painter.drawLine(4, 6, 13, 6); painter.drawLine(8.5, 4, 8.5, 8)
        painter.drawLine(5, 9, 12, 3); painter.drawLine(5, 3, 12, 9)
        painter.drawLine(14, 14, 21, 14); painter.drawLine(17.5, 10, 17.5, 18)
        painter.drawLine(14, 18, 21, 10)
    elif name == "delete":
        painter.drawLine(4, 7, 20, 7); painter.drawLine(9, 4, 15, 4)
        painter.drawRoundedRect(QRectF(6, 8, 12, 13), 1, 1)
        painter.drawLine(10, 11, 10, 18); painter.drawLine(14, 11, 14, 18)
    elif name == "add":
        painter.drawLine(12, 4, 12, 20); painter.drawLine(4, 12, 20, 12)
    elif name == "popup":
        painter.drawRoundedRect(QRectF(3, 4, 18, 13), 2, 2)
        painter.drawLine(8, 21, 16, 21); painter.drawLine(12, 17, 12, 21)
    elif name == "play":
        path = QPainterPath(); path.moveTo(7, 4); path.lineTo(20, 12); path.lineTo(7, 20); path.closeSubpath()
        painter.setBrush(QColor(color)); painter.drawPath(path)
    elif name == "pause":
        painter.drawRoundedRect(QRectF(6, 4, 4, 16), 1, 1); painter.drawRoundedRect(QRectF(14, 4, 4, 16), 1, 1)
    elif name == "close":
        painter.drawLine(5, 5, 19, 19); painter.drawLine(19, 5, 5, 19)
    elif name == "theme":
        painter.drawEllipse(QRectF(4, 4, 16, 16)); painter.drawLine(12, 4, 12, 20)
    elif name == "chevron-right":
        painter.drawLine(9, 5, 16, 12); painter.drawLine(16, 12, 9, 19)
    elif name == "chevron-down":
        painter.drawLine(5, 9, 12, 16); painter.drawLine(12, 16, 19, 9)
    painter.end()
    return QIcon(pixmap)
