"""User-facing strings live in ``locales/<lang>.json``; the code only knows the keys."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
DEFAULT_LANG = "ru"


@lru_cache(maxsize=8)
def _load(lang: str) -> dict[str, Any]:
    path = LOCALES_DIR / f"{lang}.json"
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"locale {lang} is not an object")
    return data


def available_languages() -> list[str]:
    return sorted(p.stem for p in LOCALES_DIR.glob("*.json"))


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:   # a missing parameter must never crash a message
        return "{" + key + "}"


class Translator:
    """Formats strings of one language. Parameters are inserted as given: escape them first."""

    def __init__(self, lang: str = DEFAULT_LANG):
        self.lang = lang if (LOCALES_DIR / f"{lang}.json").exists() else DEFAULT_LANG
        self._strings = _load(self.lang)
        self._fallback = _load(DEFAULT_LANG)

    def has(self, key: str) -> bool:
        return key in self._strings or key in self._fallback

    def raw(self, key: str) -> Any:
        if key in self._strings:
            return self._strings[key]
        return self._fallback.get(key, key)

    def t(self, key: str, **params: Any) -> str:
        template = self.raw(key)
        if isinstance(template, list):
            template = "\n".join(str(line) for line in template)
        template = str(template)
        if not params:
            return template
        try:
            return template.format_map(_SafeDict(params))
        except (ValueError, IndexError):
            return template

    def plural(self, key: str, number: int) -> str:
        """Pick a plural form for Russian/Ukrainian: forms are [one, few, many]."""
        forms = self.raw(key)
        if not isinstance(forms, list) or len(forms) < 3:
            return str(forms)
        n = abs(int(number))
        if n % 10 == 1 and n % 100 != 11:
            return str(forms[0])
        if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
            return str(forms[1])
        return str(forms[2])

    def count(self, key: str, number: int) -> str:
        return f"{number} {self.plural(key, number)}"
