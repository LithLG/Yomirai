from __future__ import annotations

import ctypes
from ctypes import wintypes

from capture.global_hotkey import GlobalHotkeyRegistry, windows_hotkey


class FakeApp:
    def __init__(self) -> None:
        self.filters = []

    def installNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.filters.append(event_filter)

    def removeNativeEventFilter(self, event_filter) -> None:  # noqa: N802
        self.filters.remove(event_filter)


class FakeUser32:
    def __init__(self, fail_id: int | None = None) -> None:
        self.fail_id = fail_id
        self.register_calls = []
        self.unregister_calls = []

    def RegisterHotKey(self, hwnd, hotkey_id, modifiers, virtual_key) -> int:  # noqa: N802
        self.register_calls.append((hwnd, hotkey_id, modifiers, virtual_key))
        return int(hotkey_id != self.fail_id)

    def UnregisterHotKey(self, hwnd, hotkey_id) -> int:  # noqa: N802
        self.unregister_calls.append((hwnd, hotkey_id))
        return 1


def test_windows_hotkey_parser_accepts_supported_combinations() -> None:
    assert windows_hotkey("Ctrl+Shift+R") == (0x4000 | 0x0002 | 0x0004, 0x52)
    assert windows_hotkey("Ctrl+F1") == (0x4000 | 0x0002, 0x70)
    assert windows_hotkey("Ctrl+Shift+7") == (0x4000 | 0x0002 | 0x0004, 0x37)
    assert windows_hotkey("Shift+R") is None
    assert windows_hotkey("Ctrl+K, Ctrl+C") is None
    assert windows_hotkey("Ctrl+Alt+Delete") is None


def test_global_hotkey_registry_dispatches_actions_and_unregisters() -> None:
    app = FakeApp()
    user32 = FakeUser32()
    triggered: list[str] = []
    registry = GlobalHotkeyRegistry(
        app,
        {
            "select_region": ("Ctrl+Shift+R", lambda: triggered.append("region")),
            "toggle_capture": ("Ctrl+Shift+C", lambda: triggered.append("capture")),
        },
        user32=user32,
    )
    message = wintypes.MSG()
    message.message = registry.WM_HOTKEY
    message.wParam = registry.HOTKEY_BASE_ID + 1

    handled, result = registry.nativeEventFilter(
        b"windows_generic_MSG", ctypes.addressof(message)
    )

    assert registry.available
    assert registry.all_registered
    assert registry.registered_actions == {"select_region", "toggle_capture"}
    assert [call[1] for call in user32.register_calls] == [
        registry.HOTKEY_BASE_ID,
        registry.HOTKEY_BASE_ID + 1,
    ]
    assert triggered == ["capture"]
    assert (handled, result) == (True, 0)
    assert app.filters == [registry]

    registry.close()

    assert app.filters == []
    assert user32.unregister_calls == [
        (None, registry.HOTKEY_BASE_ID),
        (None, registry.HOTKEY_BASE_ID + 1),
    ]
    assert not registry.registered_actions


def test_global_hotkey_registry_records_conflicts_without_losing_other_actions() -> None:
    app = FakeApp()
    user32 = FakeUser32(fail_id=GlobalHotkeyRegistry.HOTKEY_BASE_ID + 1)
    registry = GlobalHotkeyRegistry(
        app,
        {
            "select_region": ("Ctrl+Shift+R", lambda: None),
            "toggle_capture": ("Ctrl+Shift+C", lambda: None),
        },
        user32=user32,
    )

    assert registry.available
    assert not registry.all_registered
    assert registry.registered_actions == {"select_region"}
    assert registry.errors == {"toggle_capture": "combinação em uso ou indisponível"}
    assert app.filters == [registry]

    registry.close()

    assert app.filters == []
    assert user32.unregister_calls == [(None, GlobalHotkeyRegistry.HOTKEY_BASE_ID)]
