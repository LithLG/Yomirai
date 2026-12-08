from PIL import Image

from core import pipeline as pipeline_module
from core.config import GlossaryEntry
from core.pipeline import ProcessingTask, TranslationPipeline
from translation.deepl_provider import TranslationError


class FakeOCR:
    def __init__(self, result: str | Exception) -> None:
        self.result = result
        self.images: list[Image.Image] = []

    def read(self, image: Image.Image) -> str:
        self.images.append(image)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeTranslator:
    def __init__(self, result: str | Exception = "Olá") -> None:
        self.result = result
        self.calls: list[tuple[str, str]] = []
        self.source_language = "JA"

    def set_source_language(self, source_language: str) -> None:
        self.source_language = source_language

    def translate(self, text: str, context: str = "") -> str:
        self.calls.append((text, context))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeCache:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = values or {}
        self.lookups: list[str] = []
        self.writes: list[tuple[str, str]] = []
        self.providers: list[str] = []

    def get(self, text: str, source_language: str = "JA", provider: str = "deepl") -> str | None:
        self.lookups.append(text)
        self.providers.append(provider)
        return self.values.get(text if source_language == "JA" else f"{source_language}:{text}")

    def put(
        self, original: str, translated: str, source_language: str = "JA", provider: str = "deepl"
    ) -> None:
        self.writes.append((original, translated))
        self.providers.append(provider)
        key = original if source_language == "JA" else f"{source_language}:{original}"
        self.values[key] = translated


def make_pipeline(monkeypatch, ocr: FakeOCR, translator: FakeTranslator, cache: FakeCache):
    monkeypatch.setattr(pipeline_module, "RapidOCREngine", lambda language="EN": ocr)
    monkeypatch.setattr(
        pipeline_module, "DeepLTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "ArgosTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "AzureTranslator",
        lambda source_language="JA", resource_region="": translator,
    )
    monkeypatch.setattr(pipeline_module, "TranslationCache", lambda: cache)
    return TranslationPipeline()


class FailingPipeline:
    def process(self, image: Image.Image) -> tuple[str, str, str]:
        raise RuntimeError("cache indisponível")

    def translate_text(
        self, text: str, *, context_id: str | None = None
    ) -> tuple[str, str, str]:
        del context_id
        raise RuntimeError("cache indisponível")


def test_processing_task_emits_completion_after_unexpected_failure() -> None:
    task = ProcessingTask(FailingPipeline(), Image.new("RGB", (2, 2)))
    results: list[tuple[str, str, str]] = []
    task.signals.finished.connect(lambda *values: results.append(values))

    task.run()

    assert results == [("", "", "Falha no processamento: cache indisponível")]


def test_processing_task_emits_metadata_signal_for_gui_thread_slot() -> None:
    task = ProcessingTask(
        FailingPipeline(), Image.new("RGB", (2, 2)),
        action="translate_text", text="fala", box_id="box-1", digest="frame-1",
    )
    results = []
    task.signals.completed.connect(lambda *values: results.append(values))

    task.run()

    assert results == [(
        "translate_text", "box-1", "frame-1", "fala", "", "",
        "Falha no processamento: cache indisponível",
    )]


def test_pipeline_normalizes_ocr_text_translates_and_updates_cache(monkeypatch) -> None:
    ocr = FakeOCR(" こんにちは　 世界\n")
    translator = FakeTranslator("Olá, mundo")
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert pipeline.translation_provider == "argos"
    assert result == ("こんにちは 世界", "Olá, mundo", "")
    assert cache.lookups == ["こんにちは 世界"]
    assert translator.calls == [("こんにちは 世界", "")]
    assert cache.writes == [("こんにちは 世界", "Olá, mundo")]
    assert cache.providers == ["argos", "argos"]
    assert "Portuguese: Olá, mundo" in pipeline.context.render()


def test_pipeline_uses_selected_deepl_provider_namespace(monkeypatch) -> None:
    translator = FakeTranslator("Olá pelo DeepL")
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, FakeOCR("こんにちは"), translator, cache)
    pipeline.set_translation_provider("deepl")

    result = pipeline.translate_text("こんにちは")

    assert result == ("こんにちは", "Olá pelo DeepL", "")
    assert pipeline.translator is pipeline.deepl_translator
    assert cache.providers == ["deepl", "deepl"]


def test_pipeline_uses_selected_azure_provider_namespace(monkeypatch) -> None:
    translator = FakeTranslator("Olá pelo Azure")
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, FakeOCR("こんにちは"), translator, cache)
    pipeline.set_translation_provider("azure")

    result = pipeline.translate_text("こんにちは")

    assert result == ("こんにちは", "Olá pelo Azure", "")
    assert pipeline.translator is pipeline.azure_translator
    assert cache.providers == ["azure", "azure"]


def test_pipeline_cache_hit_skips_translation_and_adds_context(monkeypatch) -> None:
    ocr = FakeOCR("こんにちは")
    translator = FakeTranslator()
    cache = FakeCache({"こんにちは": "Olá"})
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert result == ("こんにちは", "Olá", "")
    assert translator.calls == []
    assert cache.writes == []
    assert "Japanese: こんにちは" in pipeline.context.render()


