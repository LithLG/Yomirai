from __future__ import annotations

import threading

from PIL import Image


class RapidOCREngine:
    """Lazy RapidOCR adapter for English and Japanese recognition."""

    def __init__(self, language: str = "EN") -> None:
        if language not in ("EN", "JA"):
            raise ValueError("Idioma do OCR RapidOCR não suportado.")
        self.language = language
        self._engine = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        if self._engine is not None:
            return
        with self._lock:
            if self._engine is not None:
                return
            try:
                if self.language == "JA":
                    from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR
                else:
                    from rapidocr import RapidOCR
            except ImportError as exc:
                language_name = "japonês" if self.language == "JA" else "inglês"
                raise RuntimeError(
                    f"OCR RapidOCR em {language_name} não está instalado. Execute: "
                    "pip install -r requirements-ocr.txt"
                ) from exc
            if self.language == "JA":
                self._engine = RapidOCR(
                    params={
                        "Rec.engine_type": EngineType.ONNXRUNTIME,
                        "Rec.lang_type": "japan",
                        "Rec.model_type": ModelType.MOBILE,
                        "Rec.ocr_version": OCRVersion.PPOCRV4,
                    }
                )
            else:
                self._engine = RapidOCR()

    def read(self, image: Image.Image) -> str:
        self._load()
        result = self._engine(image.convert("RGB"))
        lines = getattr(result, "txts", None) or ()
        return " ".join(line.strip() for line in lines if line and line.strip())
