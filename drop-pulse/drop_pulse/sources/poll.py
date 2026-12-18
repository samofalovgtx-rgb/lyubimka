"""HTTP-опрос публичного эндпоинта ленты. Не чаще раза в 2 секунды (жёсткий минимум)."""
from __future__ import annotations

import asyncio
import time
from typing import AsyncIterator

import httpx

from ..model import RawMessage
from .base import USER_AGENT, Backoff, ProtectionError, SourceError, log, looks_like_protection

HARD_MIN_INTERVAL = 2.0


class PollSource:
    def __init__(self, cfg: dict, transport: httpx.AsyncBaseTransport | None = None):
        s = cfg["source"]
        if not s.get("url"):
            raise SourceError("source.url не задан")
        self.url: str = s["url"]
        self.params: dict = dict(s.get("params") or {})
        self.headers: dict = {"User-Agent": USER_AGENT, "Accept": "application/json", **(s.get("headers") or {})}
        self.interval = max(float(s.get("interval", 3.0)), float(s.get("min_interval", HARD_MIN_INTERVAL)), HARD_MIN_INTERVAL)
        self.transport = transport
        self.requests = 0
        self.connected = False
        self.reconnects = 0
        self.last_message_at: float | None = None
        self._sleep = asyncio.sleep

    async def messages(self) -> AsyncIterator[RawMessage]:
        backoff = Backoff(start=self.interval, cap=120)
        async with httpx.AsyncClient(headers=self.headers, timeout=15, transport=self.transport,
                                     follow_redirects=True) as client:
            while True:
                started = time.monotonic()
                wait = self.interval
                try:
                    r = await client.get(self.url, params=self.params)
                    self.requests += 1
                    if r.status_code == 200:
                        self.connected = True
                        backoff.reset()
                        self.last_message_at = time.time()
                        yield RawMessage(self.last_message_at, r.text)
                    elif looks_like_protection(r.status_code, dict(r.headers), r.text):
                        raise ProtectionError(
                            f"Эндпоинт отвечает защитой (HTTP {r.status_code}). Обходить её программа не будет."
                        )
                    elif r.status_code in (429, 503):
                        ra = r.headers.get("retry-after")
                        wait = max(float(ra) if ra and ra.isdigit() else backoff.next(), self.interval)
                        log.warning("poll HTTP %s, жду %.0f c", r.status_code, wait)
                    else:
                        self.connected = False
                        wait = backoff.next()
                        log.warning("poll HTTP %s", r.status_code)
                except httpx.HTTPError as e:
                    self.connected = False
                    self.reconnects += 1
                    wait = backoff.next()
                    log.warning("poll error: %r", e)
                elapsed = time.monotonic() - started
                await self._sleep(max(wait - elapsed, HARD_MIN_INTERVAL - elapsed, 0))
