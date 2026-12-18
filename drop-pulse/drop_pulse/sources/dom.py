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
- если сайт отвечает «Forbidden», остановка (ProtectionError);
- в окне показывается панель шансов (overlay.js): программа присылает в неё посчитанное
  по накопленной ленте. Панель только показывает, на сайте ничего не нажимает;
- окно можно закрыть — тогда этот сайт останавливается.

watch_feed: false — окно только для панели шансов, а лента берётся из другого источника
(например, WS у case-battle).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import AsyncIterator, Callable
from urllib.parse import urlsplit

from ..model import RawMessage
from .base import Backoff, ProtectionError, SourceError, log

OBSERVER_JS = (Path(__file__).with_name("dom_observer.js")).read_text(encoding="utf-8")
OVERLAY_JS = (Path(__file__).with_name("overlay.js")).read_text(encoding="utf-8")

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


class WindowClosed(SourceError):
    pass


def _event(text: str) -> str | None:
    i = text.find('"event"')
    if i < 0:
        return None
    j = text.find('"', text.find(":", i) + 1)
    k = text.find('"', j + 1)
    return text[j + 1:k] if j >= 0 and k > j else None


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
        self.watch_feed = bool(s.get("watch_feed", True))
        self.overlay_on = bool(s.get("overlay", True))
        self.overlay_every = float(s.get("overlay_every", 20))
        # функция без аргументов → данные для панели (dict); вызывается в отдельном потоке
        self.overlay: Callable[[], dict] | None = None
        self.overlay_state: dict = {}
        self.overlay_pushes = 0
        self.on_cases: Callable[[list[dict]], None] | None = None
        self.on_contents: Callable[[dict], None] | None = None
        self.page = None
        self.cfg = cfg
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

    def _same_site(self, url: str) -> bool:
        a, b = urlsplit(url), urlsplit(self.url)
        return a.scheme == b.scheme and a.netloc.removeprefix("www.") == b.netloc.removeprefix("www.")

    async def _push_overlay(self, page, payload: dict | None) -> None:
        if payload is None or page.is_closed():
            return
        try:
            await page.evaluate("([d, s]) => window.__dpOverlay ? window.__dpOverlay(d, s) : false",
                                [payload, self.overlay_state])
            self.overlay_pushes += 1
        except Exception as e:  # noqa: BLE001 — страница перезагружается
            log.debug("overlay: %r", e)

    def _handle_cases(self, text: str) -> None:
        try:
            cards = json.loads(text).get("data", {}).get("cards") or []
        except ValueError:
            return
        if self.on_cases:
            self.on_cases(cards)
        else:
            from ..caseinfo import save_dom_prices
            save_dom_prices(self.cfg, cards)

    def _handle_contents(self, text: str) -> None:
        try:
            data = json.loads(text).get("data") or {}
        except ValueError:
            return
        if self.on_contents:
            self.on_contents(data)
            return
        from ..contents import save_dom_contents
        try:
            if save_dom_contents(self.cfg, data):
                self.notify(f"состав кейса прочитан: {data.get('title') or data.get('slug')} ({len(data.get('items') or [])} предм.)")
        except OSError as e:
            log.warning("состав кейса не сохранён: %r", e)

    async def _wait_check(self, page) -> None:
        deadline = time.monotonic() + self.check_wait
        told = False
        while True:
            if page.is_closed():
                raise WindowClosed("окно закрыто во время проверки")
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
            payload: dict | None = None
            try:
                await ctx.expose_binding("__dp_emit", lambda _src, s: q.put_nowait(s))
                await ctx.add_init_script(self._init_script())
                if self.overlay_on:
                    await ctx.add_init_script(OVERLAY_JS)
                hooked: set[int] = set()
                first = True
                while True:
                    try:
                        page = ctx.pages[0] if ctx.pages else None
                        if page is None:
                            if not first:
                                raise WindowClosed("окно браузера закрыто — этот сайт остановлен")
                            page = await ctx.new_page()
                    except WindowClosed:
                        raise
                    except Exception as e:  # noqa: BLE001 — браузер закрыт пользователем
                        raise WindowClosed("окно браузера закрыто — этот сайт остановлен") from e
                    self.page = page
                    if id(page) not in hooked:
                        hooked.add(id(page))
                        page.on("websocket", lambda ws: self.page_ws_urls.append(ws.url.split("?")[0]))
                        page.on("domcontentloaded",
                                lambda pg: asyncio.ensure_future(self._push_overlay(pg, payload)))
                    try:
                        if first or not self._same_site(page.url):
                            await page.goto(self.url, wait_until="domcontentloaded", timeout=90_000)
                        else:  # пользователь мог уйти на другую страницу сайта — не уводим его на главную
                            await page.reload(wait_until="domcontentloaded", timeout=90_000)
                        first = False
                        await self._wait_check(page)
                        self.connected = True
                        opened = last_drop = time.monotonic()
                        last_ov = 0.0
                        while True:
                            try:
                                text = await asyncio.wait_for(q.get(), timeout=5)
                            except asyncio.TimeoutError:
                                text = None
                            now_m = time.monotonic()
                            if text is not None:
                                self.last_message_at = time.time()
                                ev = _event(text)
                                out = True
                                if ev == "dom-status":
                                    self.status = json.loads(text).get("data", {})
                                    if self.status.get("state") == "locked":
                                        backoff.reset()
                                        if self.watch_feed:
                                            self.notify(f"лента найдена: {self.status.get('selector')}")
                                elif ev == "dom-cases":
                                    self._handle_cases(text)
                                elif ev == "dom-contents":
                                    self._handle_contents(text)
                                    out = False
                                elif ev == "dom-overlay":
                                    self.overlay_state = json.loads(text).get("data", {}) or {}
                                    out = False
                                elif ev == "dom":
                                    last_drop = now_m
                                    out = self.watch_feed
                                if out:
                                    yield RawMessage(self.last_message_at, text)
                            if page.is_closed():
                                raise WindowClosed("окно закрыто")
                            if self.overlay and now_m - last_ov >= self.overlay_every:
                                last_ov = now_m
                                try:
                                    payload = await asyncio.to_thread(self.overlay)
                                except Exception as e:  # noqa: BLE001 — панель не главное
                                    log.warning("панель шансов: %r", e)
                                await self._push_overlay(page, payload)
                            if not self.watch_feed:
                                continue
                            locked = self.status.get("state") in ("locked", "watching")
                            if not locked and now_m - opened > self.search_timeout:
                                raise SourceError("блок ленты не найден — задайте source.container в yaml")
                            if locked and now_m - last_drop > self.idle_timeout:
                                raise SourceError(f"нет новых дропов {self.idle_timeout:.0f} с — перезагружаю")
                            if now_m - opened > self.reload_every:
                                raise SourceError("плановая перезагрузка")
                    except ProtectionError:
                        raise
                    except WindowClosed:
                        if not ctx.pages:
                            raise WindowClosed("окно браузера закрыто — этот сайт остановлен") from None
                        continue  # закрыта одна вкладка, осталась другая
                    except Exception as e:  # noqa: BLE001 — перезагружаем страницу
                        self.notify(f"{e}")
                        self.connected = False
                        self.reconnects += 1
                        self.status = {}
                        await asyncio.sleep(backoff.next())
            finally:
                self.connected = False
                self.page = None
                try:
                    await ctx.close()
                except Exception:  # noqa: BLE001 — уже закрыт
                    pass


def dom_message(data: dict) -> str:
    """Формат сообщения DOM-адаптера (для тестов и fixtures)."""
    return json.dumps({"event": "dom", "data": data}, ensure_ascii=False)
