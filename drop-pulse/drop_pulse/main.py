"""HeadLessDROP. Без аргументов — окно приложения. CLI: live / replay / report / odds / record / probe / har /
selftest / menu / hwid / activate / keygen."""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .config import load_site
from .feed import print_drops, pump
from .live import drain, overlay_fn, summary_text, viewer_cfg, wants_window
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


async def _summary_loop(cfg: dict, db_path: str, every: float) -> None:
    while True:
        await asyncio.sleep(every)
        try:
            text = await asyncio.to_thread(summary_text, cfg, db_path)
        except Exception as e:  # noqa: BLE001 — сводка не главное
            logging.getLogger("drop_pulse").warning("сводка шансов: %r", e)
            continue
        if text:
            console.print(f"[bold cyan][{cfg['name']}][/] {text}", soft_wrap=True)


def cmd_live(args) -> int:
    from .sources.dom import DOMSource
    cfgs = [load_site(s) for s in args.site]
    many = len(cfgs) > 1
    jobs, summaries = [], []
    for cfg in cfgs:
        db = _db_path(cfg, None if many else args.db)
        store = Store(db)
        console.print(f"[bold]live[/] {cfg['name']} ← {cfg['source'].get('url')}")
        cb = print_drops(console, cfg.get("currency", ""), tag=cfg["name"] if many else None)
        src = make_source(cfg, _notify(cfg))
        overlay = overlay_fn(cfg, db)
        if isinstance(src, DOMSource):
            src.overlay = overlay
        jobs.append(_guard(cfg, pump(src, Parser(cfg), store, cb)))
        if not args.no_window and not isinstance(src, DOMSource) and wants_window(cfg):
            viewer = DOMSource(viewer_cfg(cfg), _notify(cfg))
            viewer.overlay = overlay
            console.print(f"[dim][{cfg['name']}] открываю окно сайта с панелью шансов "
                          "(лента читается отдельно; окно можно закрыть)[/]")
            jobs.append(_guard(cfg, drain(viewer)))
        summaries.append((cfg, db))
    console.print("[dim]Ctrl+C — остановить[/]")

    async def run():
        bg = [asyncio.create_task(_summary_loop(c, d, args.summary_every)) for c, d in summaries]
        try:
            await asyncio.gather(*jobs)
        finally:
            for t in bg:
                t.cancel()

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
    from .odds_view import render_case, render_summary
    stats, _ = _odds_for(cfg, args.db)
    if stats:
        render_summary(console, cfg["name"], stats, cfg.get("currency", ""), top=args.top)
        render_case(console, stats[0], cfg.get("currency", ""))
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


def _odds_for(cfg: dict, db: str | None):
    from .odds import site_odds
    return site_odds(cfg, _db_path(cfg, db))


def cmd_odds(args) -> int:
    from .odds_view import render_case, render_summary
    cfg = load_site(args.site)
    stats, drops = _odds_for(cfg, args.db)
    cur = cfg.get("currency", "")
    if not stats:
        console.print(f"В базе пока нет открытий кейсов ({cfg['name']}). Сначала запустите просмотр ленты "
                      "(пункт 1 или 2 меню) и подождите 20–30 минут: шансы считаются по накопленным открытиям.")
        return 1
    first, last = min(d.ts for d in drops), max(d.ts for d in drops)
    console.print(f"[dim]{cfg['name']}: открытий кейсов в базе {len(drops)}, "
                  f"с {datetime.fromtimestamp(first):%d.%m %H:%M} по {datetime.fromtimestamp(last):%d.%m %H:%M}[/]")
    if args.case:
        found = [s for s in stats if s.case.lower() == args.case.lower()] or \
                [s for s in stats if args.case.lower() in s.case.lower()]
        if not found:
            console.print(f"кейс «{args.case}» в ленте не встречался")
            return 1
        render_case(console, found[0], cur, top=args.top)
        return 0
    render_summary(console, cfg["name"], stats, cur, top=args.top)
    if args.pick:
        from rich.prompt import Prompt
        while True:
            k = Prompt.ask("Номер кейса для подробностей (Enter — назад)", default="", show_default=False)
            if not k.strip():
                break
            if k.isdigit() and 1 <= int(k) <= len(stats):
                render_case(console, stats[int(k) - 1], cur)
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


