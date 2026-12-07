from __future__ import annotations

from types import SimpleNamespace

from capture import window_exclusion


class FakeWin32Function:
    def __init__(self, result: bool = True) -> None:
        self.calls: list[tuple[object, object]] = []
        self.result = result
        self.argtypes = None
        self.restype = None

    def __call__(self, hwnd: object, affinity: object) -> bool:
        self.calls.append((hwnd, affinity))
        return self.result


def test_window_capture_affinity_can_be_enabled_and_cleared(monkeypatch) -> None:
    function = FakeWin32Function()
    fake_user32 = SimpleNamespace(SetWindowDisplayAffinity=function)
    monkeypatch.setattr(window_exclusion.os, "name", "nt")
    monkeypatch.setattr(
        window_exclusion.ctypes,
        "WinDLL",
        lambda *_args, **_kwargs: fake_user32,
        raising=False,
    )

    assert window_exclusion.set_window_capture_excluded(123, True)
    assert window_exclusion.set_window_capture_excluded(123, False)
    assert function.calls == [(123, 0x11), (123, 0)]


def test_window_capture_affinity_returns_false_for_missing_window(monkeypatch) -> None:
    monkeypatch.setattr(window_exclusion.os, "name", "nt")
    assert not window_exclusion.set_window_capture_excluded(0, False)
