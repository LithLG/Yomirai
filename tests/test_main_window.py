from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QThreadPool, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QWheelEvent
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from app import main_window as main_window_module
from core.config import AppConfig, CaptionBoxConfig, GameProfileConfig
from core.update_manager import UpdateCheckResult, UpdateInfo
from ui_icons import arrow_asset_paths


class FailingCapture:
    def grab(self, region: dict[str, int]) -> None:
        raise OSError("captura indisponível")

    def close(self) -> None:
        pass


class FakeTranslator:
    def __init__(self) -> None:
        self.api_key = ""
        self.resource_region = ""

    def set_api_key(self, api_key: str) -> None:
        self.api_key = api_key

    def set_resource_region(self, region: str) -> None:
        self.resource_region = region


class FakePipeline:
    def __init__(
        self,
        source_language: str = "JA",
        translation_provider: str = "argos",
        azure_translator_region: str = "",
    ) -> None:
        self.deepl_translator = FakeTranslator()
        self.argos_translator = FakeTranslator()
        self.azure_translator = FakeTranslator()
        self.azure_translator.set_resource_region(azure_translator_region)
        self.translation_provider = translation_provider
        self.translator = {
            "argos": self.argos_translator,
            "deepl": self.deepl_translator,
            "azure": self.azure_translator,
        }[translation_provider]
        self.source_language = source_language
        self.deepl_translator.source_language = source_language
        self.argos_translator.source_language = source_language
        self.azure_translator.source_language = source_language

    def set_source_language(self, source_language: str) -> None:
        self.source_language = source_language
        self.deepl_translator.source_language = source_language
        self.argos_translator.source_language = source_language
        self.azure_translator.source_language = source_language

    def set_translation_provider(self, provider: str) -> None:
        self.translation_provider = provider
        self.translator = {
            "argos": self.argos_translator,
            "deepl": self.deepl_translator,
            "azure": self.azure_translator,
        }[provider]

    def clear_context(self, _context_id: str | None = None) -> None:
        pass

    def set_glossary_entries(self, _entries) -> None:
        pass


@pytest.fixture(scope="session")
def qt_app() -> Iterator[QApplication]:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    yield app
    pool = QThreadPool.globalInstance()
    pool.clear()
    assert pool.waitForDone(5000), "Qt workers did not finish before test shutdown"


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch, qt_app: QApplication):
    config = AppConfig()
    saved_keys: dict[str, str] = {}
    monkeypatch.setattr(config, "save", lambda: None)
    monkeypatch.setattr(AppConfig, "load", classmethod(lambda cls: config))
    monkeypatch.setattr(main_window_module, "TranslationPipeline", FakePipeline)
    monkeypatch.setattr(main_window_module, "load_deepl_key", lambda: saved_keys.get("key"))
    monkeypatch.setattr(
        main_window_module, "load_azure_translator_key", lambda: saved_keys.get("azure_key")
    )
    monkeypatch.setattr(main_window_module, "save_deepl_key", lambda key: saved_keys.update(key=key))
    monkeypatch.setattr(
        main_window_module,
        "save_azure_translator_key",
        lambda key: saved_keys.update(azure_key=key),
    )
    monkeypatch.setattr(main_window_module, "clear_legacy_deepl_key", lambda: False)
    monkeypatch.setattr(main_window_module, "MSS", FailingCapture)
    instance = main_window_module.MainWindow()
    instance._test_saved_keys = saved_keys
    yield instance
    instance.close()


def test_window_and_overlay_use_yomirai_titles(window) -> None:
    assert window.windowTitle() == "Yomirai"
    assert window.overlay.windowTitle() == "Yomirai Overlay"


def test_update_button_is_adjacent_to_theme_control(window) -> None:
    topbar = window.theme_button.parentWidget().layout().itemAt(0).layout()
    topbar_widgets = [
        topbar.itemAt(index).widget()
        for index in range(topbar.count())
        if topbar.itemAt(index).widget() is not None
    ]

    assert window.update_button.text() == "Verificar atualização"
    assert window.update_button.accessibleName() == "Verificar atualizações do Yomirai"
    assert topbar_widgets.index(window.update_button) == topbar_widgets.index(window.theme_button) + 1


def test_game_profile_creation_button_is_named_clearly(window) -> None:
    assert window.profile_save_as_button.text() == "Criar perfil"
    assert window.profile_save_as_button.accessibleName() == "Criar perfil para outro jogo"


def test_update_check_dispatches_a_worker_without_blocking_the_window(window) -> None:
    dispatched = []
    window.thread_pool = SimpleNamespace(start=dispatched.append)

    window._check_for_updates()

    assert len(dispatched) == 1
    assert isinstance(dispatched[0], main_window_module.UpdateWorker)
    assert window._update_operation == "check"
    assert not window.update_button.isEnabled()
    assert window.update_button.text() == "Verificando…"

    window._reset_update_controls()


def test_update_check_explains_when_development_build_is_ahead(window, monkeypatch) -> None:
    messages = []
    monkeypatch.setattr(
        main_window_module.QMessageBox,
        "information",
        lambda *_args: messages.append(_args[-1]),
    )

    window._on_update_check_finished(
        UpdateCheckResult("0.3.0-beta", "0.2.2-beta", "https://github.com/LithLG/Yomirai/releases/tag/v0.2.2-beta", None)
    )

    assert len(messages) == 1
    assert "0.3.0-beta" in messages[0]
    assert "0.2.2-beta" in messages[0]
    assert "à frente" in messages[0]


def test_update_check_shows_versions_and_next_steps_before_download(window, monkeypatch) -> None:
    prompts = []
    monkeypatch.setattr(window, "_confirm_yes_no", lambda _title, text: prompts.append(text) or False)
    monkeypatch.setattr(main_window_module.sys, "frozen", True, raising=False)
    update = UpdateInfo(
        version="0.3.0-beta",
        tag="v0.3.0-beta",
        asset_url="https://github.com/LithLG/Yomirai/releases/download/v0.3.0-beta/Yomirai-Setup-windows-x64.exe",
        asset_size=2 * 1024 * 1024,
        sha256="a" * 64,
        release_url="https://github.com/LithLG/Yomirai/releases/tag/v0.3.0-beta",
    )

    window._on_update_check_finished(
        UpdateCheckResult("0.2.2-beta", "0.3.0-beta", update.release_url, update)
    )

    assert len(prompts) == 1
    assert "0.2.2-beta" in prompts[0]
    assert "0.3.0-beta" in prompts[0]
    assert "conferir o arquivo" in prompts[0]
    assert "instalador" in prompts[0]


def test_update_reports_verified_download_before_opening_installer(
    window, monkeypatch, tmp_path: Path
) -> None:
    installer = tmp_path / "Yomirai-Setup.exe"
    installer.write_bytes(b"verified")
    messages = []
    launched = []
    monkeypatch.setattr(
        main_window_module.QMessageBox,
        "information",
        lambda *_args: messages.append(_args[-1]),
    )
    monkeypatch.setattr(window, "_launch_update_installer", launched.append)

    window._confirm_verified_installer_and_launch(installer)

    assert len(messages) == 1
    assert "integridade passou" in messages[0]
    assert launched == [installer]


def test_switching_game_profiles_applies_and_persists_per_game_settings(window) -> None:
    original_profile = window.config.game_profiles[0]
    region = {"left": 20, "top": 30, "width": 500, "height": 100}
    profile = GameProfileConfig(
        name="Steins;Gate",
        source_language="EN",
        translation_provider="deepl",
        overlay_mode="replace",
        azure_translator_region="brazilsouth",
        overlays=[CaptionBoxConfig(capture_region=region, geometry={**region, "top": 150})],
    )
    window.config.game_profiles.append(profile)
    window._refresh_game_profile_combo()

    window.game_profile_combo.setCurrentIndex(1)

    assert window.config.active_game_profile_id == profile.profile_id
    assert window.config.source_language == "EN"
    assert window.pipeline.source_language == "EN"
    assert window.config.translation_provider == "deepl"
    assert window.config.overlay_mode == "replace"
    assert window.config.azure_translator_region == "brazilsouth"
    assert window.azure_region_edit.text() == "brazilsouth"
    assert window.box_configs[0].capture_region == region
    assert window.config.game_profiles[0].profile_id == original_profile.profile_id
    assert window.config.game_profiles[0].source_language == "JA"


