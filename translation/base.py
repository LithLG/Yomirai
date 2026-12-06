from __future__ import annotations

from typing import Protocol


class TranslationError(RuntimeError):
    """A user-facing, recoverable error from a translation adapter."""


class Translator(Protocol):
    def translate(self, text: str, context: str = "") -> str:
        """Translate the configured source language to Brazilian Portuguese."""
