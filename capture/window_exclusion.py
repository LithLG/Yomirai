from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


def exclude_window_from_capture(hwnd: int) -> bool:
    """Ask Windows to omit this window from screen captures when supported."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        set_affinity = user32.SetWindowDisplayAffinity
        set_affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
        set_affinity.restype = wintypes.BOOL
        # Windows 10 version 2004 added WDA_EXCLUDEFROMCAPTURE.
        return bool(set_affinity(hwnd, 0x00000011))
    except (AttributeError, OSError, TypeError, ValueError):
        return False
