from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


def set_window_capture_excluded(hwnd: int, excluded: bool) -> bool:
    """Set this window's Windows display affinity for external screen capture."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        set_affinity = user32.SetWindowDisplayAffinity
        set_affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
        set_affinity.restype = wintypes.BOOL
        # Windows 10 version 2004 added WDA_EXCLUDEFROMCAPTURE; zero restores WDA_NONE.
        affinity = 0x00000011 if excluded else 0x00000000
        return bool(set_affinity(hwnd, affinity))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def exclude_window_from_capture(hwnd: int) -> bool:
    """Ask Windows to omit this window from screen captures when supported."""
    return set_window_capture_excluded(hwnd, True)
