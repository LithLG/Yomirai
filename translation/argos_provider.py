from __future__ import annotations

import sys

from translation.base import TranslationError


ARGOS_SOURCE_CODES = {"JA": "ja", "EN": "en"}
ARGOS_TARGET_CODE = "pb"


def argos_import_error(exc: Exception) -> TranslationError:
    if isinstance(exc, ModuleNotFoundError):
        if exc.name == "argostranslate":
            message = (
                "Argos Translate não está instalado neste ambiente. Execute "
                "pip install -r requirements-ocr.txt e reinicie o Yomirai."
            )
        else:
            message = (
                f"Falta uma dependência do Argos ({exc.name or 'desconhecida'}). "
                "Reinstale requirements-ocr.txt e reinicie o Yomirai."
            )
    elif sys.version_info >= (3, 14):
        message = (
            "O Argos Translate ainda não é compatível com Python 3.14 por causa de uma dependência "
            "de segmentação de frases. Use Python 3.12 para executar o Yomirai com tradução Argos."
        )
    else:
        message = "Não foi possível carregar o Argos Translate. Reinstale as dependências do Yomirai."
    return TranslationError(f"{message} Detalhe: {exc}")


class ArgosTranslator:
    """Local Argos Translate adapter for Japanese/English to Brazilian Portuguese."""

    def __init__(self, source_language: str = "JA") -> None:
        self.set_source_language(source_language)

    def set_source_language(self, source_language: str) -> None:
        if source_language not in ARGOS_SOURCE_CODES:
            raise ValueError("Idioma de origem não suportado pelo Argos neste app.")
        self.source_language = source_language

    @staticmethod
    def is_dependency_available() -> tuple[bool, str]:
        try:
            from argostranslate import package as _package  # noqa: F401
            from argostranslate import translate as _translate  # noqa: F401
        except Exception as exc:
            return False, str(argos_import_error(exc))
        return True, ""

    def translate(self, text: str, context: str = "") -> str:
        del context  # Argos has no dialogue-context parameter.
        if not text.strip():
            return ""
        try:
            from argostranslate import translate as argos_translate
        except Exception as exc:
            raise argos_import_error(exc) from exc

        source_code = ARGOS_SOURCE_CODES[self.source_language]
        try:
            translated = argos_translate.translate(text, source_code, ARGOS_TARGET_CODE)
        except Exception as exc:
            raise TranslationError(
                "A tradução local Argos falhou. Confira se os modelos necessários estão instalados. "
                f"Detalhe: {exc}"
            ) from exc
        if not isinstance(translated, str) or not translated.strip():
            raise TranslationError("O Argos Translate retornou uma resposta vazia.")
        return translated.strip()
