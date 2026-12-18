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
- окно можно закрыть — тогда этот сайт останавливается;
- на чужих адресах (вход через Steam, оплата) программа ничего не читает, не рисует и не нажимает
  и не уводит оттуда обратно: она ждёт, пока человек сам вернётся на сайт.

watch_feed: false — окно только для панели шансов, а лента берётся из другого источника
(например, WS у case-battle).

Лента из данных сайта (netfeed.py). Сайт сам присылает в окно сообщения о дропах: по WebSocket или
ответами на запросы страницы. Программа их слушает и берёт из них предмет, цену и кейс — так же, как
у case-battle, только без собственного подключения. Она ничего не запрашивает и не отправляет, а
на чужих адресах (Steam, оплата) не слушает вовсе. Когда такая лента пошла, чтение блока со
страницы отключается: в данных сайта есть цена и кейс, которых на странице может не быть.
source.feed_from: auto (по умолчанию) | net | dom; source.net: off — не слушать.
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
from ..netfeed import NetWatcher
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


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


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
            "debug_first_ms": int(s.get("debug_first_ms", 20000)),
        }
        if s.get("debug_every_ms"):
            self.js_cfg["debug_every_ms"] = int(s["debug_every_ms"])
        self.headless = bool(s.get("headless", False))
        # Какой браузер открыть. По умолчанию в Windows — Microsoft Edge (есть в каждой Windows 10/11),
        # затем Google Chrome, затем Chromium от Playwright. "chromium" — только Chromium от Playwright.
        self.channel = s.get("channel")
        self.executable_path = s.get("executable_path")
        self.profile_dir = Path(s.get("profile_dir") or Path("data") / "browser" / self.name)
        self.check_wait = float(s.get("check_wait", 600))
        # через столько секунд без найденной ленты программа говорит об этом (страницу при этом не трогает)
        self.search_timeout = float(s.get("search_timeout", 90))
        # Лента найдена, но новых дропов нет столько секунд — страница обновляется (если ей не пользуются).
        # Своё имя настройки: общий idle_timeout (120 с) рассчитан на сокет, для окна сайта он слишком частый.
        self.idle_timeout = float(s.get("page_idle_timeout", 900))
        # Видимое окно — для человека: пока он им пользуется, страницу не перезагружаем.
        self.respect_user = bool(s.get("respect_user", not self.headless))
        self.user_quiet = float(s.get("user_quiet", 120))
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
        # адреса самого сайта: только на них работают наблюдатель и панель
        self.hosts: set[str] = {_host(self.url)}
        self.away_host: str | None = None   # чужой адрес, открытый сейчас в окне (вход Steam, оплата)
        self._loaded_at = 0.0
        self.status_at = 0.0                # когда пришёл последний статус со страницы
        self._recfg = False                 # настройки поиска ленты изменились: передать их в открытую страницу
        # снимок строения страницы для настройки поиска ленты (без текста и ников)
        self.debug_path = Path(s.get("debug_path") or Path("data") / f"{self.name}.dom-debug.json")
        # лента из данных, которые сайт присылает в окно (WebSocket и ответы на запросы страницы)
        self.feed_from = str(s.get("feed_from", "auto"))   # auto | net | dom
        self.net = NetWatcher(self.name, "off" if (self.feed_from == "dom" or not self.watch_feed) else s.get("net"),
                              s.get("default_kind", "other"))
        self.net_active = False              # дропы из данных сайта пошли: блок на странице больше не читаем
        self.net_drops = 0
        self.net_debug_path = Path(s.get("net_debug_path") or Path("data") / f"{self.name}.net-debug.json")
        self._q: asyncio.Queue | None = None
        self._tasks: set = set()
        self._net_cases: dict[str, float] = {}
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

    def _cfg_json(self) -> str:
        return json.dumps({**self.js_cfg, "hosts": sorted(self.hosts)}, ensure_ascii=False)

    def _init_script(self) -> str:
        return OBSERVER_JS.replace("__CFG__", self._cfg_json())

    def reconfigure(self, s: dict) -> bool:
        """Новые container / item / fields из файла сайта. Применяются к открытой странице без перезагрузки."""
        new = {"container": s.get("container"), "item": s.get("item"), "fields": dict(s.get("fields") or {}),
               "default_kind": s.get("default_kind", "other"), "min_adds": int(s.get("min_adds", 3))}
        changed = False
        feed_from = str(s.get("feed_from", "auto"))
        net_cfg = "off" if (feed_from == "dom" or not self.watch_feed) else s.get("net")
        if self.net.configure(net_cfg) or feed_from != self.feed_from:
            self.feed_from = feed_from
            if not self.net.on:
                self.net_active = False
            changed = True
            self.notify("настройки чтения данных сайта взяты из файла сайта")
        if all(self.js_cfg.get(k) == v for k, v in new.items()):
            return changed
        self.js_cfg.update(new)
        self._recfg = True
        return True

    # ----- лента из данных сайта: программа только слушает то, что страница уже получила

    def _listening(self) -> bool:
        page = self.page
        if not self.net.on or page is None or self.away_host is not None:
            return False
        try:
            return self._same_site(page.url)     # на странице входа Steam и на оплате не слушаем ничего
        except Exception:  # noqa: BLE001 — страница закрывается
            return False

    def _on_ws(self, ws) -> None:
        url = ws.url
        self.page_ws_urls.append(url.split("?")[0])
        ws.on("framereceived", lambda payload: self._net_in("ws", url, payload))   # слушать или нет — решает _listening

    def _on_response(self, resp) -> None:
        if not self._listening():
            return
        try:
            if resp.status != 200 or resp.request.resource_type not in ("xhr", "fetch"):
                return
            h = resp.headers
            ct = (h.get("content-type") or "").lower()
            if "json" not in ct and "text/plain" not in ct:
                return
            if int(h.get("content-length") or 0) > 2_000_000:
                return
        except Exception:  # noqa: BLE001 — ответ без заголовков, страница закрывается
            return
        task = asyncio.ensure_future(self._read_response(resp))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _read_response(self, resp) -> None:
        try:
            text = await resp.text()
        except Exception:  # noqa: BLE001 — тело ответа уже недоступно (переход на другую страницу)
            return
        self._net_in("http", resp.url, text)

    def _net_in(self, kind: str, url: str, payload) -> None:
        if not self._listening():
            return
        try:
            drops, cases = self.net.feed(kind, url, payload)
        except Exception as e:  # noqa: BLE001 — непонятное сообщение не должно ронять чтение
            log.debug("данные сайта: %r", e)
            return
        fresh = {k: v for k, v in cases.items() if self._net_cases.get(k) != v}
        if fresh:
            self._net_cases.update(fresh)
            cards = [{"name": k, "price": v} for k, v in fresh.items()]
            try:
                if self.on_cases:
                    self.on_cases(cards)
                else:
                    from ..caseinfo import save_dom_prices
                    save_dom_prices(self.cfg, cards)
            except Exception as e:  # noqa: BLE001
                log.debug("цены кейсов из данных сайта: %r", e)
        if drops and self._q is not None:
            for d in drops:
                self._q.put_nowait((None, json.dumps({"event": "net", "data": d}, ensure_ascii=False)))

    def _save_net_debug(self) -> None:
        if not self.net.on or not self.net.changed:
            return
        self.net.changed = False
        try:
            self.net_debug_path.parent.mkdir(parents=True, exist_ok=True)
            self.net_debug_path.write_text(json.dumps(self.net.debug(), ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            log.debug("устройство сообщений сайта не сохранено: %r", e)

    def _user_busy(self, now_m: float) -> bool:
        """Окном сайта сейчас пользуются: перезагрузка сбила бы открытие кейса, апгрейд или вход."""
        if not self.respect_user:
            return False
        st = self.status
        if not st or st.get("input_s") is None or now_m - self.status_at > 90:
            return False            # страница не отвечает — перезагрузка как раз нужна
        since = st["input_s"] + (now_m - self.status_at)
        # окно на переднем плане: человек может просто смотреть, не двигая мышью, — ждём впятеро дольше
        return since < self.user_quiet or (bool(st.get("focused")) and since < 5 * self.user_quiet)

    def _save_debug(self, text: str) -> None:
        try:
            data = json.loads(text).get("data") or {}
            data = {"site": self.name, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), **data}
            self.debug_path.parent.mkdir(parents=True, exist_ok=True)
            self.debug_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except (OSError, ValueError) as e:
            log.debug("снимок страницы не сохранён: %r", e)

    def _overlay_script(self) -> str:
        return OVERLAY_JS.replace("__HOSTS__", json.dumps(sorted(self.hosts)))

    def _same_site(self, url: str) -> bool:
        a, b = urlsplit(url), urlsplit(self.url)
        return a.scheme == b.scheme and _host(url) in self.hosts

    def _away(self, url: str) -> str | None:
        """Чужой адрес в окне (человек ушёл входить через Steam или платить) — его имя; иначе None."""
        u = urlsplit(url)
        if u.scheme in ("http", "https") and _host(url) not in self.hosts:
            return _host(url) or "другой адрес"
        return None

    async def _wait_back(self, page) -> None:
        """Ждём, пока человек сам вернётся на сайт: с чужой страницы программа его не уводит."""
        self._note_away(page)
        while self._away(page.url):
            if page.is_closed():
                raise WindowClosed("окно закрыто")
            await asyncio.sleep(2)

    def _note_away(self, page) -> bool:
        host = self._away(page.url)
        if host and host != self.away_host:
            self.away_host = host
            self.notify(f"в окне открыт {host}: там программа ничего не читает и не нажимает. "
                        "Лента продолжится, когда вернётесь на сайт")
        return bool(host)

    def _on_loaded(self, page, payload_fn) -> None:
        if page is self.page:
            self._loaded_at = time.monotonic()
        asyncio.ensure_future(self._push_overlay(page, payload_fn()))

    async def _allow_landing_host(self, ctx, page) -> None:
        """Сайт сам переслал на своё зеркало (другой адрес): считаем его адресом сайта."""
        host = self._away(page.url)
        if not host:
            return
        self.hosts.add(_host(page.url))
        await ctx.add_init_script(self._init_script())
        if self.overlay_on:
            await ctx.add_init_script(self._overlay_script())
        self.notify(f"сайт открылся по адресу {host}")
        await page.reload(wait_until="domcontentloaded", timeout=90_000)

    async def _push_overlay(self, page, payload: dict | None) -> None:
        if payload is None or page.is_closed() or not self._same_site(page.url):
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
        self._q = q
        backoff = Backoff(start=5, cap=120)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        async with async_playwright() as p:
            kw: dict = {"headless": self.headless, "locale": "ru-RU"}
            if self.headless:
                kw["viewport"] = {"width": 1440, "height": 900}
            else:
                # видимое окно — для человека: страница занимает всё окно и меняется вместе с ним
                kw["no_viewport"] = True
                kw["args"] = ["--window-size=1440,900"]
            if self.executable_path:
                kw["executable_path"] = self.executable_path
            if _proxy():
                kw["proxy"] = _proxy()
            ctx = await self._launch(p, kw)
            payload: dict | None = None
            try:
                await ctx.expose_binding("__dp_emit", lambda src, s: q.put_nowait((src.get("page"), s)))
                await ctx.expose_binding("__dp_cfg", lambda src: self._cfg_json())
                await ctx.add_init_script(self._init_script())
                if self.overlay_on:
                    await ctx.add_init_script(self._overlay_script())
                hooked: set[int] = set()
                first = True
                ever_locked = False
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
                        page.on("websocket", self._on_ws)
                        page.on("response", self._on_response)
                        page.on("domcontentloaded", lambda pg: self._on_loaded(pg, lambda: payload))
                    try:
                        if first:
                            await page.goto(self.url, wait_until="domcontentloaded", timeout=90_000)
                            await self._allow_landing_host(ctx, page)
                        elif self._away(page.url):
                            # человек входит через Steam или платит: ждём, с чужой страницы не уводим
                            await self._wait_back(page)
                        elif self._same_site(page.url):
                            # пользователь мог уйти на другую страницу сайта — не уводим его на главную
                            await page.reload(wait_until="domcontentloaded", timeout=90_000)
                        else:
                            await page.goto(self.url, wait_until="domcontentloaded", timeout=90_000)
                        first = False
                        await self._wait_check(page)
                        self.connected = True
                        opened = last_drop = time.monotonic()
                        last_ov = 0.0
                        last_net_dbg = opened - 10      # первый раз — через 20 с, потом раз в полминуты
                        nofeed_told = idle_told = False
                        while True:
                            try:
                                src_page, text = await asyncio.wait_for(q.get(), timeout=5)
                            except asyncio.TimeoutError:
                                src_page, text = None, None
                            now_m = time.monotonic()
                            if text is not None and src_page is not None and src_page is not page \
                                    and _event(text) in ("dom", "dom-status"):
                                text = None   # лента читается только с основной страницы окна, не с других вкладок
                            if text is not None:
                                self.last_message_at = time.time()
                                ev = _event(text)
                                out = True
                                if ev == "dom-status":
                                    self.status = json.loads(text).get("data", {})
                                    self.status_at = now_m
                                    if self.status.get("state") == "locked":
                                        backoff.reset()
                                        last_drop = now_m
                                        if self.watch_feed:
                                            self.notify(f"лента найдена: {self.status.get('selector')}")
                                    elif self.status.get("state") == "bad-selector":
                                        self.notify(f"в файле сайта неверный source.container: {self.status.get('selector')}")
                                elif ev == "dom-debug":
                                    self._save_debug(text)
                                    out = False
                                elif ev == "dom-cases":
                                    self._handle_cases(text)
                                elif ev == "dom-contents":
                                    self._handle_contents(text)
                                    out = False
                                elif ev == "dom-overlay":
                                    self.overlay_state = json.loads(text).get("data", {}) or {}
                                    out = False
                                elif ev == "net":
                                    last_drop = now_m
                                    self.net_drops += 1
                                    out = self.watch_feed
                                    if not self.net_active:
                                        self.net_active = True
                                        backoff.reset()
                                        self.notify("лента читается из данных сайта, как на case-battle "
                                                    f"({self.net.first_from}): там есть цена и кейс")
                                elif ev == "dom":
                                    last_drop = now_m
                                    # данные сайта полнее блока на странице; два источника сразу дали бы повторы
                                    out = self.watch_feed and not self.net_active and self.feed_from != "net"
                                if out:
                                    yield RawMessage(self.last_message_at, text)
                            if page.is_closed():
                                raise WindowClosed("окно закрыто")
                            if self._note_away(page):
                                continue   # вход через Steam, оплата: не читаем, не рисуем, не перезагружаем
                            if self.away_host is not None:
                                self.away_host = None
                                opened = last_drop = now_m
                                self.status = {}
                                self.notify("снова на сайте, читаю ленту")
                            if not self._same_site(page.url):
                                raise SourceError("страница сайта не открылась — открываю заново")
                            if self.overlay and now_m - last_ov >= self.overlay_every:
                                last_ov = now_m
                                try:
                                    payload = await asyncio.to_thread(self.overlay)
                                except Exception as e:  # noqa: BLE001 — панель не главное
                                    log.warning("панель шансов: %r", e)
                                await self._push_overlay(page, payload)
                            if self._recfg:
                                self._recfg = False
                                try:
                                    await page.evaluate("s => window.__dpReconfigure ? window.__dpReconfigure(s) : false",
                                                        self._cfg_json())
                                    self.status, opened, nofeed_told = {}, now_m, False
                                    self.notify("настройки поиска ленты взяты из файла сайта, страница не перезагружалась")
                                except Exception as e:  # noqa: BLE001 — страница перезагружается: возьмёт настройки сама
                                    log.debug("настройки: %r", e)
                            if now_m - last_net_dbg >= 30:
                                last_net_dbg = now_m
                                self._save_net_debug()
                            if not self.watch_feed:
                                continue
                            locked = self.status.get("state") in ("locked", "watching") or self.net_active
                            if locked:
                                ever_locked, nofeed_told = True, False
                            elif now_m - max(opened, self._loaded_at) > self.search_timeout and not nofeed_told:
                                # Перезагрузка тут не поможет и только мешает человеку в окне: ищем дальше молча.
                                nofeed_told = True
                                if ever_locked:   # лента уже читалась: человек открыл страницу без неё
                                    self.notify("на открытой странице сайта нет ленты дропов. Чтение продолжится, "
                                                "когда откроете страницу с лентой, например главную")
                                else:
                                    self.notify("лента пока не найдена ни в данных сайта, ни на странице: продолжаю "
                                                "искать, страницу не перезагружаю. Что программа видит: "
                                                f"{self.net_debug_path} и {self.debug_path}")
                            due = None
                            if locked and now_m - last_drop > self.idle_timeout:
                                due = f"нет новых дропов {self.idle_timeout:.0f} с — перезагружаю"
                            elif now_m - opened > self.reload_every:
                                due = "плановая перезагрузка"
                            if due:
                                if not self._user_busy(now_m):
                                    raise SourceError(due)
                                if not idle_told:   # человек в окне: перезагрузка подождёт, пока он им не пользуется
                                    idle_told = True
                                    self.notify("страницу пора обновить, но вы сейчас ей пользуетесь — подожду")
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
                self._save_net_debug()
                for t in list(self._tasks):
                    t.cancel()
                try:
                    await ctx.close()
                except Exception:  # noqa: BLE001 — уже закрыт
                    pass


def dom_message(data: dict) -> str:
    """Формат сообщения DOM-адаптера (для тестов и fixtures)."""
    return json.dumps({"event": "dom", "data": data}, ensure_ascii=False)
