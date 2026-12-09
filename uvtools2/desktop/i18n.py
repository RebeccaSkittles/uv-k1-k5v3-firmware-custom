"""Locale loading for the desktop port (same keys as the web UVTools2)."""

from __future__ import annotations

import json
import re
from pathlib import Path

LOCALE_DIR = Path(__file__).resolve().parent / "locales"

LANGUAGES = [
    ("en", "English"),
    ("fr", "Français"),
    ("it", "Italiano"),
    ("es", "Español"),
    ("de", "Deutsch"),
    ("pt", "Português"),
    ("ru", "Русский"),
    ("pl", "Polski"),
    ("zh", "中文"),
    ("nl", "Nederlands"),
]

LANGUAGE_NAMES = dict(LANGUAGES)
_HTML_RE = re.compile(r"<[^>]+>")


class I18n:
    def __init__(self, language: str = "en"):
        self._dict: dict[str, str] = {}
        self._fallback: dict[str, str] = {}
        self.language = "en"
        self.set_language(language)

    @staticmethod
    def _load(code: str) -> dict[str, str]:
        path = LOCALE_DIR / f"{code}.json"
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return {str(k): str(v) for k, v in data.items()}

    def set_language(self, code: str) -> None:
        if code not in LANGUAGE_NAMES:
            code = "en"
        if not self._fallback:
            self._fallback = self._load("en")
        dictionary = self._load(code)
        self.language = code
        self._dict = {**self._fallback, **dictionary}

    def t(self, key: str, *args) -> str:
        text = self._dict.get(key, key)
        for index, value in enumerate(args):
            text = text.replace("{%d}" % index, str(value))
        return text

    def plain(self, key: str, *args) -> str:
        """Translation with the tiny HTML markup used by the web info boxes."""
        return _HTML_RE.sub("", self.t(key, *args))
