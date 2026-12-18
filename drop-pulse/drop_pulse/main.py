"""CLI: live / replay / report / record / probe / har / selftest. Без аргументов — меню."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections import Counter
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .config import load_site
from .feed import print_drops, pump
from .parse import Parser
from .sources import ProtectionError, SourceError, make_source
from .sources.replay import ReplaySource
from .store import Store

console = Console()


def _notify(cfg: dict):
    return lambda msg: console.print(f"[bold cyan][{cfg['name']}][/] {msg}")


def _db_path(cfg: dict, arg: str | None, suffix: str = "") -> str:
    return arg or str(Path("data") / f"{cfg['name']}{suffix}.db")


async def _guard(cfg: dict, coro) -> None:
    """Ошибка одного сайта не останавливает остальные."""
    try:
        await coro
    except ProtectionError as e:
        console.print(f"[bold red][{cfg['name']}] стоп:[/] {e}")
    except SourceError as e:
        console.print(f"[bold red][{cfg['name']}] источник:[/] {e}")


def cmd_live(args) -> int:
    cfgs = [load_site(s) for s in args.site]
    many = len(cfgs) > 1
    jobs = []
    for cfg in cfgs:
        store = Store(_db_path(cfg, None if many else args.db))
        console.print(f"[bold]live[/] {cfg['name']} ← {cfg['source'].get('url')}")
        cb = print_drops(console, cfg.get("currency", ""), tag=cfg["name"] if many else None)
        jobs.append(_guard(cfg, pump(make_source(cfg, _notify(cfg)), Parser(cfg), store, cb)))
    console.print("[dim]Ctrl+C — остановить[/]")

    async def run():
        await asyncio.gather(*jobs)

    asyncio.run(run())
    return 0


def cmd_replay(args) -> int:
    cfg = load_site(args.site)
    db = args.db
    if db is None:
        db = _db_path(cfg, None, ".replay")
        for p in (Path(db), Path(db + "-wal"), Path(db + "-shm")):
            p.unlink(missing_ok=True)
    store = Store(db)
    parser = Parser(cfg)
    source = ReplaySource(args.file, speed=args.speed)
    cb = print_drops(console, cfg.get("currency", "")) if not args.quiet else None
    n = asyncio.run(pump(source, parser, store, cb))
    console.print(f"[bold]replay[/] {args.file}: новых событий {n}, в базе {store.count(cfg['name'])} → {db}",
                  soft_wrap=True)
    if parser.bad_items:
        console.print(f"[yellow]не разобрано элементов: {parser.bad_items}[/]")
    return 0


def cmd_report(args) -> int:
    cfg = load_site(args.site)
    store = Store(_db_path(cfg, args.db))
    drops = store.drops(cfg["name"])
    if not drops:
        console.print("в базе нет событий")
        return 1
    span = (drops[-1].ts - drops[0].ts) / 3600
    console.print(f"[bold]{cfg['name']}[/]: событий {len(drops)} за {span:.1f} ч")
    kinds = Counter(d.kind for d in drops)
    console.print("по типам: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()))
    cases = Counter(d.case for d in drops if d.kind == "case")
    t = Table("кейс", "открытий", title="кейсы (kind=case)")
    for c, v in cases.most_common(args.top):
        t.add_row(c or "—", str(v))
    console.print(t)
    return 0


def cmd_record(args) -> int:
    from .record import record
    cfgs = [load_site(s) for s in args.site]
    jobs = []
    for cfg in cfgs:
        out = Path(args.out if (args.out and len(cfgs) == 1) else f"fixtures/{cfg['name']}.jsonl.gz")
        console.print(f"[bold]запись[/] {cfg['name']} → {out} на {args.minutes:g} мин (ники и ID вычищаются)")

        async def one(cfg=cfg, out=out):
            res = await record(cfg, make_source(cfg, _notify(cfg)), out, args.minutes)
            console.print(f"[green][{cfg['name']}] готово:[/] сообщений {res['messages']}, дропов {res['drops']} → {out}")

        jobs.append(_guard(cfg, one()))

    async def run():
        await asyncio.gather(*jobs)

    asyncio.run(run())
    return 0


def cmd_selftest(args) -> int:
    from .selftest import selftest
    return selftest(console)


def cmd_probe(args) -> int:
    from .record import probe
    cfg = load_site(args.site)
    if args.file:
        source = ReplaySource(args.file, speed=0)
    else:
        source = make_source(cfg, _notify(cfg))
    asyncio.run(probe(cfg, source, args.seconds))
    return 0


def cmd_har(args) -> int:
    from .config import site_from_dict
    from .har import summarize, to_fixture
    cfg = load_site(args.site) if args.site else site_from_dict({"name": Path(args.file).stem})
    if args.fixture:
        n = to_fixture(args.file, cfg, args.url or "", args.fixture)
        console.print(f"записано {n} сообщений → {args.fixture} (ники и ID вычищены)")
    else:
        summarize(args.file, cfg, console)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="drop_pulse", description="Монитор live-ленты дропов (только чтение)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("live", help="подключиться к ленте и показывать её (можно несколько --site)")
    s.add_argument("--site", required=True, action="append")
    s.add_argument("--db")
    s.set_defaults(func=cmd_live)

    s = sub.add_parser("replay", help="прогнать запись из fixtures/ без сети")
    s.add_argument("--site", required=True)
    s.add_argument("--file", required=True)
    s.add_argument("--speed", type=float, default=20.0, help="во сколько раз быстрее реального времени; 0 — без пауз")
    s.add_argument("--db", help="по умолчанию data/<site>.replay.db (пересоздаётся)")
    s.add_argument("--quiet", action="store_true", help="не печатать ленту")
    s.set_defaults(func=cmd_replay)

    s = sub.add_parser("report", help="шансы, возврат, проверка сигнала")
    s.add_argument("--site", required=True)
    s.add_argument("--db")
    s.add_argument("--top", type=int, default=30)
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("record", help="записать сырые сообщения в fixtures/ (можно несколько --site)")
    s.add_argument("--site", required=True, action="append")
    s.add_argument("--minutes", type=float, default=25)
    s.add_argument("--out")
    s.set_defaults(func=cmd_record)

    s = sub.add_parser("probe", help="разведка: какие события приходят и что распознано")
    s.add_argument("--site", required=True)
    s.add_argument("--seconds", type=float, default=60)
    s.add_argument("--file", help="вместо сети взять запись")
    s.set_defaults(func=cmd_probe)

    s = sub.add_parser("har", help="разобрать HAR из DevTools: найти WS/XHR ленты, сделать fixture")
    s.add_argument("file")
    s.add_argument("--site", help="yaml сайта (для правил вычистки)")
    s.add_argument("--fixture", help="сохранить сообщения WS в fixture (.jsonl или .jsonl.gz)")
    s.add_argument("--url", help="часть адреса нужного WS для --fixture")
    s.set_defaults(func=cmd_har)

    s = sub.add_parser("selftest", help="проверка работы: запись-пример и DOM-режим на тестовой странице")
    s.set_defaults(func=cmd_selftest)
    return p


def main(argv: list[str] | None = None) -> int:
    from .resources import ensure_workspace
    ensure_workspace()
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        from .app import menu
        return menu(console, main)
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 0
    except ProtectionError as e:
        console.print(f"[bold red]Стоп:[/] {e}\nСайт закрывает ленту защитой или требует вход. "
                      "Программа это не обходит. Варианты: другой источник (XHR/DOM) или запуск с вашего ПК.")
        return 2
    except SourceError as e:
        console.print(f"[bold red]Источник:[/] {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