def test_deleting_active_game_profile_loads_the_remaining_profile(window, monkeypatch) -> None:
    first = window.config.game_profiles[0]
    first.name = "Padrão"
    second = GameProfileConfig(name="Outro jogo", source_language="EN", translation_provider="deepl")
    window.config.game_profiles.append(second)
    window.config.active_game_profile_id = second.profile_id
    window._apply_profile_to_config(second)
    window._refresh_game_profile_combo()
    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args, **_kwargs: True)

    window._delete_active_profile()

    assert [profile.profile_id for profile in window.config.game_profiles] == [first.profile_id]
    assert window.config.active_game_profile_id == first.profile_id
    assert window.config.source_language == "JA"
    assert window.pipeline.source_language == "JA"
    assert window.config.translation_provider == "argos"


def test_saving_glossary_schedules_current_dialogue_for_a_new_read(window) -> None:
    window._legacy_state["last_text"] = "current dialogue"
    window._last_text = "current dialogue"
    revision = window._glossary_revision

    window._update_glossary([main_window_module.GlossaryEntry("Organization", "Order")])

    assert window._glossary_revision == revision + 1
    assert window._legacy_state["last_text"] == ""
    assert window._last_text == ""
    assert window.config.glossary_entries[0].preferred_text == "Order"


def test_old_translation_result_is_ignored_after_glossary_changes(window) -> None:
    state = window._legacy_state
    state["last_text"] = "current dialogue"
    state["glossary_revision"] = 0
    window._glossary_revision = 1
    window._translation_running = True

    window._on_automatic_translation_finished(
        None, "current dialogue", "digest", "current dialogue", "Old wording", ""
    )

    assert state["last_text"] == ""
    assert window.translation_label.text() != "Old wording"


def test_update_installer_receives_a_valid_quoted_directory_argument(
    window, monkeypatch, tmp_path: Path
) -> None:
    installer_dir = tmp_path / "updates with spaces"
    install_dir = tmp_path / "Program Files" / "Yomirai"
    installer_dir.mkdir()
    install_dir.mkdir(parents=True)
    installer = installer_dir / "Yomirai Setup.exe"
    executable = install_dir / "Yomirai.exe"
    installer.touch()
    executable.touch()
    received = {}

    def fake_popen(command_line, **kwargs):
        received.update(command_line=command_line, **kwargs)

    monkeypatch.setattr(main_window_module.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(main_window_module.sys, "platform", "win32")
    monkeypatch.setattr(main_window_module.sys, "executable", str(executable))
    monkeypatch.setattr(window, "close", lambda: None)

    window._launch_update_installer(installer)

    assert received["command_line"] == (
        f'{main_window_module.subprocess.list2cmdline([str(installer)])} '
        f'/DIR="{install_dir.resolve()}"'
    )
    assert ' /DIR="' in received["command_line"]
    assert received["executable"] == str(installer)
    assert received["cwd"] == str(install_dir.resolve())
    assert received["close_fds"] is True


def test_automatic_capture_failure_pauses_and_clears_overlay(window) -> None:
    window.region = {"left": 0, "top": 0, "width": 100, "height": 50}
    window.overlay.set_text("こんにちは", "Olá")
    window.overlay.show()
    window._timer.start()

    window._capture_tick()

    assert not window._timer.isActive()
    assert window.start_button.text() == "Iniciar captura"
    assert (window.overlay.original_text, window.overlay.translated_text) == ("", "")
    assert not window.overlay.isVisible()
    assert "captura indisponível" in window.status_label.text()


def test_manual_translation_actions_are_removed(window) -> None:
    from PySide6.QtCore import QRect

    assert not hasattr(window, "translate_button")
    assert not hasattr(window, "translate_now")
    shortcuts = [shortcut.key().toString() for shortcut in window.findChildren(QShortcut)]
    assert "Ctrl+Shift+T" not in shortcuts

    window._on_region_selected(QRect(10, 20, 300, 120))
    button_texts = [button.text() for button in window.findChildren(QPushButton)]
    assert "Traduzir agora" not in button_texts
    assert "Traduzir" not in button_texts


def test_capture_temporarily_hides_overlay_when_windows_exclusion_is_unavailable(window) -> None:
    window.region = {"left": 1, "top": 2, "width": 2, "height": 1}
    window.overlay.capture_excluded = False
    window.overlay.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(window.overlay.isVisible())
            return SimpleNamespace(size=(2, 1), rgb=bytes([1, 2, 3, 4, 5, 6]))

    window.capture = Capture()

    image = window._grab_region()

    assert observed_visibility == [False]
    assert window.overlay.isVisible()
    assert image.size == (2, 1)


def test_capture_exclusion_keeps_overlay_visible_during_grab(window) -> None:
    window.region = {"left": 1, "top": 2, "width": 1, "height": 1}
    window.overlay.capture_excluded = True
    window.overlay.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(window.overlay.isVisible())
            return SimpleNamespace(size=(1, 1), rgb=bytes([1, 2, 3]))

    window.capture = Capture()

    window._grab_region()

    assert observed_visibility == [True]


def test_external_recording_option_keeps_caption_visible_and_excludes_it_from_ocr(
    window, monkeypatch
) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 200, 80))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]
    exclusion_calls = []

    def fake_set_capture_excluded(excluded: bool) -> bool:
        exclusion_calls.append(excluded)
        overlay.capture_excluded = excluded
        return True

    monkeypatch.setattr(
        overlay,
        "set_capture_excluded",
        fake_set_capture_excluded,
    )

    window.external_capture_checkbox.setChecked(True)

    assert window.config.include_captions_in_external_capture is True
    assert overlay.capture_excluded is False
    assert window.external_capture_checkbox.text() == (
        "Incluir legendas do Yomirai em capturas de tela"
    )
    assert window.external_capture_help.text() == (
        "Com a opção ativa, cliques ao mover ou ajustar as legendas podem chegar ao jogo e avançar diálogos."
    )
    assert "OBS e NVIDIA" in window.external_capture_checkbox.toolTip()

    overlay.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(overlay.isVisible())
            assert overlay.capture_excluded is True
            return SimpleNamespace(size=(1, 1), rgb=bytes([1, 2, 3]))

    window.capture = Capture()
    window._grab_region(box.capture_region, box.box_id)

    assert observed_visibility == [True]
    assert overlay.isVisible()
    assert overlay.capture_excluded is False
    assert exclusion_calls == [False, True, False]


def test_external_capture_falls_back_to_temporary_hide_if_affinity_fails(
    window, monkeypatch
) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 200, 80))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    affinity_calls = []

    def fail_capture_affinity(excluded: bool) -> bool:
        affinity_calls.append(excluded)
        return False

    monkeypatch.setattr(overlay, "set_capture_excluded", fail_capture_affinity)
    overlay.capture_excluded = False

    window.external_capture_checkbox.setChecked(True)
    overlay.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(overlay.isVisible())
            return SimpleNamespace(size=(1, 1), rgb=bytes([1, 2, 3]))

    window.capture = Capture()
    window._grab_region(window.box_configs[0].capture_region)

    assert observed_visibility == [False]
    assert overlay.isVisible()
    assert affinity_calls == [False, True, False]


