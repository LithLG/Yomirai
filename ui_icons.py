from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


_ICON_ASSET_DIR = Path(__file__).resolve().parent / "assets" / "icons" / "lucide"
_ICON_FILES = {
    "lock": "lock-keyhole.svg",
    "unlock": "lock-keyhole-open.svg",
    "settings": "settings-2.svg",
    "capture": "scan.svg",
    "pointer": "mouse-pointer.svg",
    "translate": "languages.svg",
    "delete": "trash.svg",
    "add": "plus.svg",
    "popup": "picture-in-picture-2.svg",
    "keyboard": "keyboard.svg",
    "play": "play.svg",
    "pause": "pause.svg",
    "close": "x.svg",
    "theme": "sun-moon.svg",
    "refresh": "refresh-cw.svg",
    "chevron-right": "chevron-right.svg",
    "chevron-down": "chevron-down.svg",
    "chevron-up": "chevron-up.svg",
}
_ICON_SIZE = QSize(24, 24)
_ICON_RENDER_SCALE = 2


def arrow_asset_paths() -> tuple[str, str]:
    """Return the Lucide SVG files used for combo and spin box arrows."""
    return (
        (_ICON_ASSET_DIR / "select-chevron-down.svg").as_posix(),
        (_ICON_ASSET_DIR / "select-chevron-up.svg").as_posix(),
    )


@lru_cache(maxsize=128)
def _render_icon(filename: str, color: str) -> QIcon:
    source_path = _ICON_ASSET_DIR / filename
    try:
        svg = source_path.read_text(encoding="utf-8")
    except OSError:
        return QIcon()

    svg = svg.replace("currentColor", color).replace("#8b98a8", color)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return QIcon()

    scale = _ICON_RENDER_SCALE
    pixmap = QPixmap(_ICON_SIZE.width() * scale, _ICON_SIZE.height() * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(scale)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(
        painter,
        QRectF(0, 0, _ICON_SIZE.width(), _ICON_SIZE.height()),
    )
    painter.end()
    return QIcon(pixmap)


def icon(name: str, color: str = "#dce7f7") -> QIcon:
    """Load a cached, theme-colored Lucide SVG icon."""
    filename = _ICON_FILES.get(name)
    if filename is None:
        return QIcon()

    requested_color = QColor(color)
    if not requested_color.isValid():
        requested_color = QColor("#dce7f7")
    return _render_icon(filename, requested_color.name())
