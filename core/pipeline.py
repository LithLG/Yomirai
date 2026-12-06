from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal
from PIL import Image

from core.cache import TranslationCache
from core.context_manager import DialogueContext
from ocr.rapid_ocr_engine import RapidOCREngine
from translation.argos_provider import ArgosTranslator
from translation.base import TranslationError
from translation.deepl_provider import DeepLTranslator
from translation.azure_provider import AzureTranslator


class TranslationPipeline:
    def __init__(
        self,
        source_language: str = "JA",
        translation_provider: str = "argos",
        azure_translator_region: str = "",
    ) -> None:
        self.deepl_translator = DeepLTranslator(source_language=source_language)
        self.argos_translator = ArgosTranslator(source_language=source_language)
        self.azure_translator = AzureTranslator(
            source_language=source_language,
            resource_region=azure_translator_region,
        )
        self.translation_provider = "argos"
        self.translator = self.argos_translator
        self.cache = TranslationCache()
        self._contexts: dict[str | None, DialogueContext] = {}
        self.source_language = ""
        self.ocr = None
        self.set_source_language(source_language)
        self.set_translation_provider(translation_provider)

    def set_source_language(self, source_language: str) -> None:
        if source_language not in ("JA", "EN"):
            raise ValueError("Idioma de origem não suportado.")
        if source_language == self.source_language:
            return
        self.source_language = source_language
        self.ocr = self._make_ocr_engine()
        self.deepl_translator.set_source_language(source_language)
        self.argos_translator.set_source_language(source_language)
        self.azure_translator.set_source_language(source_language)
        self._contexts.clear()

    def _make_ocr_engine(self):
        if self.source_language == "EN":
            return RapidOCREngine()
        return RapidOCREngine(language="JA")

    def set_translation_provider(self, provider: str) -> None:
        translators = {
            "argos": self.argos_translator,
            "deepl": self.deepl_translator,
            "azure": self.azure_translator,
        }
        if provider not in translators:
            raise ValueError("Provedor de tradução não suportado.")
        self.translation_provider = provider
        self.translator = translators[provider]
        self._contexts.clear()

    @property
    def context(self) -> DialogueContext:
        """Backward-compatible view of the non-boxed pipeline context."""
        return self._context_for(None)

    def _context_for(self, context_id: str | None) -> DialogueContext:
        context = self._contexts.get(context_id)
        if context is None:
            context = DialogueContext(max_items=4)
            self._contexts[context_id] = context
        return context

    def clear_context(self, context_id: str | None = None) -> None:
        if context_id is None:
            self._contexts.clear()
        else:
            self._contexts.pop(context_id, None)

    @staticmethod
    def _clean_text(text: str) -> str:
        return " ".join((text or "").replace("\u3000", " ").split()).strip()

    def process(self, image: Image.Image) -> tuple[str, str, str]:
        try:
            original = self._clean_text(self.ocr.read(image))
        except Exception as exc:
            return "", "", f"Falha no OCR: {exc}"

        if len(original) < 2:
            return "", "", "Nenhum diálogo detectado nesta região."

        return self.translate_text(original)

    def recognize(self, image: Image.Image) -> tuple[str, str]:
        try:
            original = self._clean_text(self.ocr.read(image))
        except Exception as exc:
            return "", f"Falha no OCR: {exc}"
        if len(original) < 2:
            return "", "Nenhum diálogo detectado nesta região."
        return original, ""

    def translate_text(
        self, original: str, *, context_id: str | None = None
    ) -> tuple[str, str, str]:
        context = self._context_for(context_id)
        cached = self.cache.get(
            original,
            source_language=self.source_language,
            provider=self.translation_provider,
        )
        if cached:
            context.add(original, cached)
            return original, cached, ""

        try:
            translated = self.translator.translate(
                original, context=context.render(self.source_language)
            )
            self.cache.put(
                original,
                translated,
                source_language=self.source_language,
                provider=self.translation_provider,
            )
            context.add(original, translated)
            return original, translated, ""
        except TranslationError as exc:
            return original, "", str(exc)
        except Exception as exc:
            return original, "", f"Falha na tradução: {exc}"


class TaskSignals(QObject):
    finished = Signal(str, str, str)
    completed = Signal(str, str, str, str, str, str, str)


class ProcessingTask(QRunnable):
    def __init__(
        self,
        pipeline: TranslationPipeline,
        image: Image.Image,
        action: str = "process",
        text: str = "",
        box_id: str = "",
        digest: str = "",
    ) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.image = image.copy()
        self.action = action
        self.text = text
        self.box_id = box_id
        self.digest = digest
        self.signals = TaskSignals()

    def run(self) -> None:
        try:
            if self.action == "recognize":
                original, error = self.pipeline.recognize(self.image)
                translated = ""
            elif self.action == "translate_text":
                original, translated, error = self.pipeline.translate_text(
                    self.text, context_id=self.box_id or None
                )
            else:
                original, translated, error = self.pipeline.process(self.image)
        except Exception as exc:
            # Always signal completion so the UI can clear in-flight state.
            original, translated, error = "", "", f"Falha no processamento: {exc}"
        self.signals.finished.emit(original, translated, error)
        self.signals.completed.emit(
            self.action, self.box_id, self.digest, self.text,
            original, translated, error,
        )