def test_external_recording_mode_clears_affinity_on_caption_and_lock_handle(
    window, monkeypatch
) -> None:
    from overlay import translation_overlay as overlay_module

    calls = []
    monkeypatch.setattr(
        overlay_module,
        "set_window_capture_excluded",
        lambda hwnd, excluded: calls.append((hwnd, excluded)) or True,
    )

    assert window.overlay.set_capture_excluded(False)

    assert calls == [
        (int(window.overlay.winId()), False),
        (int(window.overlay.lock_handle.winId()), False),
    ]
    assert window.overlay.capture_excluded is False
    assert window.overlay.lock_handle.capture_excluded is False


def test_external_recording_setting_also_updates_open_popup(window, monkeypatch) -> None:
    window._open_popup()
    popup = window._popup
    assert popup is not None
    monkeypatch.setattr(
        popup,
        "set_capture_excluded",
        lambda excluded: setattr(popup, "capture_excluded", excluded) is None,
    )

    window.external_capture_checkbox.setChecked(True)

    assert popup.capture_excluded is False
    assert window.config.include_captions_in_external_capture is True


def test_external_recording_mode_can_clear_popup_capture_affinity(monkeypatch, qt_app) -> None:
    from overlay import floating_popup as popup_module

    popup = popup_module.FloatingPopup()
    calls = []
    monkeypatch.setattr(
        popup_module,
        "set_window_capture_excluded",
        lambda hwnd, excluded: calls.append((hwnd, excluded)) or True,
    )
    try:
        assert popup.set_capture_excluded(False)
        assert calls == [(int(popup.winId()), False)]
        assert popup.capture_excluded is False
    finally:
        popup.close()


def test_capture_hides_popup_if_windows_capture_exclusion_is_unavailable(window) -> None:
    from overlay.floating_popup import FloatingPopup

    window.region = {"left": 1, "top": 2, "width": 1, "height": 1}
    window._popup = FloatingPopup()
    window._popup.capture_excluded = False
    window._popup.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(window._popup.isVisible())
            return SimpleNamespace(size=(1, 1), rgb=bytes([1, 2, 3]))

    window.capture = Capture()

    window._grab_region()

    assert observed_visibility == [False]
    assert window._popup.isVisible()


def test_capture_keeps_popup_visible_when_windows_capture_exclusion_succeeds(window) -> None:
    from overlay.floating_popup import FloatingPopup

    window.region = {"left": 1, "top": 2, "width": 1, "height": 1}
    window._popup = FloatingPopup()
    window._popup.capture_excluded = True
    window._popup.show()
    observed_visibility = []

    class Capture:
        def grab(self, _region):
            observed_visibility.append(window._popup.isVisible())
            return SimpleNamespace(size=(1, 1), rgb=bytes([1, 2, 3]))

    window.capture = Capture()

    window._grab_region()

    assert observed_visibility == [True]


def test_pausing_capture_hides_and_clears_all_caption_boxes(window, qt_app) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    window._on_region_selected(QRect(310, 220, 240, 80))
    for index, overlay in enumerate(window.box_overlays.values()):
        overlay.set_text(f"texto {index}", f"tradução {index}")
        overlay.show()
    window._timer.start()

    window._toggle_capture()
    qt_app.processEvents()

    assert not window._timer.isActive()
    assert all(not overlay.isVisible() for overlay in window.box_overlays.values())
    assert all((overlay.original_text, overlay.translated_text) == ("", "") for overlay in window.box_overlays.values())

    window._toggle_capture()
    qt_app.processEvents()

    assert window._timer.isActive()
    assert all(overlay.isVisible() for overlay in window.box_overlays.values())
    assert all((overlay.original_text, overlay.translated_text) == ("", "") for overlay in window.box_overlays.values())


def test_deepl_key_is_masked_by_default_and_can_be_shown(window) -> None:
    assert window.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    assert window.api_key_toggle_button.text() == "Mostrar"

    window._toggle_api_key_visibility()

    assert window.api_key_edit.echoMode() == QLineEdit.EchoMode.Normal
    assert window.api_key_toggle_button.text() == "Ocultar"


def test_argos_is_the_default_provider_and_deepl_controls_are_optional(window) -> None:
    assert window.translation_provider_combo.currentData() == "argos"
    assert window.config.translation_provider == "argos"
    assert window.pipeline.translation_provider == "argos"
    assert not window.argos_panel.isHidden()
    assert window.deepl_panel.isHidden()


def test_translation_history_clear_requires_confirmation_and_clears_cache(
    window, monkeypatch
) -> None:
    class FakeCache:
        cleared = False

        def clear(self) -> None:
            self.cleared = True

    window.pipeline.cache = FakeCache()
    answers = iter((False, True))
    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args: next(answers))
    window._clear_translation_history()
    assert not window.pipeline.cache.cleared

    window._clear_translation_history()

    assert window.pipeline.cache.cleared
    assert "removido" in window.status_label.text()
    assert window.azure_panel.isHidden()


def test_provider_can_be_switched_to_deepl_and_is_persisted(window) -> None:
    window.translation_provider_combo.setCurrentIndex(
        window.translation_provider_combo.findData("deepl")
    )

    assert window.config.translation_provider == "deepl"
    assert window.pipeline.translation_provider == "deepl"
    assert window.pipeline.translator is window.pipeline.deepl_translator
    assert not window.deepl_panel.isHidden()
    assert window.argos_panel.isHidden()
    assert window.azure_panel.isHidden()


def test_provider_can_be_switched_to_azure_and_is_persisted(window) -> None:
    window.translation_provider_combo.setCurrentIndex(
        window.translation_provider_combo.findData("azure")
    )

    assert window.config.translation_provider == "azure"
    assert window.pipeline.translation_provider == "azure"
    assert window.pipeline.translator is window.pipeline.azure_translator
    assert not window.azure_panel.isHidden()
    assert window.deepl_panel.isHidden()
    assert window.argos_panel.isHidden()


def test_azure_key_is_masked_by_default_can_be_shown_and_saved(window) -> None:
    assert window.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    window._toggle_azure_api_key_visibility()
    assert window.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Normal
    window.azure_api_key_edit.setText("  test-azure-key  ")

    window._save_azure_translator_key()

    assert window._test_saved_keys["azure_key"] == "test-azure-key"
    assert window.pipeline.azure_translator.api_key == "test-azure-key"
    assert window.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    assert "protegida" in window.azure_api_key_status.text()


def test_saved_azure_key_loads_masked(window, monkeypatch) -> None:
    saved = FakePipeline()
    monkeypatch.setattr(
        main_window_module,
        "load_azure_translator_key",
        lambda: "stored-azure-secret",
    )
    monkeypatch.setattr(
        main_window_module,
        "TranslationPipeline",
        lambda source_language="JA", translation_provider="argos", azure_translator_region="": saved,
    )

    window.close()
    loaded_window = main_window_module.MainWindow()
    try:
        assert loaded_window.azure_api_key_edit.text() == "stored-azure-secret"
        assert loaded_window.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Password
        assert saved.azure_translator.api_key == "stored-azure-secret"
    finally:
        loaded_window.close()


def test_azure_region_is_saved_and_applied_to_the_translator(window) -> None:
    window.azure_region_edit.setText(" eastus ")

    window._save_azure_translator_region()

    assert window.config.azure_translator_region == "eastus"
    assert window.pipeline.azure_translator.resource_region == "eastus"


def test_failed_azure_key_save_does_not_echo_secret(window, monkeypatch) -> None:
    monkeypatch.setattr(
        main_window_module,
        "save_azure_translator_key",
        lambda _key: (_ for _ in ()).throw(OSError("credential store unavailable")),
    )
    window.azure_api_key_edit.setText("must-not-appear-in-error")
    window._toggle_azure_api_key_visibility()

    window._save_azure_translator_key()

    assert window.azure_api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    assert "must-not-appear-in-error" not in window.azure_api_key_status.text()


