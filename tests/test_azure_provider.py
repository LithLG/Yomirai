from __future__ import annotations

import pytest
import requests

from translation import azure_provider
from translation.azure_provider import AzureTranslator
from translation.base import TranslationError


class FakeResponse:
    def __init__(self, status_code: int = 200, body=None) -> None:
        self.status_code = status_code
        self.body = body if body is not None else [
            {"translations": [{"text": "Olá do Azure"}]}
        ]

    def json(self):
        return self.body


class FakeSession:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response or FakeResponse()
        self.error = error
        self.calls = []

    def post(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error:
            raise self.error
        return self.response


def make_translator(monkeypatch, source_language="JA", region="eastus", session=None):
    fake_session = session or FakeSession()
    monkeypatch.setattr(azure_provider.requests, "Session", lambda: fake_session)
    translator = AzureTranslator(source_language, region)
    translator.set_api_key("azure-test-key")
    return translator, fake_session


def test_azure_translator_sends_japanese_to_brazilian_portuguese(monkeypatch) -> None:
    translator, session = make_translator(monkeypatch, source_language="JA")

    result = translator.translate("こんにちは", context="texto anterior")

    assert result == "Olá do Azure"
    args, request = session.calls[0]
    assert args == (azure_provider.AZURE_TRANSLATOR_ENDPOINT,)
    assert request["params"] == {"api-version": "3.0", "from": "ja", "to": "pt"}
    assert request["headers"]["Ocp-Apim-Subscription-Key"] == "azure-test-key"
    assert request["headers"]["Ocp-Apim-Subscription-Region"] == "eastus"
    assert request["json"] == [{"Text": "こんにちは"}]
    assert request["timeout"] == (5, 18)


def test_azure_translator_uses_english_and_omits_optional_region(monkeypatch) -> None:
    translator, session = make_translator(monkeypatch, source_language="EN", region="")

    assert translator.translate("The phone is silent.") == "Olá do Azure"
    request = session.calls[0][1]
    assert request["params"]["from"] == "en"
    assert request["params"]["to"] == "pt"
    assert "Ocp-Apim-Subscription-Region" not in request["headers"]


def test_azure_translator_requires_a_key() -> None:
    translator = AzureTranslator()

    with pytest.raises(TranslationError, match="Falta configurar a chave"):
        translator.translate("こんにちは")


@pytest.mark.parametrize(
    ("status_code", "message"),
    [
        (401, "Confira a chave, a região e a cota"),
        (403, "Confira a chave, a região e a cota"),
        (429, "limite de solicitações"),
        (500, "erro HTTP 500"),
    ],
)
def test_azure_translator_maps_http_errors_without_exposing_credentials(
    monkeypatch, status_code, message
) -> None:
    translator, _ = make_translator(
        monkeypatch, session=FakeSession(response=FakeResponse(status_code=status_code))
    )

    with pytest.raises(TranslationError, match=message) as error:
        translator.translate("こんにちは")

    assert "azure-test-key" not in str(error.value)


def test_azure_translator_reports_timeout_and_invalid_response(monkeypatch) -> None:
    translator, _ = make_translator(
        monkeypatch, session=FakeSession(error=requests.Timeout())
    )
    with pytest.raises(TranslationError, match="tempo limite"):
        translator.translate("こんにちは")

    translator, _ = make_translator(
        monkeypatch, session=FakeSession(response=FakeResponse(body={"unexpected": True}))
    )
    with pytest.raises(TranslationError, match="resposta inválida"):
        translator.translate("こんにちは")


def test_azure_translator_rejects_oversized_text_and_unsupported_language(monkeypatch) -> None:
    translator, session = make_translator(monkeypatch)
    with pytest.raises(TranslationError, match="50 mil caracteres"):
        translator.translate("あ" * (azure_provider.AZURE_MAX_TEXT_LENGTH + 1))
    assert session.calls == []

    with pytest.raises(ValueError, match="não suportado"):
        AzureTranslator("FR")
