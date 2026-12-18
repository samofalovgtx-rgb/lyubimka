"""Самопроверка: запись-пример без сети, DOM-режим на встроенной тестовой странице и окно приложения."""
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
            "profile_dir": str(Path(tmp) / "profile"), "status_ms": 1000}})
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


WEB_FILES = ("index.html", "app.js", "app.css", "fonts.css", "icon.png", "fonts/onest-cyrillic.woff2",
             "fonts/unbounded-cyrillic.woff2")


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
                page = r.status == 200 and "HeadLessDROP" in await r.text()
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

    console.rule("3. Окно приложения HeadLessDROP")
    try:
        good, text = asyncio.run(_app_check())
        console.print(("[green]OK[/]" if good else "[red]ОШИБКА[/]") + " — " + text, soft_wrap=True)
    except Exception as e:  # noqa: BLE001
        good = False
        console.print(f"[red]ОШИБКА[/] — {e!r}")
    ok &= good
    console.rule("итог")
    console.print("[bold green]Всё работает.[/]" if ok else "[bold red]Есть ошибки — пришлите этот вывод.[/]")
    return 0 if ok else 1