def test_argos_setup_completion_updates_status_and_restores_capture(window) -> None:
    window._resume_capture_after_argos_setup = True
    window._argos_setup_source_language = "JA"

    window._on_argos_setup_finished(True, "Os modelos Argos já estão instalados.")

    assert window.argos_status_label.text() == "Os modelos Argos já estão instalados."
    assert window.key_security_badge.text() == "MODELOS PRONTOS"
    assert window._timer.isActive()
    assert window.argos_setup_button.isEnabled()


def test_argos_ready_status_uses_plain_language_without_package_codes(window) -> None:
    window._argos_ready_languages.add("EN")
    window.source_language_combo.setCurrentIndex(
        window.source_language_combo.findData("EN")
    )

    assert window.argos_status_label.text() == "Os modelos Argos já estão instalados."


def test_argos_model_setup_runs_as_background_task_and_pauses_capture(window, monkeypatch) -> None:
    class FakeSignal:
        def connect(self, callback) -> None:
            self.callback = callback

    class FakeSetupTask:
        def __init__(self, source_language: str) -> None:
            self.source_language = source_language
            self.signals = SimpleNamespace(progress=FakeSignal(), finished=FakeSignal())

    started = []
    monkeypatch.setattr(main_window_module, "ArgosModelSetupTask", FakeSetupTask)
    window.thread_pool = SimpleNamespace(start=lambda task: started.append(task))
    window._timer.start()

    window._prepare_argos_models()

    assert len(started) == 1
    assert started[0].source_language == "JA"
    assert not window._timer.isActive()
    assert not window.argos_setup_button.isEnabled()
    assert not window.translation_provider_combo.isEnabled()
    assert not window.source_language_combo.isEnabled()

    window._on_argos_setup_finished(False, "Argos indisponível")

    assert window._timer.isActive()
    assert window.argos_setup_button.isEnabled()


def test_saving_deepl_key_persists_and_updates_translator(window) -> None:
    window.api_key_edit.setText("  test-deepl-key  ")

    window._save_api_key()

    assert window._test_saved_keys["key"] == "test-deepl-key"
    assert window.pipeline.deepl_translator.api_key == "test-deepl-key"
    assert window.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    assert "protegida" in window.api_key_status.text()


def test_saving_deepl_key_migrates_legacy_env_value(window, monkeypatch) -> None:
    migrated = []
    monkeypatch.setattr(
        main_window_module,
        "clear_legacy_deepl_key",
        lambda: migrated.append(True) or True,
    )
    window.api_key_edit.setText("test-deepl-key")

    window._save_api_key()

    assert migrated == [True]
    assert "cópia antiga em .env foi removida" in window.api_key_status.text()


def test_saved_deepl_key_loads_masked(window, monkeypatch) -> None:
    saved = FakePipeline()
    monkeypatch.setattr(main_window_module, "load_deepl_key", lambda: "stored-secret")
    monkeypatch.setattr(
        main_window_module,
        "TranslationPipeline",
        lambda source_language="JA", translation_provider="argos", azure_translator_region="": saved,
    )

    window.close()
    loaded_window = main_window_module.MainWindow()
    try:
        assert loaded_window.api_key_edit.text() == "stored-secret"
        assert loaded_window.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
        assert saved.deepl_translator.api_key == "stored-secret"
    finally:
        loaded_window.close()


def test_failed_save_hides_key_and_does_not_echo_it(window, monkeypatch) -> None:
    monkeypatch.setattr(
        main_window_module,
        "save_deepl_key",
        lambda _key: (_ for _ in ()).throw(OSError("acesso negado")),
    )
    window.api_key_edit.setText("must-not-appear-in-error")
    window._toggle_api_key_visibility()

    window._save_api_key()

    assert window.api_key_edit.echoMode() == QLineEdit.EchoMode.Password
    assert "must-not-appear-in-error" not in window.api_key_status.text()


def test_source_language_can_be_changed_to_english(window) -> None:
    window.source_language_combo.setCurrentIndex(
        window.source_language_combo.findData("EN")
    )

    assert window.config.source_language == "EN"
    assert window.pipeline.source_language == "EN"
    assert window.pipeline.translator.source_language == "EN"
    assert window.japanese_translation_note.isHidden()


def test_japanese_translation_recommendation_is_explicit_and_language_specific(window) -> None:
    assert not window.japanese_translation_note.isHidden()
    assert "tradução costuma funcionar melhor com DeepL ou Azure" in window.japanese_translation_note.text()

    window.source_language_combo.setCurrentIndex(window.source_language_combo.findData("EN"))
    assert window.japanese_translation_note.isHidden()

    window.source_language_combo.setCurrentIndex(window.source_language_combo.findData("JA"))
    assert not window.japanese_translation_note.isHidden()


def test_popup_language_selector_syncs_with_main_window(window) -> None:
    window._open_popup()
    popup = window._popup
    assert popup is not None
    assert not hasattr(popup, "translate_button")
    assert popup.source_language_combo.currentData() == "JA"

    popup.source_language_combo.setCurrentIndex(popup.source_language_combo.findData("EN"))

    assert window.source_language_combo.currentData() == "EN"
    assert window.pipeline.source_language == "EN"
    assert window.config.source_language == "EN"

    window.source_language_combo.setCurrentIndex(window.source_language_combo.findData("JA"))
    assert popup.source_language_combo.currentData() == "JA"


def test_replace_mode_is_named_translation_in_the_interface(window) -> None:
    index = window.mode_combo.findData("replace")

    assert window.mode_combo.itemText(index) == "Tradução"


def test_stable_interval_controls_fixed_ocr_polling_even_when_frames_animate(window, monkeypatch) -> None:
    window.region = {"left": 0, "top": 0, "width": 64, "height": 32}
    window._timer.start()
    window.config.stable_time_ms = 1000
    window._next_candidate_due = 10.0

    class Capture:
        frame_index = 0

        def grab(self, _region):
            self.frame_index += 1
            level = (255, 0, 128)[(self.frame_index - 1) % 3]
            frame = Image.new("RGB", (64, 32), (level, level, level))
            return SimpleNamespace(size=frame.size, rgb=frame.tobytes())

    submitted = []
    window.capture = Capture()
    window._start_candidate_recognition = lambda image, digest: submitted.append(digest)
    timestamps = iter((10.0, 10.5, 11.01))
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: next(timestamps))

    window._capture_tick()
    window._capture_tick()
    assert len(submitted) == 1
    window._capture_tick()

    assert len(submitted) == 2
    assert submitted[0] != submitted[1]


def test_automatic_capture_translates_each_new_text_without_second_confirmation(window, monkeypatch) -> None:
    window._active_task_kind = "recognize"
    window._active_candidate_digest = "frame-with-spinner-a"
    window._current_frame_digest = "frame-with-spinner-b"
    window.config.stable_time_ms = 1000
    translations = []
    monkeypatch.setattr(
        window,
        "_start_confirmed_translation",
        lambda text, digest, box_id=None: translations.append((text, digest, box_id)),
    )
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 20.0)

    window._on_processing_finished("The phone is", "", "")

    assert translations == [("The phone is", "frame-with-spinner-a", None)]
    assert window._candidate_confirmations == 0


def test_read_interval_is_not_exposed_and_deepl_guide_starts_open_without_key(window) -> None:
    assert not hasattr(window, "stable_time_spin")
    assert window.deepl_guide_toggle.isChecked()
    assert not window.deepl_guide_panel.isHidden()

    window.deepl_guide_toggle.click()

    assert window.deepl_guide_panel.isHidden()


