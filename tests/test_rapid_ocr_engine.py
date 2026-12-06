from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

from PIL import Image

from ocr.rapid_ocr_engine import RapidOCREngine


def test_rapid_ocr_engine_loads_lazily_and_joins_detected_lines(monkeypatch) -> None:
    calls: list[Image.Image] = []

    class FakeRapidOCR:
        def __call__(self, image: Image.Image):
            calls.append(image)
            return SimpleNamespace(txts=("There's no sound", "Only silence."))

    monkeypatch.setitem(
        sys.modules,
        "rapidocr",
        ModuleType("rapidocr"),
    )
    sys.modules["rapidocr"].RapidOCR = FakeRapidOCR
    engine = RapidOCREngine()

    assert engine._engine is None
    result = engine.read(Image.new("RGBA", (20, 10)))

    assert result == "There's no sound Only silence."
    assert calls[0].mode == "RGB"
    assert engine._engine is not None


def test_rapid_ocr_engine_returns_empty_for_no_detected_lines(monkeypatch) -> None:
    fake_module = ModuleType("rapidocr")
    fake_module.RapidOCR = lambda: lambda _image: SimpleNamespace(txts=None)
    monkeypatch.setitem(sys.modules, "rapidocr", fake_module)

    assert RapidOCREngine().read(Image.new("RGB", (20, 10))) == ""


def test_japanese_rapid_ocr_uses_japan_recognition_model(monkeypatch) -> None:
    calls = []
    fake_module = ModuleType("rapidocr")
    fake_module.EngineType = SimpleNamespace(ONNXRUNTIME="onnxruntime")
    fake_module.ModelType = SimpleNamespace(MOBILE="mobile")
    fake_module.OCRVersion = SimpleNamespace(PPOCRV4="PP-OCRv4")

    class FakeRapidOCR:
        def __init__(self, *, params):
            calls.append(params)

        def __call__(self, _image):
            return SimpleNamespace(txts=("日本語のテスト",))

    fake_module.RapidOCR = FakeRapidOCR
    monkeypatch.setitem(sys.modules, "rapidocr", fake_module)

    result = RapidOCREngine(language="JA").read(Image.new("RGB", (40, 20)))

    assert result == "日本語のテスト"
    assert calls == [{
        "Rec.engine_type": "onnxruntime",
        "Rec.lang_type": "japan",
        "Rec.model_type": "mobile",
        "Rec.ocr_version": "PP-OCRv4",
    }]


def test_rapid_ocr_rejects_unsupported_language() -> None:
    import pytest

    with pytest.raises(ValueError, match="Idioma do OCR RapidOCR"):
        RapidOCREngine(language="FR")
