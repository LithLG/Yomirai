from __future__ import annotations

import os
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from ui_icons import _ICON_ASSET_DIR, _ICON_FILES, arrow_asset_paths, icon


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("name", sorted(_ICON_FILES))
def test_lucide_icon_assets_render(name: str, qapp: QApplication) -> None:
    asset_path = _ICON_ASSET_DIR / _ICON_FILES[name]
    assert asset_path.is_file()

    rendered = icon(name, "#718cff").pixmap(24, 24)
    assert not rendered.isNull()
    image = rendered.toImage()
    nontransparent_pixels = sum(
        image.pixelColor(x, y).alpha() > 0
        for y in range(image.height())
        for x in range(image.width())
    )
    assert nontransparent_pixels > 0


def test_icons_use_requested_color_and_cache_rendering(qapp: QApplication) -> None:
    violet = icon("lock", "#718cff")
    red = icon("lock", "#ff0000")

    assert violet is icon("lock", "#718cff")
    assert violet is not red
    expected_violet = QColor("#718cff")
    expected_red = QColor("#ff0000")
    violet_image = violet.pixmap(24, 24).toImage()
    red_image = red.pixmap(24, 24).toImage()
    assert any(
        (pixel := violet_image.pixelColor(x, y)).alpha() > 220
        and pixel == expected_violet
        for y in range(violet_image.height())
        for x in range(violet_image.width())
    )
    assert any(
        (pixel := red_image.pixelColor(x, y)).alpha() > 220
        and pixel == expected_red
        for y in range(red_image.height())
        for x in range(red_image.width())
    )


def test_arrow_assets_are_packaged_lucide_chevrons() -> None:
    down_path, up_path = arrow_asset_paths()

    assert Path(down_path).name == "select-chevron-down.svg"
    assert Path(up_path).name == "select-chevron-up.svg"
    assert Path(down_path).is_file()
    assert Path(up_path).is_file()


def test_unknown_icon_name_returns_empty_icon() -> None:
    assert icon("not-an-icon").isNull()
