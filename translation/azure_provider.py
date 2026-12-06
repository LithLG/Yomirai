from __future__ import annotations

import requests

from translation.base import TranslationError


AZURE_TRANSLATOR_ENDPOINT = "https://api.cognitive.microsofttranslator.com/translate"
AZURE_TRANSLATOR_API_VERSION = "3.0"
AZURE_MAX_TEXT_LENGTH = 50_000


class AzureTranslator:
    """Azure Translator Text REST adapter for Japanese/English to Brazilian Portuguese."""

    def __init__(self, source_language: str = "JA", resource_region: str = "") -> None:
        self.api_key = ""
        self.resource_region = ""
        self._session = requests.Session()
        self.set_source_language(source_language)
        self.set_resource_region(resource_region)

    def set_api_key(self, api_key: str) -> None:
        self.api_key = (api_key or "").strip()

    def set_resource_region(self, region: str) -> None:
        self.resource_region = (region or "").strip()

    def set_source_language(self, source_language: str) -> None:
        if source_language not in ("JA", "EN"):
            raise ValueError("Idioma de origem não suportado pelo Azure Translator neste app.")
        self.source_language = source_language

    def translate(self, text: str, context: str = "") -> str:
        del context  # Azure's text API has no dialogue-context parameter.
        if not self.api_key:
            raise TranslationError(
                "Falta configurar a chave do Azure Translator na interface. "
                "O texto reconhecido continua disponível no Yomirai."
            )
        text = (text or "").strip()
        if not text:
            return ""
        if len(text) > AZURE_MAX_TEXT_LENGTH:
            raise TranslationError(
                "O texto excede o limite de 50 mil caracteres por solicitação do Azure Translator."
            )

        headers = {
            "Ocp-Apim-Subscription-Key": self.api_key,
            "Content-Type": "application/json; charset=UTF-8",
        }
        if self.resource_region:
            headers["Ocp-Apim-Subscription-Region"] = self.resource_region

        params = {
            "api-version": AZURE_TRANSLATOR_API_VERSION,
            "from": "ja" if self.source_language == "JA" else "en",
            # Azure uses `pt` for Brazilian Portuguese.
            "to": "pt",
        }
        try:
            response = self._session.post(
                AZURE_TRANSLATOR_ENDPOINT,
                params=params,
                headers=headers,
                json=[{"Text": text}],
                timeout=(5, 18),
            )
        except requests.Timeout as exc:
            raise TranslationError(
                "A conexão com o Azure Translator excedeu o tempo limite. Tente novamente."
            ) from exc
        except requests.RequestException as exc:
            raise TranslationError(
                "Não foi possível conectar ao Azure Translator. Verifique a internet."
            ) from exc

        if response.status_code in (401, 403):
            raise TranslationError(
                "O Azure Translator recusou a solicitação. Confira a chave, a região e a cota do recurso."
            )
        if response.status_code == 429:
            raise TranslationError(
                "O limite de solicitações do Azure Translator foi atingido. Aguarde e tente novamente."
            )
        if response.status_code >= 400:
            raise TranslationError(
                f"O Azure Translator retornou um erro HTTP {response.status_code}."
            )

        try:
            data = response.json()
            translated = data[0]["translations"][0]["text"]
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise TranslationError(
                "O Azure Translator retornou uma resposta inválida. Tente novamente."
            ) from exc

        if not isinstance(translated, str) or not translated.strip():
            raise TranslationError("O Azure Translator retornou uma tradução vazia.")
        return translated.strip()
