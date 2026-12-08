import json
from pathlib import Path

import pytest

from core import config
from core.cache import TranslationCache
from core.config import AppConfig, CaptionBoxConfig, GameProfileConfig, GlossaryEntry


def test_load_migrates_legacy_config_and_keeps_source(
    tmp_path: Path, monkeypatch
) -> None:
    legacy = tmp_path / "legacy"
    current = tmp_path / "yomirai"
    legacy.mkdir()
    (legacy / "config.json").write_text(
        json.dumps({"overlay_mode": "replace", "poll_interval_ms": 500}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", legacy)

    loaded = AppConfig.load()

    assert loaded.overlay_mode == "replace"
    assert loaded.poll_interval_ms == 500
    assert (current / "config.json").exists()
    assert (legacy / "config.json").exists()


def test_invalid_numeric_values_and_duplicate_box_ids_are_repaired(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    box = {
        "box_id": "duplicate",
        "capture_region": {"left": 0, "top": 0, "width": 640, "height": 360},
        "font_size": float("inf"),
    }
    (current / "config.json").write_text(
        json.dumps({
            "poll_interval_ms": "invalid",
            "stable_time_ms": float("inf"),
            "region": {"left": float("inf"), "top": 0, "width": 10, "height": 10},
            "overlays": [box, box],
        }),
        encoding="utf-8",
    )

    loaded = AppConfig.load()

    assert loaded.poll_interval_ms == AppConfig.poll_interval_ms
    assert loaded.stable_time_ms == AppConfig.stable_time_ms
    assert loaded.region == box["capture_region"]
    assert len(loaded.overlays) == 2
    assert len({item.box_id for item in loaded.overlays}) == 2
    assert all(item.font_size == 14 for item in loaded.overlays)
    assert CaptionBoxConfig._valid_rect(
        {"left": float("inf"), "top": 0, "width": 10, "height": 10}
    ) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1, 50), (50_000, 2000), (500, 500), ("bad", 250), (float("inf"), 250)],
)
def test_poll_interval_is_clamped_or_replaced_for_invalid_values(
    tmp_path: Path, monkeypatch, value: object, expected: int
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    (current / "config.json").write_text(
        json.dumps({"poll_interval_ms": value}), encoding="utf-8"
    )

    assert AppConfig.load().poll_interval_ms == expected


def test_migration_does_not_overwrite_existing_yomirai_files(
    tmp_path: Path, monkeypatch
) -> None:
    legacy = tmp_path / "legacy"
    current = tmp_path / "yomirai"
    legacy.mkdir()
    current.mkdir()
    (legacy / "config.json").write_text('{"overlay_mode":"replace"}', encoding="utf-8")
    (current / "config.json").write_text('{"overlay_mode":"both"}', encoding="utf-8")
    (legacy / "history.db").write_bytes(b"legacy cache")
    (current / "history.db").write_bytes(b"current cache")
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", legacy)

    config.ensure_app_dir()

    assert (current / "config.json").read_text(encoding="utf-8") == '{"overlay_mode":"both"}'
    assert (current / "history.db").read_bytes() == b"current cache"
    assert (legacy / "config.json").exists()
    assert (legacy / "history.db").exists()


def test_cache_uses_migrated_legacy_database(tmp_path: Path, monkeypatch) -> None:
    legacy = tmp_path / "legacy"
    current = tmp_path / "yomirai"
    legacy.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", legacy)
    old_cache = TranslationCache(legacy / "history.db")
    old_cache.put("こんにちは", "Olá")

    new_cache = TranslationCache()

    assert new_cache.db_path == current / "history.db"
    assert new_cache.get("こんにちは") == "Olá"
    assert (legacy / "history.db").exists()


def test_translation_cache_separates_providers_and_keeps_legacy_deepl_key(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "history.db")
    cache.put("こんにちは", "Olá (Argos)", provider="argos")
    cache.put("こんにちは", "Olá (DeepL)", provider="deepl")

    assert cache.get("こんにちは", provider="argos") == "Olá (Argos)"
    assert cache.get("こんにちは", provider="deepl") == "Olá (DeepL)"
    assert TranslationCache.make_key("こんにちは") == TranslationCache.make_key(
        "こんにちは", provider="deepl"
    )


def test_source_language_loads_english(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    (current / "config.json").write_text('{"source_language":"EN"}', encoding="utf-8")

    assert AppConfig.load().source_language == "EN"


def test_invalid_source_language_falls_back_to_japanese(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    (current / "config.json").write_text('{"source_language":"FR"}', encoding="utf-8")

    assert AppConfig.load().source_language == "JA"


def test_legacy_japanese_ocr_setting_is_ignored_and_removed_on_save(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    path = current / "config.json"
    path.write_text(
        '{"japanese_ocr_engine":"manga","source_language":"JA"}',
        encoding="utf-8",
    )

    settings = AppConfig.load()

    assert settings.source_language == "JA"
    assert not hasattr(settings, "japanese_ocr_engine")
    settings.save()
    assert "japanese_ocr_engine" not in json.loads(path.read_text(encoding="utf-8"))


def test_argos_is_the_default_translation_provider(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    path = current / "config.json"

    path.write_text('{"source_language":"EN"}', encoding="utf-8")
    assert AppConfig.load().translation_provider == "argos"

    path.write_text('{"translation_provider":"deepl"}', encoding="utf-8")
    assert AppConfig.load().translation_provider == "deepl"

    path.write_text('{"translation_provider":"azure"}', encoding="utf-8")
    assert AppConfig.load().translation_provider == "azure"

    path.write_text('{"translation_provider":"unknown"}', encoding="utf-8")
    assert AppConfig.load().translation_provider == "argos"


def test_translation_provider_is_saved_with_preferences(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    settings = AppConfig(translation_provider="deepl")

    settings.save()

    assert AppConfig.load().translation_provider == "deepl"


def test_config_save_replaces_json_and_cleans_temporary_file(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    path = current / "config.json"
    path.write_text('{"overlay_mode":"replace"}', encoding="utf-8")

    AppConfig(overlay_mode="both").save()

    assert json.loads(path.read_text(encoding="utf-8"))["overlay_mode"] == "both"
    assert not (current / "config.json.tmp").exists()


def test_config_save_keeps_previous_file_when_atomic_replace_fails(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    path = current / "config.json"
    original = '{"overlay_mode":"replace"}'
    path.write_text(original, encoding="utf-8")

    def fail_replace(*_args) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(config.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        AppConfig(overlay_mode="both").save()
    assert path.read_text(encoding="utf-8") == original
    assert not (current / "config.json.tmp").exists()


def test_game_profile_config_validates_and_round_trips(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    profile = GameProfileConfig.from_dict({
        "profile_id": "sg-profile",
        "name": "  Steins;Gate  ",
        "source_language": "EN",
        "translation_provider": "deepl",
        "overlay_mode": "replace",
        "azure_translator_region": "brazilsouth",
        "overlays": [{
            "box_id": "caption-1",
            "capture_region": {"left": 10, "top": 20, "width": 400, "height": 80},
        }],
    })
    assert profile is not None
    settings = AppConfig(
        game_profiles=[profile],
        active_game_profile_id=profile.profile_id,
    )

    settings.save()
    loaded = AppConfig.load()

    assert loaded.active_game_profile_id == "sg-profile"
    assert loaded.game_profiles[0].name == "Steins;Gate"
    assert loaded.game_profiles[0].source_language == "EN"
    assert loaded.game_profiles[0].translation_provider == "deepl"
    assert loaded.game_profiles[0].overlay_mode == "replace"
    assert loaded.game_profiles[0].azure_translator_region == "brazilsouth"
    assert loaded.game_profiles[0].overlays[0].box_id == "caption-1"


def test_game_profile_loader_discards_invalid_duplicate_and_oversized_entries() -> None:
    profiles = [
        {"profile_id": "one", "name": "Game", "source_language": "EN"},
        {"profile_id": "two", "name": " game ", "translation_provider": "unknown"},
        {"profile_id": "three", "name": "   "},
    ]

    profile = GameProfileConfig.from_dict(profiles[0])
    assert profile is not None
    assert profile.name == "Game"
    assert profile.source_language == "EN"
    assert profile.translation_provider == "argos"
    assert GameProfileConfig.from_dict(profiles[2]) is None


def test_config_loader_bounds_profiles_and_deduplicates_names_and_ids(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    profiles = [{"profile_id": "duplicate", "name": f"Game {index}"} for index in range(52)]
    profiles[1]["profile_id"] = "duplicate"
    (current / "config.json").write_text(json.dumps({"game_profiles": profiles}), encoding="utf-8")

    loaded = AppConfig.load()

    assert len(loaded.game_profiles) == config.MAX_GAME_PROFILES
    assert loaded.game_profiles[0].name == "Game 0"
    assert loaded.game_profiles[1].profile_id != loaded.game_profiles[0].profile_id
    assert len({item.profile_id for item in loaded.game_profiles}) == len(loaded.game_profiles)
    assert len({item.name.casefold() for item in loaded.game_profiles}) == len(loaded.game_profiles)

    (current / "config.json").write_text(
        json.dumps({"game_profiles": [
            {"profile_id": "one", "name": "Game"},
            {"profile_id": "two", "name": " game "},
            {"profile_id": "bad", "name": " "},
        ]}),
        encoding="utf-8",
    )
    assert [item.name for item in AppConfig.load().game_profiles] == ["Game"]


def test_glossary_entries_are_bounded_validated_and_persisted(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    entry = GlossaryEntry.from_dict({
        "match_text": "  the Organization  ",
        "preferred_text": "  a Organização  ",
    })
    assert entry == GlossaryEntry("the Organization", "a Organização")
    assert GlossaryEntry.from_dict({"match_text": "Same", "preferred_text": "Same"}) is None
    assert GlossaryEntry.from_dict({"match_text": "Same", "preferred_text": "same"}) is None
    assert GlossaryEntry.from_dict({"match_text": " ", "preferred_text": "Term"}) is None

    AppConfig(glossary_entries=[entry]).save()

    assert AppConfig.load().glossary_entries == [entry]


def test_azure_provider_and_region_are_saved_with_preferences(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    settings = AppConfig(translation_provider="azure", azure_translator_region=" eastus ")

    settings.save()
    loaded = AppConfig.load()

    assert loaded.translation_provider == "azure"
    assert loaded.azure_translator_region == "eastus"


def test_invalid_azure_region_is_reset_to_empty(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    (current / "config.json").write_text(
        '{"azure_translator_region":42}', encoding="utf-8"
    )

    assert AppConfig.load().azure_translator_region == ""


def test_stability_interval_is_preserved_and_old_change_default_is_migrated(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    (current / "config.json").write_text(
        '{"stable_time_ms":650,"change_threshold":2.0}', encoding="utf-8"
    )

    migrated = AppConfig.load()

    assert migrated.stable_time_ms == 650
    assert migrated.change_threshold == 0.75

    (current / "config.json").write_text(
        '{"stable_time_ms":1800,"change_threshold":1.25}', encoding="utf-8"
    )
    customized = AppConfig.load()

    assert customized.stable_time_ms == 1800
    assert customized.change_threshold == 1.25


def test_fixed_interval_preserves_custom_value_and_clamps_invalid_range(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    path = current / "config.json"

    path.write_text('{"stable_time_ms":650}', encoding="utf-8")
    assert AppConfig.load().stable_time_ms == 650

    path.write_text('{"stable_time_ms":9000}', encoding="utf-8")
    assert AppConfig.load().stable_time_ms == 3000

    path.write_text('{"stable_time_ms":1000}', encoding="utf-8")
    assert AppConfig.load().stable_time_ms == 400


def test_legacy_region_migrates_to_independent_caption_box(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    region = {"left": 100, "top": 200, "width": 640, "height": 140}
    (current / "config.json").write_text(
        json.dumps({"region": region, "overlay_mode": "replace"}),
        encoding="utf-8",
    )

    loaded = AppConfig.load()

    assert len(loaded.overlays) == 1
    assert loaded.overlays[0].capture_region == region
    assert loaded.overlays[0].geometry == region
    assert loaded.overlays[0].locked is False
    assert loaded.overlays[0].font_size == 14

    loaded.save()
    saved = json.loads((current / "config.json").read_text(encoding="utf-8"))
    assert saved["overlays"][0]["capture_region"] == region
    assert saved["region"] == region


def test_caption_boxes_round_trip_and_invalid_boxes_are_skipped(tmp_path: Path, monkeypatch) -> None:
    current = tmp_path / "yomirai"
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    current.mkdir()
    box_a = CaptionBoxConfig(
        box_id="first",
        capture_region={"left": 5, "top": 10, "width": 320, "height": 90},
        geometry={"left": 500, "top": 400, "width": 420, "height": 100},
        font_family="Arial",
        font_size=22,
        background_color="#293344",
        font_color="#e9edf4",
        locked=False,
    )
    box_b = CaptionBoxConfig(
        box_id="second",
        capture_region={"left": 200, "top": 40, "width": 350, "height": 120},
        geometry={"left": 100, "top": 80, "width": 350, "height": 120},
    )
    settings = AppConfig(overlays=[box_a, box_b], theme="light", popup_enabled=True)
    settings.save()

    loaded = AppConfig.load()

    assert [box.box_id for box in loaded.overlays] == ["first", "second"]
    assert loaded.overlays[0].geometry == box_a.geometry
    assert loaded.overlays[0].font_family == "Arial"
    assert loaded.overlays[0].font_size == 22
    assert loaded.overlays[0].background_color == "#293344"
    assert loaded.overlays[0].font_color == "#E9EDF4"
    assert loaded.overlays[0].locked is False
    assert loaded.theme == "light"
    assert loaded.popup_enabled is True

    (current / "config.json").write_text(
        '{"overlays":[{"box_id":"bad","capture_region":{"left":0,"top":0,"width":0,"height":10}}]}',
        encoding="utf-8",
    )
    assert AppConfig.load().overlays == []

    invalid_colors = CaptionBoxConfig.from_dict(
        {
            "capture_region": {"left": 0, "top": 0, "width": 20, "height": 20},
            "background_color": "red",
            "font_color": "#12GG34",
        }
    )
    assert invalid_colors is not None
    assert invalid_colors.background_color == ""
    assert invalid_colors.font_color == ""


def test_shortcut_preferences_default_validate_and_persist(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")
    (current / "config.json").write_text(
        json.dumps({
            "region_selection_shortcut": "Ctrl+Alt+F",
            "capture_toggle_shortcut": 12,
            "overlay_toggle_shortcut": "   ",
            "reprocess_dialogue_shortcut": "Ctrl+Shift+D",
            "overlay_mode_toggle_shortcut": "x" * 65,
            "popup_toggle_shortcut": "Ctrl+Shift+P",
        }),
        encoding="utf-8",
    )

    loaded = AppConfig.load()

    assert loaded.region_selection_shortcut == "Ctrl+Alt+F"
    assert loaded.capture_toggle_shortcut == config.DEFAULT_SHORTCUTS["capture_toggle_shortcut"]
    assert loaded.overlay_toggle_shortcut == config.DEFAULT_SHORTCUTS["overlay_toggle_shortcut"]
    assert loaded.reprocess_dialogue_shortcut == "Ctrl+Shift+D"
    assert loaded.overlay_mode_toggle_shortcut == config.DEFAULT_SHORTCUTS[
        "overlay_mode_toggle_shortcut"
    ]
    assert loaded.popup_toggle_shortcut == "Ctrl+Shift+P"

    loaded.save()
    saved = json.loads((current / "config.json").read_text(encoding="utf-8"))
    assert saved["region_selection_shortcut"] == "Ctrl+Alt+F"
    assert saved["reprocess_dialogue_shortcut"] == "Ctrl+Shift+D"


def test_external_caption_capture_preference_defaults_off_and_round_trips(
    tmp_path: Path, monkeypatch
) -> None:
    current = tmp_path / "yomirai"
    current.mkdir()
    monkeypatch.setattr(config, "APP_DIR", current)
    monkeypatch.setattr(config, "LEGACY_APP_DIR", tmp_path / "legacy")

    assert AppConfig.load().include_captions_in_external_capture is False
    settings = AppConfig(include_captions_in_external_capture=True)
    settings.save()
    assert AppConfig.load().include_captions_in_external_capture is True

    (current / "config.json").write_text(
        '{"include_captions_in_external_capture":"true"}', encoding="utf-8"
    )
    assert AppConfig.load().include_captions_in_external_capture is False
