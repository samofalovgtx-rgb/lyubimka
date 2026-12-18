"""Общее для адаптеров источника."""
from __future__ import annotations

import base64
import logging

log = logging.getLogger("drop_pulse.source")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 drop-pulse/0.1 (read-only)"
)


class SourceError(Exception):
    """Источник недоступен, и повторы не помогут."""


class ProtectionError(SourceError):
    """Сайт отвечает защитой (Cloudflare, капча, требование логина).

    Обходить её программа не будет: адаптер останавливается и сообщает пользователю.
    """


def looks_like_protection(status: int, headers: dict, body: str = "") -> bool:
    h = {k.lower(): str(v).lower() for k, v in (headers or {}).items()}
    b = (body or "")[:4000].lower()
    if h.get("cf-mitigated") == "challenge":
        return True
    if status in (403, 503) and ("cloudflare" in h.get("server", "") or "cf-ray" in h):
        if any(s in b for s in ("challenge", "cf-chl", "just a moment", "captcha", "turnstile")):
            return True
    return status in (401,) or ("captcha" in b and status >= 400)


def frame_to_text(frame: str | bytes) -> str:
    if isinstance(frame, str):
        return frame
    try:
        return frame.decode("utf-8")
    except UnicodeDecodeError:
        return "b64:" + base64.b64encode(frame).decode()


class Backoff:
    def __init__(self, start: float = 1.0, cap: float = 60.0):
        self.start, self.cap, self.cur = start, cap, start

    def next(self) -> float:
        v = self.cur
        self.cur = min(self.cur * 2, self.cap)
        return v

    def reset(self) -> None:
        self.cur = self.start
