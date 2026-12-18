"""WebSocket-адаптер: raw / socket.io / centrifugo, с переподключением.

Ничего не шлёт, кроме служебных сообщений протокола (handshake, ping/pong)
и подписки на публичный канал ленты из sites/<site>.yaml (source.on_open).
Без cookies, токенов и логина.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
from typing import AsyncIterator
from urllib.parse import urlsplit

import websockets
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from ..model import RawMessage
from .base import USER_AGENT, Backoff, ProtectionError, SourceError, frame_to_text, log, looks_like_protection


class _Reconnect(Exception):
    pass


def _origin(cfg: dict) -> str | None:
    s = cfg["source"]
    if s.get("origin"):
        return s["origin"]
    site = cfg.get("url")
    if site:
        u = urlsplit(site)
        return f"{u.scheme}://{u.netloc}"
    return None


def _as_text(m) -> str:
    return m if isinstance(m, str) else json.dumps(m, ensure_ascii=False, separators=(",", ":"))


class WSSource:
    def __init__(self, cfg: dict):
        s = cfg["source"]
        if not s.get("url"):
            raise SourceError("source.url не задан")
        self.url: str = s["url"]
        self.protocol: str = s.get("protocol", "raw")
        self.namespace: str = s.get("namespace", "/")
        self.headers: dict = dict(s.get("headers") or {})
        self.origin = _origin(cfg)
        self.on_open: list = list(s.get("on_open") or [])
        self.auto_reply: dict = {str(k): _as_text(v) for k, v in (s.get("auto_reply") or {}).items()}
        self.ping: dict | None = s.get("ping")
        self.idle_timeout: float = float(s.get("idle_timeout", 120))
        self.max_attempts_on_protection = 2
        # Статистика для дашборда и теста «держит соединение».
        self.connects = 0
        self.reconnects = 0
        self.connected = False
        self.last_message_at: float | None = None

    async def messages(self) -> AsyncIterator[RawMessage]:
        backoff = Backoff()
        protection_hits = 0
        while True:
            try:
                async with connect(
                    self.url,
                    origin=self.origin,
                    additional_headers=self.headers,
                    user_agent_header=USER_AGENT,
                    open_timeout=20,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=8 * 2**20,
                ) as ws:
                    self.connects += 1
                    self.connected = True
                    protection_hits = 0
                    log.info("ws connected %s", self.url)
                    async for msg in self._session(ws, backoff):
                        yield msg
            except InvalidStatus as e:
                r = e.response
                body = r.body.decode("utf-8", "replace") if r.body else ""
                if looks_like_protection(r.status_code, dict(r.headers), body):
                    protection_hits += 1
                    if protection_hits >= self.max_attempts_on_protection:
                        raise ProtectionError(
                            f"WebSocket отвечает защитой (HTTP {r.status_code}). Обходить её программа не будет."
                        ) from e
                log.warning("ws handshake HTTP %s", r.status_code)
                if r.status_code == 429:
                    backoff.cur = max(backoff.cur, 30)
            except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException, _Reconnect) as e:
                log.warning("ws dropped: %r", e)
            self.connected = False
            self.reconnects += 1
            await asyncio.sleep(backoff.next() + random.random())

    async def _session(self, ws, backoff: Backoff) -> AsyncIterator[RawMessage]:
        ping_task = None
        sio = self.protocol == "socketio"
        eio3 = "EIO=3" in self.url
        ns = "" if self.namespace in ("", "/") else self.namespace + ","
        try:
            if not sio:
                await self._send_on_open(ws)
                if self.ping:
                    ping_task = asyncio.create_task(self._pinger(ws, float(self.ping["interval"]), _as_text(self.ping["message"])))
            while True:
                try:
                    frame = await asyncio.wait_for(ws.recv(), timeout=self.idle_timeout)
                except asyncio.TimeoutError:
                    raise _Reconnect(f"тишина дольше {self.idle_timeout:.0f} c")
                text = frame_to_text(frame)
                now = time.time()
                self.last_message_at = now
                if sio:
                    if text.startswith("0"):  # Engine.IO open
                        try:
                            info = json.loads(text[1:] or "{}")
                        except ValueError:
                            info = {}
                        if not (eio3 and not ns):
                            await ws.send("40" + ns)
                        if eio3:
                            iv = float(info.get("pingInterval", 25000)) / 1000
                            ping_task = asyncio.create_task(self._pinger(ws, iv, "2"))
                        continue
                    if text == "2":
                        await ws.send("3")
                        continue
                    if text == "3":
                        continue
                    if text.startswith("40"):  # namespace connected
                        backoff.reset()
                        await self._send_on_open(ws)
                        continue
                    if text.startswith("41"):
                        raise _Reconnect("сервер закрыл namespace")
                    if text.startswith("44"):
                        raise ProtectionError(f"socket.io отказал в подключении: {text[:200]}")
                    if text == "1":
                        raise _Reconnect("engine.io close")
                else:
                    backoff.reset()
                if text in self.auto_reply:
                    await ws.send(self.auto_reply[text])
                    continue
                yield RawMessage(now, text)
        finally:
            if ping_task:
                ping_task.cancel()

    async def _send_on_open(self, ws) -> None:
        for m in self.on_open:
            await ws.send(_as_text(m))

    @staticmethod
    async def _pinger(ws, interval: float, message: str) -> None:
        try:
            while True:
                await asyncio.sleep(interval)
                await ws.send(message)
        except (asyncio.CancelledError, websockets.exceptions.WebSocketException):
            pass
