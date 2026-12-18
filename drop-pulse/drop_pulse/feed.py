"""Конвейер «источник → парсер → SQLite» и простой вывод ленты в консоль."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from rich.console import Console
from rich.text import Text

from .model import Drop
from .parse import Parser
from .store import Store

KIND_STYLE = {"case": "white", "upgrade": "magenta", "battle": "cyan", "contract": "green", "other": "dim"}


def fmt_price(p: float | None) -> str:
    if p is None:
        return "—"
    s = f"{p:,.2f}".replace(",", " ")
    return s[:-3] if s.endswith(".00") else s


def drop_line(d: Drop, currency: str = "", high: float | None = None) -> Text:
    t = datetime.fromtimestamp(d.ts).strftime("%H:%M:%S")
    hot = high is not None and d.price is not None and d.price >= high
    line = Text()
    line.append(f"{t}  ", style="dim")
    line.append(f"{d.kind:<8} ", style=KIND_STYLE.get(d.kind, "white"))
    line.append(f"{(d.case or '—')[:20]:<20}  ", style="bright_black")
    line.append(f"{d.item[:34]:<34} ", style="bold yellow" if hot else "white")
    line.append(f"{fmt_price(d.price):>10} {currency}", style="bold yellow" if hot else "green")
    if d.rarity:
        line.append(f"  {d.rarity}", style="dim")
    return line


async def pump(source, parser: Parser, store: Store,
               on_drops: Callable[[list[Drop], float], None] | None = None) -> int:
    """Читает источник до конца (replay) или бесконечно (live). Возвращает число новых событий."""
    total = 0
    async for msg in source.messages():
        new = store.add_drops(parser.parse(msg.data, msg.t))
        total += len(new)
        if on_drops:
            on_drops(new, msg.t)
    return total


def print_drops(console: Console, currency: str):
    def _cb(new: list[Drop], _t: float) -> None:
        for d in new:
            console.print(drop_line(d, currency), no_wrap=True, overflow="ellipsis")
    return _cb
