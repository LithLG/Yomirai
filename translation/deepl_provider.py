from __future__ import annotations

import os
from urllib.parse import urlsplit

import requests
from dotenv import load_dotenv

from translation.base import TranslationError


class DeepLTranslator:
    """DeepL REST adapter; environment credentials are a legacy fallback."""

    _OFFICIAL_API_HOSTS = frozenset({"api.deepl.com", "api-free.deepl.com"})

    def __init__(self, source_language: str = "JA") -> None:
        load_dotenv()
        self.api_key = os.getenv("DEEPL_AUTH_KEY", "").strip()
        configured_api_base = os.getenv("DEEPL_API_BASE", "").strip()
        self._api_base_override = self._validated_api_base(configured_api_base)
        self._api_base_error = bool(configured_api_base and not self._api_base_override)
        self.api_base = self._api_base_override or self._base_for_api_key(self.api_key)
        self.model_type = os.getenv("DEEPL_MODEL_TYPE", "latency_optimized")
        self._session = requests.Session()
        self.set_source_language(source_language)

    def set_api_key(self, api_key: str) -> None:
        self.api_key = api_key.strip()
        if not self._api_base_override:
            self.api_base = self._base_for_api_key(self.api_key)

    @staticmethod
    def _base_for_api_key(api_key: str) -> str:
        if api_key.lower().endswith(":fx"):
            return "https://api-free.deepl.com"
        return "https://api.deepl.com"

    @classmethod
    def _validated_api_base(cls, value: str) -> str:
        if not value:
            return ""
        try:
            parsed = urlsplit(value)
            host = (parsed.hostname or "").lower()
            if (
                parsed.scheme.lower() != "https"
                or host not in cls._OFFICIAL_API_HOSTS
                or parsed.username is not None
                or parsed.password is not None
                or parsed.port not in (None, 443)
                or parsed.path not in ("", "/")
                or parsed.query
                or parsed.fragment
            ):
                return ""
        except ValueError:
            return ""
        return f"https://{host}"

    def set_source_language(self, source_language: str) -> None:
        if source_language not in ("JA", "EN"):
            raise ValueError("Idioma de origem não suportado pelo DeepL neste app.")
        self.source_language = source_language

    def translate(self, text: str, context: str = "") -> str:
        if self._api_base_error:
            raise TranslationError(
                "O endereço DEEPL_API_BASE não é permitido. Use api.deepl.com ou "
                "api-free.deepl.com com HTTPS."
            )
        if not self.api_key:
            raise TranslationError(
                "OCR pronto, mas falta configurar a chave DeepL na interface. "
                "O texto reconhecido já aparece na janela."
            )
        if not text.strip():
            return ""

        url = f"{self.api_base}/v2/translate"
        headers = {
            "Authorization": f"DeepL-Auth-Key {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, object] = {
            "text": [text],
            "source_lang": self.source_language,
            "target_lang": "PT-BR",
            "model_type": self.model_type,
        }
        if context.strip():
            payload["context"] = context[:5000]

        try:
            response = self._session.post(url, headers=headers, json=payload, timeout=(5, 18))
            response.raise_for_status()
            data = response.json()
            translated = data["translations"][0]["text"]
        except requests.Timeout as exc:
            raise TranslationError("A tradução excedeu o tempo limite. Tente novamente.") from exc
        except requests.HTTPError as exc:
            detail = ""
            try:
                detail = response.text[:350]
            except Exception:
                pass
            raise TranslationError(f"Erro HTTP do DeepL: {detail or exc}") from exc
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            raise TranslationError(f"Não foi possível obter a tradução: {exc}") from exc

        if not isinstance(translated, str) or not translated.strip():
            raise TranslationError("O serviço de tradução retornou uma resposta vazia.")
        return translated.strip()
