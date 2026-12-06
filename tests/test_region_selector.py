from __future__ import annotations

import os

from PySide6.QtWidgets import QApplication

from capture.region_selector import RegionSelector


def test_window_close_emits_cancellation_once() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    selector = RegionSelector()
    cancelled: list[bool] = []
    selector.cancelled.connect(lambda: cancelled.append(True))

    selector.close()
    app.processEvents()

    assert cancelled == [True]
