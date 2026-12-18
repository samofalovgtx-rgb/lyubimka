"""DOM-режим: Playwright открывает страницу в видимом окне и читает блок ленты.

Как работает:
- профиль браузера хранится в data/browser/<site>: заход на сайт как у обычного
  посетителя, проверку сайт проводит один раз;
- в страницу ставится наблюдатель (dom_observer.js). Если в yaml не заданы
  селекторы, он сам находит блок, куда добавляются новые дропы, и вынимает из
  карточек предмет, цену, кейс и редкость. Ники и аватарки не читаются;
- если сайт показывает проверку («Just a moment», «Один момент», ServicePipe),
  программа её НЕ проходит: она ждёт, пока пройдёт человек в открытом окне.
  В headless-режиме проходить некому, поэтому сразу остановка;
- если сайт отвечает «Forbidden», остановка (ProtectionError).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import AsyncIterator

from ..model import RawMessage
from .base import Backoff, ProtectionError, SourceError, log

OBSERVER_JS = (Path(__file__).with_name("dom_observer.js")).read_text(encoding="utf-8")

CHECK_TITLES = ("just a moment", "один момент", "attention required", "проверка", "checking your browser",
                "ddos-guard", "please wait")
CHECK_MARKERS = ("challenges.cloudflare.com", "js-challenge-loader", "servicepipe.tech", "cf-turnstile",
                 "id_captcha_frame_div", "g-recaptcha", "hcaptcha")
BLOCK_MARKERS = ("forbidden", "access denied", "доступ запрещ")


def page_state(title: str, html: str, body: str) -> str:
    """ok | check | blocked — по заголовку и разметке страницы."""
    t, h, b = title.lower(), html[:200_000].lower(), body[:3000].lower()
    if any(m in b for m in BLOCK_MARKERS) and ("bot" in b or "бот" in b or len(b) < 1500):
        return "blocked"
    if any(m in t for m in CHECK_TITLES) or any(m in h for m in CHECK_MARKERS):
        # Счётчики Cloudflare на обычной странице тоже упоминают challenges.*: проверяем, что контента мало.
        if len(b) < 2500 or any(m in t for m in CHECK_TITLES):
            return "check"
    return "ok"


def _proxy() -> dict | None:
    p = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return {"server": p, "bypass": "localhost,127.0.0.1"} if p else None


class DOMSource:
    def __init__(self, cfg: dict, notify=None):
        s = cfg["source"]
        self.name = cfg["name"]
        self.url = s.get("url") or cfg.get("url")
        if not self.url:
            raise SourceError("для dom нужен source.url")
        self.js_cfg = {
            "container": s.get("container"),
            "item": s.get("item"),
            "fields": dict(s.get("fields") or {}),
            "default_kind": s.get("default_kind", "other"),
            "min_adds": int(s.get("min_adds", 3)),
            "debounce_ms": int(s.get("debounce_ms", 300)),
            "status_ms": int(s.get("status_ms", 30000)),
        }
        self.headless = bool(s.get("headless", False))
        # Какой браузер открыть. По умолчанию в Windows — Microsoft Edge (есть в каждой Windows 10/11),
        # затем Google Chrome, затем Chromium от Playwright. "chromium" — только Chromium от Playwright.
        self.channel = s.get("channel")
        self.executable_path = s.get("executable_path")
        self.profile_dir = Path(s.get("profile_dir") or Path("data") / "browser" / self.name)
        self.check_wait = float(s.get("check_wait", 600))
        self.search_timeout = float(s.get("search_timeout", 300))
        self.idle_timeout = float(s.get("idle_timeout", 300))
        self.reload_every = float(s.get("reload_every", 3 * 3600))
        self.notify = notify or (lambda msg: log.warning("%s: %s", self.name, msg))
        self.connected = False
        self.reconnects = 0
        self.last_message_at: float | None = None
        self.page_ws_urls: list[str] = []
        self.status: dict = {}
        self.browser_used: str | None = None

    def channels(self) -> list[str | None]:
        if self.executable_path or self.channel == "chromium":
            return [None]
        if self.channel:
            return [self.channel]
        if sys.platform == "win32":
            return ["msedge", "chrome", None]
        return [None]

    async def _launch(self, p, kw: dict):
        errors = []
        for ch in self.channels():
            try:
                ctx = await p.chromium.launch_persistent_context(str(self.profile_dir), **({**kw, "channel": ch} if ch else kw))
                self.browser_used = ch or "chromium"
                return ctx
            except Exception as e:  # noqa: BLE001 — пробуем следующий браузер
                errors.append(f"{ch or 'chromium'}: {str(e).splitlines()[0]}")
        raise SourceError("не удалось открыть браузер (" + "; ".join(errors) + "). "
                          "Нужен Microsoft Edge или Google Chrome, либо: python -m playwright install chromium")

    def _init_script(self) -> str:
        return OBSERVER_JS.replace("__CFG__", json.dumps(self.js_cfg, ensure_ascii=False))

    async def _wait_check(self, page) -> None:
        deadline = time.monotonic() + self.check_wait
        told = False
        while True:
            try:
                state = page_state(await page.title(), await page.content(), await page.inner_text("body"))
            except Exception:  # noqa: BLE001 — страница перезагружается во время проверки
                state = "check"
            if state == "ok":
                if told:
                    self.notify("проверка пройдена, читаю ленту")
                return
            if state == "blocked":
                raise ProtectionError("сайт ответил Forbidden/Access denied — программа это не обходит")
            if self.headless:
                raise ProtectionError("сайт показывает проверку, а в headless-режиме пройти её некому. "
                                      "Запустите с source.headless: false и пройдите проверку в окне.")
            if not told:
                self.notify("сайт показывает проверку. Пройдите её сами в открытом окне браузера — "
                            "программа её не проходит за вас. Жду…")
                told = True
            if time.monotonic() > deadline:
                raise ProtectionError(f"проверка не пройдена за {self.check_wait:.0f} с")
            await asyncio.sleep(3)

    async def messages(self) -> AsyncIterator[RawMessage]:
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:  # pragma: no cover
            raise SourceError("DOM-режим требует: pip install playwright && python -m playwright install chromium") from e
        q: asyncio.Queue[str] = asyncio.Queue()
        backoff = Backoff(start=5, cap=120)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as p:
            kw: dict = {"headless": self.headless, "locale": "ru-RU", "viewport": {"width": 1440, "height": 900}}
            if self.executable_path:
                kw["executable_path"] = self.executable_path
            if _proxy():
                kw["proxy"] = _proxy()
            ctx = await self._launch(p, kw)
            try:
                await ctx.expose_binding("__dp_emit", lambda _src, s: q.put_nowait(s))
                await ctx.add_init_script(self._init_script())
                hooked: set[int] = set()
                while True:
                    page = ctx.pages[0] if ctx.pages else await ctx.new_page()
                    if id(page) not in hooked:
                        hooked.add(id(page))
                        page.on("websocket", lambda ws: self.page_ws_urls.append(ws.url.split("?")[0]))
                    try:
                        await page.goto(self.url, wait_until="domcontentloaded", timeout=90_000)
                        await self._wait_check(page)
                        self.connected = True
                        opened = last_drop = time.monotonic()
                        while True:
                            try:
                                text = await asyncio.wait_for(q.get(), timeout=10)
                            except asyncio.TimeoutError:
                                text = None
                            now_m = time.monotonic()
                            if text is not None:
                                self.last_message_at = time.time()
                                if '"event": "dom-status"' in text or '"event":"dom-status"' in text:
                                    self.status = json.loads(text).get("data", {})
                                    if self.status.get("state") == "locked":
                                        backoff.reset()
                                        self.notify(f"лента найдена: {self.status.get('selector')}")
                                else:
                                    last_drop = now_m
                                yield RawMessage(self.last_message_at, text)
                            if page.is_closed():
                                raise SourceError("окно закрыто")
                            locked = self.status.get("state") in ("locked", "watching")
                            if not locked and now_m - opened > self.search_timeout:
                                raise SourceError("блок ленты не найден — задайте source.container в yaml")
                            if locked and now_m - last_drop > self.idle_timeout:
                                raise SourceError(f"нет новых дропов {self.idle_timeout:.0f} с — перезагружаю")
                            if now_m - opened > self.reload_every:
                                raise SourceError("плановая перезагрузка")
                    except ProtectionError:
                        raise
                    except Exception as e:  # noqa: BLE001 — переоткрываем страницу
                        self.notify(f"{e}")
                        self.connected = False
                        self.reconnects += 1
                        self.status = {}
                        await asyncio.sleep(backoff.next())
                        try:
                            if page.is_closed():
                                continue
                            await page.goto("about:blank")
                        except Exception:  # noqa: BLE001
                            pass
            finally:
                await ctx.close()


def dom_message(data: dict) -> str:
    """Формат сообщения DOM-адаптера (для тестов и fixtures)."""
    return json.dumps({"event": "dom", "data": data}, ensure_ascii=False)
