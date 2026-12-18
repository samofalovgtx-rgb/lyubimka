"""Запись сырых сообщений в fixtures/ (с вычисткой ников) и разведка событий (probe)."""
from __future__ import annotations

import asyncio
import json
import os
import time
from collections import Counter
from pathlib import Path

from rich.console import Console

from .parse import Parser
from .scrub import Scrubber
from .sources.replay import open_text

console = Console()


async def record(cfg: dict, source, out: Path, minutes: float) -> dict:
    scrub = Scrubber(cfg)
    parser = Parser(cfg)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name.replace(".gz", "") + ".partial" + (".gz" if out.name.endswith(".gz") else ""))
    deadline = time.time() + minutes * 60
    n_msg = 0
    kinds: Counter[str] = Counter()
    next_report = time.time() + 30
    meta = {
        "site": cfg["name"],
        "source_type": cfg["source"].get("type"),
        "url": cfg["source"].get("url"),
        "started": time.time(),
        "scrubbed": True,
    }
    with open_text(tmp, "wt") as f:
        f.write(json.dumps({"meta": meta}, ensure_ascii=False) + "\n")

        async def loop():
            nonlocal n_msg, next_report
            async for msg in source.messages():
                clean = scrub.scrub_text(msg.data)
                f.write(json.dumps({"t": round(msg.t, 3), "d": clean}, ensure_ascii=False) + "\n")
                f.flush()
                n_msg += 1
                for d in parser.parse(clean, msg.t):
                    kinds[d.kind] += 1
                if time.time() >= next_report:
                    next_report = time.time() + 30
                    left = max(deadline - time.time(), 0) / 60
                    console.print(f"[dim]{time.strftime('%H:%M:%S')}[/] сообщений {n_msg}, "
                                  f"дропов {dict(kinds)}, осталось {left:.1f} мин")

        try:
            await asyncio.wait_for(loop(), timeout=max(deadline - time.time(), 1))
        except asyncio.TimeoutError:
            pass
    os.replace(tmp, out)
    return {"messages": n_msg, "drops": dict(kinds), "events": dict(parser.events_seen)}


async def probe(cfg: dict, source, seconds: float, samples: int = 2) -> None:
    """Показывает, какие события приходят и сколько из них распознано правилами."""
    scrub = Scrubber(cfg)
    parser = Parser(cfg)
    shown: Counter[str] = Counter()
    n = 0

    async def loop():
        nonlocal n
        async for msg in source.messages():
            n += 1
            clean = scrub.scrub_text(msg.data)
            before = sum(parser.events_matched.values())
            drops = parser.parse(clean, msg.t)
            envs = parser.envelopes(clean) or [None]
            ev = str(envs[0].event) if envs[0] is not None else "<не разобрано>"
            if shown[ev] < samples:
                shown[ev] += 1
                tag = "[green]✓ правило[/]" if sum(parser.events_matched.values()) > before else "[yellow]нет правила[/]"
                console.print(f"[bold]{ev}[/] {tag} → {len(drops)} дроп(ов)\n  [dim]{clean[:600]}[/]")

    try:
        await asyncio.wait_for(loop(), timeout=seconds)
    except asyncio.TimeoutError:
        pass
    console.rule("итог")
    console.print(f"сообщений: {n}")
    for ev, c in parser.events_seen.most_common():
        console.print(f"  {ev:<40} {c:>6}  распознано {parser.events_matched.get(ev, 0)}")
