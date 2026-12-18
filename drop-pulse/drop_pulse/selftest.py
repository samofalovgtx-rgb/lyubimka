"""Самопроверка: запись-пример без сети и DOM-режим на встроенной тестовой странице."""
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
    console.rule("итог")
    console.print("[bold green]Всё работает.[/]" if ok else "[bold red]Есть ошибки — пришлите этот вывод.[/]")
    return 0 if ok else 1
