from __future__ import annotations

from typing import Protocol
from PIL import Image


class OCREngine(Protocol):
    def read(self, image: Image.Image) -> str:
        """Return recognized text from an image crop."""
