from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, Qt
from PySide6.QtGui import QKeySequence


def windows_hotkey(shortcut: str) -> tuple[int, int] | None:
    """Convert one supported Ctrl-based Qt shortcut to Win32 modifier/key codes."""
    sequence = QKeySequence(shortcut, QKeySequence.SequenceFormat.PortableText)
    if sequence.count() != 1:
        return None

    combination = sequence[0]
    key = int(combination.key())
    modifiers = combination.keyboardModifiers()
    if not modifiers & Qt.KeyboardModifier.ControlModifier:
        return None

    native_modifiers = 0x0002
    if modifiers & Qt.KeyboardModifier.AltModifier:
        native_modifiers |= 0x0001
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        native_modifiers |= 0x0004
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        native_modifiers |= 0x0008

    if 0x41 <= key <= 0x5A or 0x30 <= key <= 0x39:
        virtual_key = key
    elif int(Qt.Key.Key_F1) <= key <= int(Qt.Key.Key_F24):
        virtual_key = 0x70 + key - int(Qt.Key.Key_F1)
    else:
        virtual_key = {
            int(Qt.Key.Key_Backspace): 0x08,
            int(Qt.Key.Key_Tab): 0x09,
            int(Qt.Key.Key_Return): 0x0D,
            int(Qt.Key.Key_Enter): 0x0D,
            int(Qt.Key.Key_Escape): 0x1B,
            int(Qt.Key.Key_Space): 0x20,
            int(Qt.Key.Key_PageUp): 0x21,
            int(Qt.Key.Key_PageDown): 0x22,
            int(Qt.Key.Key_End): 0x23,
            int(Qt.Key.Key_Home): 0x24,
            int(Qt.Key.Key_Left): 0x25,
            int(Qt.Key.Key_Up): 0x26,
            int(Qt.Key.Key_Right): 0x27,
            int(Qt.Key.Key_Down): 0x28,
            int(Qt.Key.Key_Insert): 0x2D,
            int(Qt.Key.Key_Delete): 0x2E,
        }.get(key)
        if virtual_key is None:
            return None

    if (
        virtual_key == 0x2E
        and native_modifiers & 0x0001
    ):
        return None
    return native_modifiers | 0x4000, virtual_key


class GlobalHotkeyRegistry(QAbstractNativeEventFilter):
    """Register several Ctrl-based shortcuts and dispatch their Windows messages."""

    HOTKEY_BASE_ID = 0x5940
    WM_HOTKEY = 0x0312

    def __init__(
        self,
        app,
        bindings: dict[str, tuple[str, Callable[[], None]]],
        *,
        enabled: bool = True,
        user32=None,
    ) -> None:
        super().__init__()
        self._app = app
        self._user32 = user32
        self.available = False
        self.errors: dict[str, str] = {}
        self.registered_actions: set[str] = set()
        self._callbacks_by_id: dict[int, Callable[[], None]] = {}
        self._registered_ids: list[int] = []
        if not enabled:
            return
        try:
            if self._user32 is None:
                if sys.platform != "win32":
                    return
                self._user32 = ctypes.WinDLL("user32", use_last_error=True)
            self.available = True
        except (AttributeError, OSError):
            self._user32 = None
            return

        for index, (action, (shortcut, callback)) in enumerate(bindings.items()):
            native = windows_hotkey(shortcut)
            if native is None:
                self.errors[action] = "combinação não suportada"
                continue
            modifiers, virtual_key = native
            hotkey_id = self.HOTKEY_BASE_ID + index
            try:
                registered = bool(
                    self._user32.RegisterHotKey(
                        None, hotkey_id, modifiers, virtual_key
                    )
                )
            except (AttributeError, OSError):
                registered = False
            if not registered:
                self.errors[action] = "combinação em uso ou indisponível"
                continue
            self._registered_ids.append(hotkey_id)
            self._callbacks_by_id[hotkey_id] = callback
            self.registered_actions.add(action)

        if self._registered_ids:
            self._app.installNativeEventFilter(self)

    @property
    def all_registered(self) -> bool:
        return self.available and not self.errors

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if not self._registered_ids or bytes(event_type) not in (
            b"windows_generic_MSG",
            b"windows_dispatcher_MSG",
        ):
            return False, 0
        try:
            native_message = ctypes.cast(
                int(message), ctypes.POINTER(wintypes.MSG)
            ).contents
        except (TypeError, ValueError, ctypes.ArgumentError):
            return False, 0
        if native_message.message == self.WM_HOTKEY:
            callback = self._callbacks_by_id.get(native_message.wParam)
            if callback is not None:
                callback()
                return True, 0
        return False, 0

    def close(self) -> None:
        if self._registered_ids:
            self._app.removeNativeEventFilter(self)
        for hotkey_id in self._registered_ids:
            try:
                self._user32.UnregisterHotKey(None, hotkey_id)
            except (AttributeError, OSError):
                pass
        self._registered_ids.clear()
        self._callbacks_by_id.clear()
        self.registered_actions.clear()
