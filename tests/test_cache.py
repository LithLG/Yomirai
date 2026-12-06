from pathlib import Path

from core.cache import TranslationCache


def test_translation_cache_roundtrip(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "test.db")
    cache.put("こんにちは", "Olá")
    assert cache.get("こんにちは") == "Olá"
    assert cache.get("さようなら") is None


def test_translation_cache_separates_source_languages(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "test.db")
    cache.put("Hello", "Olá", source_language="EN")
    cache.put("Hello", "こんにちは", source_language="JA")

    assert cache.get("Hello", source_language="EN") == "Olá"
    assert cache.get("Hello", source_language="JA") == "こんにちは"


def test_translation_cache_clear_deletes_all_providers_and_is_idempotent(
    tmp_path: Path,
) -> None:
    cache = TranslationCache(tmp_path / "test.db")
    cache.put("こんにちは", "Olá", provider="argos")
    cache.put("Hello", "Olá", source_language="EN", provider="deepl")

    cache.clear()
    cache.clear()

    assert cache.get("こんにちは", provider="argos") is None
    assert cache.get("Hello", source_language="EN", provider="deepl") is None
