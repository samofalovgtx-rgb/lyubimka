"""Самопроверка: запись-пример без сети, DOM-режим и состав кейса на встроенных страницах, окно приложения,
распознавание дропов в данных сайта."""
from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from .config import load_site, site_from_dict
from .feed import pump
from .parse import Parser
from .resources import bundle_dir
from .sources.dom import DOMSource
from .sources.replay import ReplaySource
from .store import Store


async def _dom_check(page: Path, seconds: float = 10) -> tuple[int, str, list[str]]:
    with tempfile.TemporaryDirectory() as tmp:
        cfg = site_from_dict({"name": "selftest", "source": {
            "type": "dom", "url": page.as_uri() + "?mode=rerender", "headless": True,
            "profile_dir": str(Path(tmp) / "profile"), "status_ms": 1000,
            "debug_path": str(Path(tmp) / "dom-debug.json")}})
        notes: list[str] = []
        src = DOMSource(cfg, notify=notes.append)
        src.overlay_every = 1
        src.overlay = lambda: {"site": "selftest", "currency": "", "updated": "", "min": 30, "total": 0,
                               "bad": 0, "checked": 0, "since": None, "cases": []}
        src.on_cases = lambda cards: None
        parser = Parser(cfg)
        drops = []
        panel: list[bool] = []
        agen = src.messages()

        async def go():
            async for m in agen:
                drops.extend(parser.parse(m.data, m.t))
                if src.page is not None and not panel:
                    if await src.page.evaluate("() => !!document.getElementById('__dp_overlay')"):
                        panel.append(True)

        try:
            await asyncio.wait_for(go(), timeout=seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            await agen.aclose()
        return len(drops), src.browser_used or "?", [str(d.item) for d in drops[:3]], bool(panel)


async def _contents_check(page: Path, seconds: float = 9) -> tuple[int, str]:
    """Состав кейса со встроенной страницы кейса: предметы с ценами, без «других кейсов» и ников."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg = site_from_dict({"name": "selftest", "source": {
            "type": "dom", "url": page.as_uri(), "headless": True, "watch_feed": False,
            "profile_dir": str(Path(tmp) / "profile"), "status_ms": 1000,
            "debug_path": str(Path(tmp) / "dom-debug.json")}})
        got: list[dict] = []
        src = DOMSource(cfg)
        src.on_cases = lambda cards: None
        src.on_contents = got.append
        agen = src.messages()

        async def go():
            async for _m in agen:
                if got:
                    break

        try:
            await asyncio.wait_for(go(), timeout=seconds)
        except asyncio.TimeoutError:
            pass
        finally:
            await agen.aclose()
        from .contents import case_value, clean_items
        if not got:
            return 0, ""
        items = clean_items(got[-1].get("items"))
        v = case_value(items, 250)
        return len(items), f"{got[-1].get('title')}: худший дроп {v['floor']:.0%} цены, шансы {'есть' if v['chances'] else 'нет'}"


WEB_FILES = ("index.html", "app.js", "app.css", "fonts.css", "icon.png", "fonts/onest-cyrillic.woff2",
             "fonts/unbounded-cyrillic.woff2", "live.html", "live.js", "live.css")


async def _app_check() -> tuple[bool, str]:
    """Сервер окна поднимается на 127.0.0.1, отдаёт страницу и не пускает в API без токена."""
    import secrets

    from aiohttp import ClientSession, web

    from . import license as lic
    from .gui.runtime import Runtime
    from .gui.server import ST, make_app, web_dir

    missing = [f for f in WEB_FILES if not (web_dir() / f).is_file()]
    if missing:
        return False, "нет файлов окна: " + ", ".join(missing)
    lic._public()  # noqa: SLF001 — встроенный открытый ключ читается
    token = secrets.token_urlsafe(16)
    app = make_app(Runtime([]), token)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]  # noqa: SLF001
        app[ST].hosts = {f"127.0.0.1:{port}"}
        base = f"http://127.0.0.1:{port}"
        async with ClientSession() as c:
            async with c.get(base + "/") as r:
                text = await r.text()
                page = r.status == 200 and "HeadLessDROP" in text and 'id="view-chance"' in text
            async with c.get(base + "/assets/app.js") as r:
                js = r.status == 200
            async with c.get(base + "/api/session") as r:
                closed = r.status == 401
            async with c.get(base + "/api/session", headers={"X-HLD-Token": token}) as r:
                sess = await r.json() if r.status == 200 else {}
        good = page and js and closed and bool(sess.get("hwid"))
        state = "ключ введён" if sess.get("licensed") else "ключ не введён"
        return good, (f"страница: {'да' if page else 'НЕТ'}, файлы: {'да' if js else 'НЕТ'}, "
                      f"API без токена закрыт: {'да' if closed else 'НЕТ'}; ID компьютера {sess.get('hwid', '?')}, {state}")
    finally:
        await runner.cleanup()


def _net_check() -> tuple[bool, str]:
    """Сообщение сайта о дропе → предмет, цена, кейс; ник и ID игрока не читаются; каталог предметов — не лента."""
    import json

    from .netfeed import NetWatcher
    w = NetWatcher("selftest")
    user = {"id": 76561198000000001, "name": "Nick", "avatar": "https://avatars.steamstatic.com/a.jpg"}
    msg = '42' + json.dumps(["live_drop", {"id": 1, "user": user, "case": {"name": "Chroma Case", "price": 5},
                                          "item": {"market_hash_name": "AK-47 | Redline", "price": 12.5}}])
    drops, cases = w.feed("ws", "wss://site.example/socket.io/?token=x", msg, now=1.0)
    catalog = '42' + json.dumps(["case", {"items": [{"id": i, "name": f"P250 | Sand Dune {i}", "price": 1} for i in range(5)]}])
    extra = w.feed("ws", "wss://site.example/socket.io/?token=x", catalog, now=2.0)[0] \
        + w.feed("ws", "wss://site.example/socket.io/?token=x", catalog, now=3.0)[0]
    dump = json.dumps([drops, w.debug(4.0)], ensure_ascii=False)
    good = (len(drops) == 1 and drops[0]["item"] == "AK-47 | Redline" and drops[0]["price"] == 12.5
            and drops[0]["case"] == "Chroma Case" and cases == {"Chroma Case": 5.0} and not extra
            and "Nick" not in dump and "7656119" not in dump and "avatars" not in dump)
    return good, (f"дроп распознан: {drops[0]['item']}, {drops[0]['price']}, {drops[0]['case']}; "
                  "каталог предметов в ленту не попал; ник и ID игрока не прочитаны" if good else f"получено: {drops}")


def selftest(console) -> int:
    ok = True
    base = bundle_dir()
    console.rule("1. Запись-пример без сети")
    cfg = load_site(base / "sites" / "example.yaml")
    n = asyncio.run(pump(ReplaySource(base / "fixtures" / "example.jsonl", speed=0), Parser(cfg), Store()))
    good = n == 7
    ok &= good
    console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") + f" — разобрано событий: {n} из 7")

    console.rule("2. DOM-режим: браузер и поиск ленты на тестовой странице")
    try:
        cnt, browser, sample, panel = asyncio.run(_dom_check(base / "selftest" / "feed.html"))
        good = cnt >= 20 and panel
        console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") +
                      f" — браузер: {browser}, найдено дропов: {cnt}, например: {', '.join(sample)}; "
                      f"панель шансов в окне: {'есть' if panel else 'НЕТ'}", soft_wrap=True)
    except Exception as e:  # noqa: BLE001
        good = False
        console.print(f"[red]ОШИБКА[/] — {e}")
    ok &= good

    console.rule("3. Выгода: состав кейса со страницы кейса")
    try:
        cnt, text = asyncio.run(_contents_check(base / "selftest" / "case" / "chroma.html"))
        good = cnt == 6
        console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") + f" — предметов: {cnt} из 6. {text}", soft_wrap=True)
    except Exception as e:  # noqa: BLE001
        good = False
        console.print(f"[red]ОШИБКА[/] — {e}")
    ok &= good

    console.rule("4. Окно приложения HeadLessDROP")
    try:
        good, text = asyncio.run(_app_check())
        console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") + " — " + text, soft_wrap=True)
    except Exception as e:  # noqa: BLE001
        good = False
        console.print(f"[red]ОШИБКА[/] — {e!r}")
    ok &= good
    console.rule("5. Данные сайта: распознавание дропов в сообщениях")
    try:
        good, text = _net_check()
        console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") + " — " + text, soft_wrap=True)
    except Exception as e:  # noqa: BLE001
        good = False
        console.print(f"[red]ОШИБКА[/] — {e!r}")
    ok &= good
    console.rule("итог")
    console.print("[bold green]Всё работает.[/]" if ok else "[bold red]Есть ошибки — пришлите этот вывод.[/]")
    return 0 if ok else 1
