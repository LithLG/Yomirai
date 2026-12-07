from __future__ import annotations

import ctypes

from capture import window_z_order


class FakeWindow:
    def winId(self) -> int:  # noqa: N802
        return 123


class FakeUser32:
    def __init__(self) -> None:
        self.calls = []

    def SetWindowPos(self, *args) -> int:  # noqa: N802
        self.calls.append(args)
        return 1


def test_ensure_native_topmost_uses_no_activate_and_preserves_geometry(monkeypatch) -> None:
    user32 = FakeUser32()
    monkeypatch.setattr(window_z_order.sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: user32, raising=False)

    assert window_z_order.ensure_native_topmost(FakeWindow())

    hwnd, topmost, x, y, width, height, flags = user32.calls[0]
    assert hwnd.value == 123
    assert topmost.value == ctypes.c_void_p(-1).value
    assert (x, y, width, height) == (0, 0, 0, 0)
    assert flags & 0x0001
    assert flags & 0x0002
    assert flags & 0x0010