def test_custom_glossary_replacements_are_applied_after_provider_and_cache(monkeypatch) -> None:
    translator = FakeTranslator("The Organization arrived")
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, FakeOCR("組織が来た"), translator, cache)
    pipeline.set_glossary_entries([
        GlossaryEntry("The Organization", "The Order"),
        GlossaryEntry("Order", "Syndicate"),
    ])

    first = pipeline.translate_text("組織が来た")
    second = pipeline.translate_text("組織が来た")
    pipeline.set_glossary_entries([GlossaryEntry("The Organization", "The Society")])
    edited_rule = pipeline.translate_text("組織が来た")

    assert first == ("組織が来た", "The Order arrived", "")
    assert second == first
    assert edited_rule == ("組織が来た", "The Society arrived", "")
    assert cache.writes == [("組織が来た", "The Organization arrived")]
    assert translator.calls == [("組織が来た", "")]
    assert cache.writes == [("組織が来た", "The Organization arrived")]


def test_pipeline_context_is_isolated_per_caption_box(monkeypatch) -> None:
    translator = FakeTranslator("Olá")
    pipeline = make_pipeline(monkeypatch, FakeOCR("ignored"), translator, FakeCache())
    pipeline.set_translation_provider("deepl")

    pipeline.translate_text("fala da caixa A", context_id="box-a")
    pipeline.translate_text("fala da caixa B", context_id="box-b")
    pipeline.translate_text("continuação A", context_id="box-a")

    assert translator.calls[0] == ("fala da caixa A", "")
    assert translator.calls[1] == ("fala da caixa B", "")
    assert "Japanese: fala da caixa A" in translator.calls[2][1]
    assert "fala da caixa B" not in translator.calls[2][1]
    pipeline.clear_context("box-a")
    assert pipeline._context_for("box-a").render() == ""


def test_pipeline_reports_ocr_exception_without_cache_access(monkeypatch) -> None:
    ocr = FakeOCR(RuntimeError("modelo indisponível"))
    translator = FakeTranslator()
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert result == ("", "", "Falha no OCR: modelo indisponível")
    assert cache.lookups == []
    assert translator.calls == []


def test_pipeline_ignores_too_short_ocr_text(monkeypatch) -> None:
    ocr = FakeOCR("あ")
    translator = FakeTranslator()
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert result == ("", "", "Nenhum diálogo detectado nesta região.")
    assert cache.lookups == []
    assert translator.calls == []


def test_pipeline_returns_translation_error_without_caching(monkeypatch) -> None:
    ocr = FakeOCR("こんにちは")
    translator = FakeTranslator(TranslationError("limite da API"))
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert result == ("こんにちは", "", "limite da API")
    assert cache.writes == []
    assert "Japanese: こんにちは" not in pipeline.context.render()


def test_pipeline_can_confirm_ocr_before_translating(monkeypatch) -> None:
    ocr = FakeOCR("The phone is silent.")
    translator = FakeTranslator("O telefone está em silêncio.")
    cache = FakeCache()
    pipeline = make_pipeline(monkeypatch, ocr, translator, cache)

    original, error = pipeline.recognize(Image.new("RGB", (4, 4)))
    assert (original, error) == ("The phone is silent.", "")
    assert translator.calls == []
    assert cache.lookups == []

    result = pipeline.translate_text(original)

    assert result == ("The phone is silent.", "O telefone está em silêncio.", "")
    assert translator.calls == [("The phone is silent.", "")]


def test_english_pipeline_uses_english_ocr_translation_and_context(monkeypatch) -> None:
    ocr = FakeOCR("  There's no sound from the phone.\n Only silence. ")
    translator = FakeTranslator("Não há som vindo do telefone. Apenas silêncio.")
    cache = FakeCache()
    monkeypatch.setattr(pipeline_module, "RapidOCREngine", lambda: ocr)
    monkeypatch.setattr(
        pipeline_module, "DeepLTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "ArgosTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "AzureTranslator",
        lambda source_language="JA", resource_region="": translator,
    )
    monkeypatch.setattr(pipeline_module, "TranslationCache", lambda: cache)

    pipeline = TranslationPipeline(source_language="EN")
    result = pipeline.process(Image.new("RGB", (4, 4)))

    assert result == (
        "There's no sound from the phone. Only silence.",
        "Não há som vindo do telefone. Apenas silêncio.",
        "",
    )
    assert pipeline.source_language == "EN"
    assert translator.source_language == "EN"
    assert cache.lookups == ["There's no sound from the phone. Only silence."]
    assert cache.writes == [
        ("There's no sound from the phone. Only silence.", "Não há som vindo do telefone. Apenas silêncio.")
    ]
    assert "English: There's no sound from the phone." in pipeline.context.render("EN")


def test_pipeline_uses_rapidocr_for_japanese_and_english(monkeypatch) -> None:
    japanese_rapid = FakeOCR("texto Rapid")
    english_rapid = FakeOCR("English text")
    translator = FakeTranslator()
    cache = FakeCache()

    def rapid_engine(language="EN"):
        return japanese_rapid if language == "JA" else english_rapid

    monkeypatch.setattr(pipeline_module, "RapidOCREngine", rapid_engine)
    monkeypatch.setattr(
        pipeline_module, "DeepLTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "ArgosTranslator", lambda source_language="JA": translator
    )
    monkeypatch.setattr(
        pipeline_module, "AzureTranslator",
        lambda source_language="JA", resource_region="": translator,
    )
    monkeypatch.setattr(pipeline_module, "TranslationCache", lambda: cache)

    pipeline = TranslationPipeline()
    assert pipeline.ocr is japanese_rapid
    assert pipeline.recognize(Image.new("RGB", (4, 4)))[0] == "texto Rapid"

    pipeline.set_source_language("EN")
    assert pipeline.ocr is english_rapid
    assert pipeline.recognize(Image.new("RGB", (4, 4)))[0] == "English text"

    pipeline.set_source_language("JA")
    assert pipeline.ocr is japanese_rapid
