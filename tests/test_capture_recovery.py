from types import SimpleNamespace

from app.main_window import MainWindow


class FakeTimer:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:  # noqa: N802
        self.text = text


class FakeOverlay:
    def __init__(self) -> None:
        self.text: tuple[str, str] | None = None
        self.hidden = False

    def set_text(self, original: str, translated: str) -> None:
        self.text = (original, translated)

    def hide(self) -> None:
        self.hidden = True


def test_capture_error_stops_polling_and_hides_overlay() -> None:
    timer = FakeTimer()
    button = FakeLabel()
    status = FakeLabel()
    overlay = FakeOverlay()

    def hide_caption_overlays(*, clear_text: bool) -> None:
        if clear_text:
            overlay.set_text("", "")
        overlay.hide()

    window = SimpleNamespace(
        _timer=timer,
        _capture_generation=0,
        _pending_translations={},
        _sync_capture_control=lambda: button.setText("Iniciar captura"),
        _refresh_game_profile_combo=lambda: None,
        _hide_caption_overlays=hide_caption_overlays,
        start_button=button,
        status_label=status,
        side_status_title=FakeLabel(),
        side_status_copy=FakeLabel(),
        overlay=overlay,
    )

    MainWindow._pause_after_capture_error(window, RuntimeError("access denied"))

    assert timer.stopped
    assert button.text == "Iniciar captura"
    assert window.side_status_title.text == "CAPTURA PAUSADA"
    assert overlay.text == ("", "")
    assert overlay.hidden
    assert "access denied" in status.text
    assert "Tente iniciar novamente" in status.text
