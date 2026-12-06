from __future__ import annotations

from collections import deque


class DialogueContext:
    """Small rolling context window to improve consistency between dialogue lines."""

    def __init__(self, max_items: int = 4) -> None:
        self._items: deque[tuple[str, str]] = deque(maxlen=max_items)

    def add(self, original: str, translated: str) -> None:
        if original and translated:
            self._items.append((original.strip(), translated.strip()))

    def render(self, source_language: str = "JA") -> str:
        if not self._items:
            return ""
        source_name = {"JA": "Japanese", "EN": "English"}.get(
            source_language, "Japanese"
        )
        lines = ["Recent visual-novel dialogue for context:"]
        for original, translated in self._items:
            lines.append(f"{source_name}: {original}\nPortuguese: {translated}")
        return "\n\n".join(lines)
