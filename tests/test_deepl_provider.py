from __future__ import annotations

import pytest

from translation import deepl_provider
from translation.deepl_provider import DeepLTranslator


class FakeResponse:
    text = ""

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, list[dict[str, str]]]:
        return {"translations": [{"text": "Não há som."}]}


def test_deepl_translator_sends_english_source_to_brazilian_portuguese(monkeypatch) -> None:
    monkeypatch.setattr(deepl_provider, "load_dotenv", lambda: None)
    monkeypatch.setenv("DEEPL_AUTH_KEY", "test-key")
    captured: dict[str, object] = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    class FakeSession:
        post = staticmethod(fake_post)

    monkeypatch.setattr(deepl_provider.requests, "Session", FakeSession)
    translator = DeepLTranslator(source_language="EN")

    result = translator.translate("There is no sound.")

    assert result == "Não há som."
    assert captured["json"]["source_lang"] == "EN"
    assert captured["json"]["target_lang"] == "PT-BR"


def test_deepl_translator_rejects_unsupported_source_language(monkeypatch) -> None:
    monkeypatch.setattr(deepl_provider, "load_dotenv", lambda: None)
    translator = DeepLTranslator()

    try:
        translator.set_source_language("FR")
    except ValueError as exc:
        assert "não suportado" in str(exc)
    else:
        raise AssertionError("Expected unsupported language to be rejected")


def test_api_host_is_selected_from_auth_key_suffix(monkeypatch) -> None:
    monkeypatch.setattr(deepl_provider, "load_dotenv", lambda: None)
    monkeypatch.delenv("DEEPL_API_BASE", raising=False)
    monkeypatch.setenv("DEEPL_AUTH_KEY", "free-test-key:fx")

    translator = DeepLTranslator()

    assert translator.api_base == "https://api-free.deepl.com"
    translator.set_api_key("pro-test-key")
    assert translator.api_base == "https://api.deepl.com"


def test_official_api_host_override_takes_precedence(monkeypatch) -> None:
    monkeypatch.setattr(deepl_provider, "load_dotenv", lambda: None)
    monkeypatch.setenv("DEEPL_AUTH_KEY", "free-test-key:fx")
    monkeypatch.setenv("DEEPL_API_BASE", "https://api.deepl.com/")

    translator = DeepLTranslator()

    assert translator.api_base == "https://api.deepl.com"
    translator.set_api_key("pro-test-key")
    assert translator.api_base == "https://api.deepl.com"


@pytest.mark.parametrize(
    "value",
    [
        "http://api-free.deepl.com",
        "https://deepl.com.attacker.invalid",
        "https://user@api.deepl.com",
        "https://api.deepl.com:8443",
        "https://api.deepl.com/redirect",
    ],
)
def test_untrusted_api_base_is_rejected_without_sending_api_key(monkeypatch, value) -> None:
    monkeypatch.setattr(deepl_provider, "load_dotenv", lambda: None)
    monkeypatch.setenv("DEEPL_AUTH_KEY", "secret-test-key")
    monkeypatch.setenv("DEEPL_API_BASE", value)
    calls = []

    class FakeSession:
        def post(self, *args, **kwargs):
            calls.append((args, kwargs))
            raise AssertionError("A request must not be sent to an untrusted host")

    monkeypatch.setattr(deepl_provider.requests, "Session", FakeSession)
    translator = DeepLTranslator()

    with pytest.raises(deepl_provider.TranslationError, match="não é permitido"):
        translator.translate("fala")

    assert calls == []
    assert translator.api_base == "https://api.deepl.com"
