"""Вычистка ников и ID игроков из сырых сообщений перед записью в fixtures/.

В fixtures попадает только то, что нужно для разработки парсера: структура
сообщения, кейс, предмет, цена, редкость, время. Объекты пользователя,
ники, аватарки, steamid и ссылки на профили вырезаются целиком.
"""
from __future__ import annotations

import json
import re
from typing import Any

_STEAMID_RE = re.compile(r"\b7656119\d{10}\b")
_PROFILE_URL_RE = re.compile(r"https?://[^\s\"']*(steamcommunity|steamstatic|avatars?)[^\s\"']*", re.I)
_SIO_PREFIX_RE = re.compile(r"^(\d+(?:/[^,\[{]*,)?\d*)(.*)$", re.S)

PLACEHOLDER = "<scrubbed>"


class Scrubber:
    def __init__(self, cfg: dict):
        self.subs = [s.lower() for s in (cfg.get("scrub_keys") or []) + (cfg.get("scrub_extra") or [])]
        self.exact = {s.lower() for s in cfg.get("scrub_exact") or []}
        self.keep = {s.lower() for s in cfg.get("keep_keys") or []}

    def _bad_key(self, key: str) -> bool:
        k = key.lower()
        if k in self.keep:
            return False
        return k in self.exact or any(s in k for s in self.subs)

    def scrub_obj(self, obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: self.scrub_obj(v) for k, v in obj.items() if not self._bad_key(str(k))}
        if isinstance(obj, list):
            return [self.scrub_obj(v) for v in obj]
        if isinstance(obj, str):
            s = _STEAMID_RE.sub(PLACEHOLDER, obj)
            return _PROFILE_URL_RE.sub(PLACEHOLDER, s)
        return obj

    def scrub_text(self, text: str) -> str:
        """Чистит кадр: чистый JSON, socket.io-кадр с префиксом или JSON по строкам."""
        try:
            return json.dumps(self.scrub_obj(json.loads(text)), ensure_ascii=False, separators=(",", ":"))
        except ValueError:
            pass
        m = _SIO_PREFIX_RE.match(text)
        if m and m.group(2):
            try:
                body = json.loads(m.group(2))
                return m.group(1) + json.dumps(self.scrub_obj(body), ensure_ascii=False, separators=(",", ":"))
            except ValueError:
                pass
        if "\n" in text:
            lines = text.splitlines()
            out = []
            for line in lines:
                try:
                    out.append(json.dumps(self.scrub_obj(json.loads(line)), ensure_ascii=False, separators=(",", ":")))
                except ValueError:
                    out.append(self.scrub_obj(line))
            return "\n".join(out)
        # Не JSON (пинги и т.п.): только регулярки по тексту.
        return self.scrub_obj(text)
