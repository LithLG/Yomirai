from __future__ import annotations

import hashlib
import sqlite3
import threading
from pathlib import Path

from core import config


class TranslationCache:
    def __init__(self, db_path: Path | None = None) -> None:
        if db_path is None:
            self.db_path = config.ensure_app_dir() / "history.db"
        else:
            self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS translations (
                    cache_key TEXT PRIMARY KEY,
                    original TEXT NOT NULL,
                    translated TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )"""
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=5)

    @staticmethod
    def make_key(text: str, source_language: str = "JA", provider: str = "deepl") -> str:
        value = f"{source_language}|PT-BR|{provider}|{text.strip()}"
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def get(
        self, text: str, source_language: str = "JA", provider: str = "deepl"
    ) -> str | None:
        key = self.make_key(text, source_language, provider)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT translated FROM translations WHERE cache_key = ?", (key,)
            ).fetchone()
        return row[0] if row else None

    def put(
        self,
        original: str,
        translated: str,
        source_language: str = "JA",
        provider: str = "deepl",
    ) -> None:
        if not original or not translated:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO translations(cache_key, original, translated) VALUES (?, ?, ?)",
                (self.make_key(original, source_language, provider), original, translated),
            )

    def clear(self) -> None:
        """Remove cached dialogue and translations from the local database."""
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("DELETE FROM translations")
