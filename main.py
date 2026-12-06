"""Entry point for Yomirai (Windows-first MVP)."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow


def enable_windows_dpi_awareness() -> None:
    """Ask Windows for per-monitor DPI-aware coordinates before Qt starts."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        # PROCESS_PER_MONITOR_DPI_AWARE = 2. This keeps Qt screen coordinates
        # aligned with MSS pixel coordinates on most Windows multi-DPI setups.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        # Older Windows versions may not expose shcore; Qt still starts normally.
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> int:
    enable_windows_dpi_awareness()
    app = QApplication(sys.argv)
    app.setApplicationName("Yomirai")
    app.setOrganizationName("Yomirai")

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