def test_scrollable_areas_use_the_selected_theme_background(window) -> None:
    assert "QWidget#mainPage,QWidget#boxListWidget" in window.styleSheet()
    assert "QScrollArea#mainScroll,QScrollArea#boxScroll { background:#141a22;" in window.styleSheet()
    assert "QScrollBar:vertical { background:#10161f; width:13px;" in window.styleSheet()
    assert "min-height:44px" in window.styleSheet()
    assert "QScrollBar::handle:vertical:hover { background:#91a6ff;" in window.styleSheet()
    arrow_down, arrow_up = arrow_asset_paths()
    assert Path(arrow_down).is_file()
    assert Path(arrow_up).is_file()
    assert f'QComboBox::down-arrow {{ image:url("{arrow_down}");' in window.styleSheet()
    assert f'QSpinBox::up-arrow {{ image:url("{arrow_up}");' in window.styleSheet()

    window.apply_theme("light", persist=False)

    assert "QScrollArea#mainScroll,QScrollArea#boxScroll { background:#f3f5f7;" in window.styleSheet()
    assert "QScrollBar:vertical { background:#e8edf5; width:13px;" in window.styleSheet()
    assert "QScrollBar::handle:vertical:hover { background:#3859ca;" in window.styleSheet()


def test_wheel_scrolls_main_page_over_controls_without_changing_combo_selection(window, qt_app) -> None:
    window.resize(1200, 760)
    window.show()
    qt_app.processEvents()
    page = window.main_scroll.widget()
    page.setMinimumHeight(window.main_scroll.viewport().height() + 500)
    qt_app.processEvents()

    scrollbar = window.main_scroll.verticalScrollBar()
    assert scrollbar.maximum() > 0

    def send_wheel(widget) -> None:
        local = QPointF(widget.rect().center())
        global_position = QPointF(widget.mapToGlobal(widget.rect().center()))
        event = QWheelEvent(
            local,
            global_position,
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(widget, event)

    scrollbar.setValue(0)
    send_wheel(window.status_label)
    assert scrollbar.value() > 0

    scrollbar.setValue(0)
    selected_index = window.mode_combo.currentIndex()
    send_wheel(window.mode_combo)
    assert window.mode_combo.currentIndex() == selected_index
    assert scrollbar.value() > 0

    scrollbar.setValue(0)
    send_wheel(window.mode_combo.view().viewport())
    assert window.mode_combo.currentIndex() == selected_index
    assert scrollbar.value() > 0


def test_popup_button_is_positioned_at_hero_card_upper_right(window, qt_app) -> None:
    window.resize(1200, 900)
    window.show()
    qt_app.processEvents()
    hero_card = window.findChild(main_window_module.QFrame, "heroCard")
    assert hero_card is not None

    popup_position = window.popup_button.mapTo(hero_card, QPoint(0, 0))
    assert popup_position.x() > hero_card.width() // 2
    assert popup_position.y() < hero_card.height() // 2
    assert abs(popup_position.x() + window.popup_button.width() - (hero_card.width() - 24)) <= 4


def test_internal_capture_interval_defaults_to_fast_polling(window) -> None:
    assert window.config.stable_time_ms == 400


def test_automatic_capture_can_run_ocr_while_translation_is_in_flight(window, monkeypatch) -> None:
    window.region = {"left": 0, "top": 0, "width": 64, "height": 32}
    window._timer.start()
    window._translation_running = True
    captured = Image.new("RGB", (64, 32), "white")
    window._grab_region = lambda *_args: captured
    submitted = []
    window._start_candidate_recognition = lambda image, digest, box_id=None: submitted.append((image, box_id))
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 5.0)

    window._capture_tick()

    assert len(submitted) == 1


def test_latest_partial_text_replaces_stale_pending_translation(window) -> None:
    window._translation_running = True

    window._start_confirmed_translation("partial", "frame-1", "box-a")
    window._start_confirmed_translation("partial phrase", "frame-2", "box-a")

    assert window._pending_translations["box-a"] == ("partial phrase", "frame-2", window._capture_generation)


def test_deleting_box_while_ocr_is_running_ignores_late_result(window, monkeypatch) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    window._ocr_running = True
    window._active_ocr_generation = window._capture_generation
    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args: True)

    window._delete_box(box_id)
    window._on_automatic_ocr_finished(box_id, "frame-1", "fala reconhecida", "")

    assert box_id not in window.box_states
    assert box_id not in window.box_overlays
    assert not window._translation_running
    assert not window._pending_translations


def test_deleting_box_while_translation_is_running_ignores_late_result(window, monkeypatch) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    window._translation_running = True
    window._active_automatic_generation = window._capture_generation
    window._pending_translations[box_id] = (
        "fala pendente", "frame-2", window._capture_generation
    )
    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args: True)

    window._delete_box(box_id)
    window._on_automatic_translation_finished(
        box_id, "fala apagada", "frame-1", "fala apagada", "tradução atrasada", ""
    )

    assert box_id not in window.box_states
    assert box_id not in window.box_overlays
    assert box_id not in window._pending_translations
    assert not window._translation_running
    assert window.translation_label.text() == "A tradução para português aparecerá aqui."


def test_failed_translation_waits_for_backoff_before_retrying_same_text(
    window, monkeypatch
) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    state = window.box_states[box_id]
    text = "fala temporariamente indisponível"
    started: list[str] = []
    window._start_confirmed_translation = lambda value, *_args, **_kwargs: started.append(value)
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 10.0)
    window._translation_running = True
    window._active_automatic_generation = window._capture_generation
    window._pending_translations[box_id] = (text, "frame-2", window._capture_generation)

    window._on_automatic_translation_finished(box_id, text, "frame-1", text, "", "erro temporário")
    assert started == []
    assert state["failed_text"] == text
    assert state["retry_after"] == 11.0
    assert window.original_label.text() == text

    window._active_ocr_generation = window._capture_generation
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 10.5)
    window._on_automatic_ocr_finished(box_id, "frame-2", text, "")
    assert started == []

    window._active_ocr_generation = window._capture_generation
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 11.1)
    window._on_automatic_ocr_finished(box_id, "frame-2", text, "")
    assert started == [text]


def test_translation_started_before_pause_cannot_make_caption_visible_again(window, qt_app) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    overlay = window.box_overlays[box_id]
    overlay.set_text("texto anterior", "tradução anterior")
    overlay.show()
    window._timer.start()
    window._toggle_capture()
    qt_app.processEvents()

    window._translation_running = True
    window._active_automatic_translation = (box_id, "新しい文", "frame-1")
    window._active_automatic_generation = window._capture_generation - 1
    window._on_automatic_translation_finished(box_id, "新しい文", "frame-1", "新しい文", "Nova tradução", "")

    assert not overlay.isVisible()
    assert (overlay.original_text, overlay.translated_text) == ("", "")


def test_manual_translation_started_before_pause_cannot_restore_caption(window) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    overlay.show()
    window._timer.start()
    window._toggle_capture()

    window._job_running = True
    window._active_manual_generation = window._capture_generation - 1
    window._on_processing_finished("日本語", "Tradução", "")

    assert not overlay.isVisible()
    assert (overlay.original_text, overlay.translated_text) == ("", "")


def test_capture_does_not_start_ocr_if_paused_during_screenshot(window, monkeypatch) -> None:
    window.region = {"left": 0, "top": 0, "width": 64, "height": 32}
    window._timer.start()
    window.overlay.capture_excluded = False
    window.overlay.show()
    submitted = []

    class Capture:
        def grab(self, _region):
            window._toggle_capture()
            return SimpleNamespace(size=(64, 32), rgb=Image.new("RGB", (64, 32), "white").tobytes())

    window.capture = Capture()
    window._start_candidate_recognition = lambda *args: submitted.append(args)

    window._capture_tick()

    assert not window._timer.isActive()
    assert not window.overlay.isVisible()
    assert (window.overlay.original_text, window.overlay.translated_text) == ("", "")
    assert submitted == []


def test_already_translated_text_schedules_next_check_at_fixed_interval(window, monkeypatch) -> None:
    window._active_task_kind = "recognize"
    window._active_candidate_digest = "animated-frame"
    window._last_text = "Already translated dialogue"
    window.config.stable_time_ms = 1000
    monkeypatch.setattr(main_window_module.time, "monotonic", lambda: 20.0)

    window._on_processing_finished("Already translated dialogue", "", "")

    assert window._last_submitted_digest == "animated-frame"
    assert window._next_candidate_due == 21.0


