from __future__ import annotations

import ctypes
import sys


def ensure_native_topmost(window) -> bool:
    """Ask Windows to keep a Qt tool window above normal windows without activation."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        return bool(
            user32.SetWindowPos(
                ctypes.c_void_p(int(window.winId())),
                ctypes.c_void_p(-1),
                0,
                0,
                0,
                0,
                0x0001 | 0x0002 | 0x0010 | 0x0200,
            )
        )
    except (AttributeError, OSError, TypeError, ValueError):
        return False