def cmd_hwid(args) -> int:
    from .license import machine_id
    console.print(f"ID этого компьютера: [bold]{machine_id()}[/]")
    return 0


def cmd_activate(args) -> int:
    from .license import LicenseError, activate
    try:
        lic = activate(args.key)
    except LicenseError as e:
        console.print(f"[bold red]Ключ не принят:[/] {e}")
        return 3
    until = f"до {lic.expires:%d.%m.%Y}" if lic.expires else "бессрочно"
    console.print(f"[green]Активировано[/]: {lic.name}, {until}")
    return 0


def cmd_keygen(args) -> int:
    from .license import LicenseError, find_owner, issue
    priv = find_owner()
    if not priv:
        console.print("[bold red]Нет owner.key[/] рядом с программой: выдавать ключи может только владелец.")
        return 3
    try:
        key = issue(priv, args.name, hwid=None if args.any else args.hwid, days=args.days or None)
    except LicenseError as e:
        console.print(f"[bold red]{e}[/]")
        return 3
    console.print(key, soft_wrap=True, highlight=False)
    return 0


def cmd_gui(args) -> int:
    from .gui.app import run_gui
    return run_gui(port=args.port, open_window=not args.no_window)


def cmd_menu(args) -> int:
    from .app import menu
    return menu(console, main)


OPEN_COMMANDS = {"selftest", "hwid", "activate", "keygen", "gui"}  # gui сам показывает вход по ключу


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="HeadLessDROP", description="Монитор live-ленты дропов (только чтение)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("live", help="подключиться к ленте и показывать её (можно несколько --site)")
    s.add_argument("--site", required=True, action="append")
    s.add_argument("--db")
    s.add_argument("--no-window", action="store_true", help="не открывать окно сайта с панелью шансов (для WS-сайтов)")
    s.add_argument("--summary-every", type=float, default=600, help="как часто печатать сводку шансов, с")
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

    s = sub.add_parser("odds", help="шансы по кейсам по ленте (с проверкой, полная ли лента)")
    s.add_argument("--site", required=True)
    s.add_argument("--db")
    s.add_argument("--case", help="название кейса (или часть)")
    s.add_argument("--top", type=int, default=25)
    s.add_argument("--pick", action="store_true", help="после таблицы спросить номер кейса")
    s.set_defaults(func=cmd_odds)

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

    s = sub.add_parser("selftest", help="проверка работы: запись-пример, DOM-режим, сервер приложения")
    s.set_defaults(func=cmd_selftest)

    s = sub.add_parser("gui", help="окно приложения (то же, что запуск без аргументов)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-window", action="store_true", help="не открывать окно, только напечатать адрес")
    s.set_defaults(func=cmd_gui)

    s = sub.add_parser("menu", help="старое текстовое меню в консоли")
    s.set_defaults(func=cmd_menu)

    s = sub.add_parser("hwid", help="показать ID этого компьютера (для ключа)")
    s.set_defaults(func=cmd_hwid)

    s = sub.add_parser("activate", help="ввести ключ")
    s.add_argument("key")
    s.set_defaults(func=cmd_activate)

    s = sub.add_parser("keygen", help="выдать ключ (только владелец: нужен owner.key рядом с программой)")
    s.add_argument("--name", required=True, help="кому выдаётся (видно в водяном знаке)")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--hwid", help="ID компьютера покупателя")
    g.add_argument("--any", action="store_true", help="на любой компьютер")
    s.add_argument("--days", type=int, default=0, help="срок в днях, 0 — бессрочно")
    s.set_defaults(func=cmd_keygen)
    return p


def main(argv: list[str] | None = None) -> int:
    from .resources import ensure_workspace
    ensure_workspace()
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        argv = ["gui"]
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from . import license as lic_mod
    if args.cmd not in OPEN_COMMANDS and lic_mod.required():
        try:
            lic_mod.current()
        except lic_mod.LicenseError as e:
            console.print(f"[bold red]Нужен ключ:[/] {e}\nID этого компьютера: [bold]{lic_mod.machine_id()}[/]\n"
                          "Запустите HeadLessDROP.exe без параметров и введите ключ, "
                          "или: HeadLessDROP.exe activate <ключ>")
            return 3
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