def test_region_selection_hides_then_restores_main_window(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            self.visible = True

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window.show()

    window._select_region()
    assert window.isHidden()

    window._selector.region_selected.emit(QRect(10, 20, 200, 60))
    assert window.isVisible()
    assert window.region == {"left": 10, "top": 20, "width": 200, "height": 60}


def test_too_small_region_still_restores_main_window(window) -> None:
    from PySide6.QtCore import QRect

    window.hide()

    window._on_region_selected(QRect(0, 0, 10, 10))

    assert window.isVisible()
    assert window.status_label.text() == "Região muito pequena. Selecione novamente."


def test_cancelled_region_selection_restores_main_window(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window.show()
    window._select_region()
    window._selector.cancelled.emit()

    assert window.isVisible()
    assert window.status_label.text() == "Seleção cancelada."


def test_multiple_region_selections_create_independent_caption_boxes(window) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    first = window.box_configs[0]
    window._on_region_selected(QRect(400, 500, 300, 90))
    second = window.box_configs[1]

    assert first.box_id != second.box_id
    assert first.capture_region == {"left": 10, "top": 20, "width": 240, "height": 80}
    assert second.capture_region == {"left": 400, "top": 500, "width": 300, "height": 90}
    assert first.box_id in window.box_overlays and second.box_id in window.box_overlays
    assert first.box_id in window.box_states and second.box_id in window.box_states
    assert window.box_overlays[first.box_id].title_label.text() == "Legenda 1"
    assert window.box_overlays[second.box_id].title_label.text() == "Legenda 2"
    assert window.box_overlays[first.box_id].windowTitle() == "Yomirai — Legenda 1"
    assert window.box_overlays[second.box_id].windowTitle() == "Yomirai — Legenda 2"


def test_caption_names_are_renumbered_after_removing_a_box(window, monkeypatch) -> None:
    from PySide6.QtCore import QRect

    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args: True)
    window._on_region_selected(QRect(10, 20, 240, 80))
    window._on_region_selected(QRect(400, 500, 300, 90))
    first_id, second_id = [box.box_id for box in window.box_configs]

    window._delete_box(first_id)

    remaining_overlay = window.box_overlays[second_id]
    assert remaining_overlay.title_label.text() == "Legenda 1"
    assert remaining_overlay.windowTitle() == "Yomirai — Legenda 1"


def test_deleting_last_box_then_adding_another_keeps_overlay_reference_valid(
    window, qt_app, monkeypatch
) -> None:
    from PySide6.QtCore import QRect

    monkeypatch.setattr(window, "_confirm_yes_no", lambda *_args: True)

    window._on_region_selected(QRect(10, 20, 240, 80))
    old_id = window.box_configs[0].box_id
    window._delete_box(old_id)
    qt_app.processEvents()

    assert window.box_configs == []
    assert window.overlay is not None
    window._on_region_selected(QRect(400, 200, 300, 90))

    assert len(window.box_configs) == 1
    assert window.box_configs[0].box_id != old_id
    assert window.box_configs[0].box_id in window.box_overlays


def test_overlay_style_is_independent_of_the_main_window_theme(window) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]

    box.font_family = "Arial"
    box.font_size = 22
    overlay.set_box_font(box.font_family, box.font_size)
    box.background_color = "#224466"
    box.font_color = "#FEDCBA"
    overlay.set_colors(box.background_color, box.font_color)
    original_panel = overlay._panel.name()
    original_foreground = overlay._foreground
    original_theme = overlay.theme

    window.apply_theme("light", persist=False)

    assert overlay.font_family == "Arial"
    assert overlay.font_size == 22
    assert window.config.theme == "light"
    assert overlay.theme == original_theme == "dark"
    assert overlay._panel.name() == original_panel
    assert overlay._foreground == original_foreground
    assert box.background_color == "#224466"
    assert box.font_color == "#FEDCBA"
    assert not hasattr(window, "region_badge")

    window._on_region_selected(QRect(400, 500, 300, 90))
    new_overlay = window.box_overlays[window.box_configs[-1].box_id]
    assert new_overlay.theme == "dark"


def test_overlay_lock_controls_click_through_and_resize_never_changes_capture_region(window) -> None:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QImage

    window._on_region_selected(QRect(10, 20, 240, 80))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]
    assert not overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
    overlay.set_locked(False)
    assert not overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    overlay.options_button.click()
    assert not overlay.style_panel.isHidden()
    overlay.options_button.click()
    assert overlay.style_panel.isHidden()
    window._on_overlay_geometry_changed(box.box_id, QRect(100, 110, 500, 220))

    assert box.geometry == {"left": 100, "top": 110, "width": 500, "height": 220}
    assert box.capture_region == {"left": 10, "top": 20, "width": 240, "height": 80}

    overlay.set_locked(True)
    assert overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert not overlay.lock_button.isHidden()
    assert not overlay.lock_button.icon().isNull()
    assert not hasattr(overlay, "translate_button")
    assert overlay.options_button.isHidden()
    original_exstyle = 0x00080000 | 0x00000020
    assert overlay.clickthrough_exstyle(original_exstyle, False) == 0x00080000
    assert overlay.clickthrough_exstyle(0x00080000, True) == original_exstyle

    overlay.set_background_opacity(0)
    overlay.set_locked(False)
    overlay.resize(320, 120)
    overlay.set_text("Clique", "A legenda")
    image = QImage(overlay.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    overlay.render(image)
    assert image.pixelColor(0, 0).alpha() > 0

    overlay.set_locked(True)
    image.fill(Qt.GlobalColor.transparent)
    overlay.render(image)
    assert image.pixelColor(0, 0).alpha() == 0


def test_locked_caption_has_separate_right_side_unlock_button(window, qt_app) -> None:
    from PySide6.QtCore import QRect, Qt

    window._on_region_selected(QRect(10, 20, 300, 120))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    overlay.set_locked(True)
    overlay.show()
    qt_app.processEvents()

    assert overlay.lock_handle.isVisible()
    assert overlay.lock_handle.x() > overlay.x()
    overlay.lock_handle.click()
    qt_app.processEvents()

    assert not overlay.locked
    assert not overlay.lock_handle.isVisible()
    assert not overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput


def test_new_caption_box_shows_its_own_options_unlocked(window) -> None:
    from PySide6.QtCore import QRect, Qt

    window._on_region_selected(QRect(10, 20, 240, 80))
    overlay = window.box_overlays[window.box_configs[0].box_id]

    assert not overlay.locked
    assert not overlay.toolbar.isHidden()
    assert not overlay.options_button.isHidden()
    assert overlay.font_combo is not None
    assert overlay.size_spin is not None
    assert overlay.opacity_slider is not None
    assert not overlay.capture_button.icon().isNull()
    assert not overlay.options_button.icon().isNull()
    assert not overlay.lock_button.icon().isNull()
    assert not overlay.delete_button.icon().isNull()
    assert not hasattr(overlay, "translate_button")
    assert overlay.capture_button.toolTip() == "Selecionar a área de diálogo desta caixa"
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
    for button in (
        overlay.capture_button,
        overlay.options_button,
        overlay.lock_button,
        overlay.delete_button,
    ):
        assert button.toolTip()
        assert button.testAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)
    assert overlay.lock_handle.testAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips)


def test_caption_opacity_slider_has_custom_track_handle_and_value_badge(window) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 260, 100))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    slider_style = overlay.opacity_slider.styleSheet()
    label_style = overlay.opacity_label.styleSheet()

    assert "QSlider::groove:horizontal" in slider_style
    assert "QSlider::sub-page:horizontal" in slider_style
    assert "QSlider::handle:horizontal:hover" in slider_style
    assert "border-radius:6px" in label_style
    assert overlay.opacity_label.minimumWidth() == 42
    assert overlay.opacity_slider.value() == overlay.background_opacity


def test_caption_style_panel_expands_to_fit_and_restores_box_size(window) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 260, 100))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    original_size = overlay.size()

    overlay.options_button.click()

    assert overlay.width() >= overlay.minimumSizeHint().width()
    assert overlay.height() >= overlay.minimumSizeHint().height()
    assert not overlay.style_panel.isHidden()

    overlay.options_button.click()

    assert overlay.size() == original_size
    assert overlay.style_panel.isHidden()


def test_caption_color_controls_update_and_persist_box_colors(window, monkeypatch) -> None:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication
    from overlay import translation_overlay as overlay_module

    window._on_region_selected(QRect(10, 20, 300, 120))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]
    overlay.options_button.click()
    assert not overlay.style_panel.isHidden()
    assert overlay.background_color_button.toolTip() == "Escolher a cor de fundo desta legenda"
    assert overlay.font_color_button.toolTip() == "Escolher a cor da fonte desta legenda"
    monkeypatch.setattr(
        overlay_module.QColorDialog,
        "getColor",
        lambda _initial, _parent, title: QColor("#293344" if "fundo" in title.lower() else "#E9EDF4"),
    )

    overlay.background_color_button.click()
    overlay.font_color_button.click()
    QApplication.processEvents()

    assert box.background_color == "#293344"
    assert box.font_color == "#E9EDF4"
    assert overlay.background_color == "#293344"
    assert overlay.font_color == "#E9EDF4"


def test_caption_reset_button_restores_style_defaults_and_keeps_box_geometry(window) -> None:
    from PySide6.QtCore import QRect
    from core.config import (
        DEFAULT_CAPTION_BACKGROUND_OPACITY,
        DEFAULT_CAPTION_FONT_FAMILY,
        DEFAULT_CAPTION_FONT_SIZE,
    )

    window._on_region_selected(QRect(10, 20, 300, 120))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]
    geometry_before = overlay.geometry()
    capture_region_before = box.capture_region.copy()
    overlay.set_box_font("Arial", 24)
    overlay.set_background_opacity(37)
    overlay.set_colors("#293344", "#E9EDF4")

    overlay.reset_style_button.click()

    assert overlay.font_family == DEFAULT_CAPTION_FONT_FAMILY
    assert overlay.font_size == DEFAULT_CAPTION_FONT_SIZE
    assert overlay.background_opacity == DEFAULT_CAPTION_BACKGROUND_OPACITY
    assert overlay.background_color == ""
    assert overlay.font_color == ""
    assert box.font_family == DEFAULT_CAPTION_FONT_FAMILY
    assert box.font_size == DEFAULT_CAPTION_FONT_SIZE
    assert box.background_opacity == DEFAULT_CAPTION_BACKGROUND_OPACITY
    assert box.background_color == ""
    assert box.font_color == ""
    assert overlay.geometry() == geometry_before
    assert box.capture_region == capture_region_before


def test_caption_settings_are_saved_when_application_closes(window, monkeypatch) -> None:
    from dataclasses import asdict
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 300, 120))
    box = window.box_configs[0]
    overlay = window.box_overlays[box.box_id]
    overlay.font_family = "Arial"
    overlay.font_size = 23
    overlay.background_opacity = 42
    overlay.background_color = "#293344"
    overlay.font_color = "#E9EDF4"
    overlay.setGeometry(QRect(210, 310, 460, 140))
    saved_configs = []
    monkeypatch.setattr(
        window.config,
        "save",
        lambda: saved_configs.append(asdict(window.config)),
    )

    window.close()

    saved_box = saved_configs[-1]["overlays"][0]
    assert saved_box["font_family"] == "Arial"
    assert saved_box["font_size"] == 23
    assert saved_box["background_opacity"] == 42
    assert saved_box["background_color"] == "#293344"
    assert saved_box["font_color"] == "#E9EDF4"
    assert saved_box["geometry"] == {
        "left": 210,
        "top": 310,
        "width": 460,
        "height": 140,
    }


def test_deleting_caption_requires_confirmation_and_can_be_cancelled(window, monkeypatch) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    observed = {}

    def reject_delete(title, text):
        observed.update(title=title, text=text)
        return False

    monkeypatch.setattr(window, "_confirm_yes_no", reject_delete)
    window._delete_box(box_id)

    assert len(window.box_configs) == 1
    assert window.box_configs[0].box_id == box_id
    assert "configurações" in observed["text"].lower()
    assert "apagar" in observed["text"].lower()


def test_confirmation_dialog_buttons_are_portuguese_and_safe_by_default(
    window, monkeypatch
) -> None:
    from PySide6.QtWidgets import QMessageBox

    observed = {}

    def inspect_dialog(dialog):
        observed["labels"] = {button.text() for button in dialog.buttons()}
        observed["default"] = dialog.defaultButton().text()
        observed["escape"] = dialog.escapeButton().text()
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "exec", inspect_dialog)

    assert not window._confirm_yes_no("Confirmar ação?", "Deseja continuar?")
    assert {"Sim", "Não"}.issubset(observed["labels"])
    assert observed["default"] == "Não"
    assert observed["escape"] == "Não"


def test_box_options_dialog_can_change_and_save_both_colors(window, monkeypatch) -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QDialog, QPushButton
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 300, 120))
    box = window.box_configs[0]
    monkeypatch.setattr(
        main_window_module.QColorDialog,
        "getColor",
        lambda _initial, _parent, title: QColor("#293344" if "fundo" in title.lower() else "#E9EDF4"),
    )

    def choose_colors_and_accept(dialog):
        for button in dialog.findChildren(QPushButton):
            if button.accessibleName().startswith("Alterar cor"):
                button.click()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", choose_colors_and_accept)
    window._edit_box_options(box.box_id)

    assert box.background_color == "#293344"
    assert box.font_color == "#E9EDF4"
    overlay = window.box_overlays[box.box_id]
    assert overlay.background_color == "#293344"
    assert overlay.font_color == "#E9EDF4"


def test_floating_popup_retracts_after_one_second(qt_app) -> None:
    from overlay.floating_popup import FloatingPopup
    from PySide6.QtCore import QSize

    popup = FloatingPopup()
    try:
        assert popup.COLLAPSE_DELAY_MS == 1000
        assert popup._collapse_timer.interval() == 1000
        assert popup.COLLAPSED_SIZE == (62, 54)
        assert popup.EXPANDED_SIZE[0] > popup.COLLAPSED_SIZE[0]
        assert popup.minimumSize() == QSize(*popup.COLLAPSED_SIZE)
        assert popup.maximumSize() == QSize(*popup.EXPANDED_SIZE)

        popup.show()
        qt_app.processEvents()
        popup._apply_expanded(True, animate=False)
        assert popup.isExpanded
        assert popup.size() == QSize(*popup.EXPANDED_SIZE)
        popup._apply_expanded(False, animate=False)
        assert not popup.isExpanded
        assert popup.size() == QSize(*popup.COLLAPSED_SIZE)
        assert popup.opacity_effect.opacity() == popup.COLLAPSED_OPACITY
    finally:
        popup.close()


def test_popup_drag_position_survives_collapse_and_stays_on_screen(qt_app) -> None:
    from PySide6.QtCore import QPoint, QSize
    from overlay.floating_popup import FloatingPopup

    popup = FloatingPopup()
    try:
        popup.show()
        qt_app.processEvents()
        popup._apply_expanded(True, animate=False)
        screen = QApplication.primaryScreen().availableGeometry()
        popup._move_popup_to(QPoint(screen.left() + 36, screen.top() + 44))
        saved_collapsed_position = popup._collapsed_geometry.topLeft()

        popup._apply_expanded(False, animate=False)

        assert popup.pos() == saved_collapsed_position
        assert popup.size() == QSize(*popup.COLLAPSED_SIZE)

        popup._move_popup_to(QPoint(screen.left() - 1000, screen.top() - 1000))
        assert popup.geometry().left() >= screen.left()
        assert popup.geometry().top() >= screen.top()
    finally:
        popup.close()


def test_popup_button_requests_dialogue_region_selection(qt_app) -> None:
    from overlay.floating_popup import FloatingPopup

    popup = FloatingPopup()
    requested = []
    popup.select_region.connect(lambda: requested.append(True))
    try:
        assert popup.select_region_button.accessibleName() == "Selecionar área de diálogo"
        assert "Ctrl+Shift+R" in popup.select_region_button.toolTip()
        popup.select_region_button.click()
        assert requested == [True]
    finally:
        popup.close()


def test_region_selection_keeps_main_window_minimized(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    monkeypatch.setattr(window, "isMinimized", lambda: True)
    monkeypatch.setattr(window, "isVisible", lambda: True)
    restored = []
    monkeypatch.setattr(window, "showMinimized", lambda: restored.append(True))

    window._select_region()
    window._selector.cancelled.emit()

    assert restored == [True]
    assert not window._selection_main_state_saved


def test_popup_button_starts_region_selection_and_hides_windows(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window.show()
    window._open_popup()
    popup = window._popup
    assert popup is not None

    popup.select_region_button.click()

    assert window.isHidden()
    assert not popup.isVisible()
    assert isinstance(window._selector, FakeSelector)
    window._selector.cancelled.emit()


def test_shortcut_workspace_shows_actions_in_priority_order(window) -> None:
    expected = [
        "select_region",
        "toggle_capture",
        "toggle_overlays",
        "reprocess_dialogue",
        "toggle_overlay_mode",
        "toggle_popup",
    ]

    assert list(window.shortcut_editors) == expected
    assert window.shortcut_card.isVisibleTo(window.main_scroll.widget())
    assert window.nav_shortcuts_button.accessibleName().strip() == "Atalhos"
    assert window.shortcut_reset_button.text() == "Restaurar padrões"
    assert window.shortcut_save_button.text() == "Salvar atalhos"
    assert any(
        label.text()
        == "Personalize os comandos do Yomirai.\nUse Ctrl/Shift/Alt, e uma tecla final."
        for label in window.findChildren(QLabel)
    )
    assert [setting[3] for setting in main_window_module.SHORTCUT_SETTINGS] == [
        "Abre a ferramenta para selecionar a área da tela onde os diálogos serão reconhecidos.",
        "Inicia ou pausa a leitura automática das regiões configuradas.",
        "Exibe ou oculta todas as caixas de legenda sem interromper a captura.",
        "Realiza uma nova leitura da região configurada e solicita uma nova tradução.",
        "Alterna entre a exibição do texto original com tradução ou somente a tradução.",
        "Exibe ou oculta o painel flutuante de controles do Yomirai.",
    ]


def test_shortcut_workspace_saves_custom_bindings_and_restores_defaults(window) -> None:
    window.shortcut_editors["select_region"].setKeySequence(QKeySequence("Ctrl+Alt+F"))
    window.shortcut_editors["reprocess_dialogue"].setKeySequence(
        QKeySequence("Ctrl+Alt+D")
    )

    window._save_shortcut_settings()

    assert window.config.region_selection_shortcut == "Ctrl+Alt+F"
    assert window.config.reprocess_dialogue_shortcut == "Ctrl+Alt+D"
    assert "personalizados salvos" in window.shortcut_status_label.text().lower()

    window.shortcut_reset_button.click()

    assert window.config.region_selection_shortcut == "Ctrl+Shift+R"
    assert window.config.capture_toggle_shortcut == "Ctrl+Shift+C"
    assert window.config.overlay_toggle_shortcut == "Ctrl+Shift+H"
    assert window.config.reprocess_dialogue_shortcut == "Ctrl+Shift+D"
    assert window.config.overlay_mode_toggle_shortcut == "Ctrl+Shift+M"
    assert window.config.popup_toggle_shortcut == "Ctrl+Shift+P"
    assert "padrão restaurados" in window.shortcut_status_label.text().lower()


def test_shortcut_workspace_rejects_duplicate_combinations(window) -> None:
    window.shortcut_editors["toggle_capture"].setKeySequence(
        window.shortcut_editors["select_region"].keySequence()
    )

    values, error = window._shortcut_values_from_editors()

    assert values is None
    assert "repetido" in error.lower()


def test_reprocess_dialogue_requires_active_capture_and_forces_next_read(
    window, monkeypatch
) -> None:
    from PySide6.QtCore import QRect

    window._on_region_selected(QRect(10, 20, 240, 80))
    window._reprocess_dialogue()
    assert "inicie a captura" in window.status_label.text().lower()

    window._timer.start()
    forced = []
    monkeypatch.setattr(
        window, "_capture_tick", lambda *, force=False: forced.append(force)
    )
    window._reprocess_dialogue()

    assert forced == [True]
    assert window._state(window.box_configs[0].box_id)["last_text"] == ""


def test_shortcut_overlay_mode_cycles_between_both_and_replace(window) -> None:
    assert window.mode_combo.currentData() == "both"

    window._toggle_overlay_mode()
    assert window.mode_combo.currentData() == "replace"
    assert window.config.overlay_mode == "replace"

    window._toggle_overlay_mode()
    assert window.mode_combo.currentData() == "both"
    assert window.config.overlay_mode == "both"


def test_minimizing_main_window_opens_popup_until_user_closes_it(window, monkeypatch, qt_app) -> None:
    from PySide6.QtCore import QEvent

    opened: list[bool] = []
    monkeypatch.setattr(window, "_open_popup", lambda: opened.append(True))
    monkeypatch.setattr(window, "isMinimized", lambda: True)

    window.changeEvent(QEvent(QEvent.Type.WindowStateChange))
    qt_app.processEvents()

    assert opened == [True]
    window._on_popup_closed()
    window.changeEvent(QEvent(QEvent.Type.WindowStateChange))
    qt_app.processEvents()

    assert opened == [True]


def test_region_selection_hides_popup_and_caption_windows(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window._on_region_selected(QRect(10, 20, 240, 80))
    overlay = window.box_overlays[window.box_configs[0].box_id]
    overlay.show()
    window._open_popup()
    popup = window._popup
    assert popup is not None
    popup.show()

    window._select_region(window.box_configs[0].box_id)

    assert window.isHidden()
    assert not overlay.isVisible()
    assert not popup.isVisible()
    window._selector.cancelled.emit()
    assert window.isVisible()
    assert overlay.isVisible()
    assert popup.isVisible()


def test_editing_box_region_resumes_automatic_capture(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window._on_region_selected(QRect(10, 20, 240, 80))
    box_id = window.box_configs[0].box_id
    window._timer.start()

    window._select_region(box_id)
    assert not window._timer.isActive()
    window._selector.region_selected.emit(QRect(20, 30, 260, 90))

    assert window._timer.isActive()
    assert window.box_configs[0].capture_region == {
        "left": 20, "top": 30, "width": 260, "height": 90
    }
    assert window.start_button.text() == "Pausar captura"


def test_canceling_box_region_edit_resumes_previous_capture_state(window, monkeypatch) -> None:
    from PySide6.QtCore import QObject, QRect, Signal

    class FakeSelector(QObject):
        region_selected = Signal(QRect)
        cancelled = Signal()

        def show(self):
            pass

    monkeypatch.setattr(main_window_module, "RegionSelector", FakeSelector)
    window._on_region_selected(QRect(10, 20, 240, 80))
    window._timer.start()

    window._select_region(window.box_configs[0].box_id)
    window._selector.cancelled.emit()

    assert window._timer.isActive()
    assert window.start_button.text() == "Pausar captura"
