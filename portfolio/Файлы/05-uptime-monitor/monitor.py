"""Website monitoring with Telegram alerts.

    python monitor.py                     # check in a loop (Ctrl+C to stop)
    python monitor.py --once              # one round, for cron / Task Scheduler
    python monitor.py --status-page status.html

Settings: sites.json (list of services) and .env (Telegram token and chat id).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from uptime import utf8_output
from uptime.alerts import ConsoleNotifier, MultiNotifier, Notifier, TelegramNotifier
from uptime.config import ConfigError, load_config
from uptime.i18n import count, tr
from uptime.runner import Console, Monitor
from uptime.storage import Storage

HERE = Path(__file__).resolve().parent


def shown_path(path: Path) -> str:
    """Path relative to the current folder when it is inside it, otherwise absolute."""
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path.resolve())


def load_env(path: Path) -> None:
    """Read KEY=VALUE lines from .env (python-dotenv if installed, else a tiny parser)."""
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(path)
        return
    except ImportError:
        pass
    for raw in path.read_text(encoding="utf-8-sig").splitlines():  # -sig: Notepad may put a BOM first
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def seconds(text: str) -> float:
    value = float(text)
    if not value > 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Uptime monitor: HTTP checks, alerts, status page")
    p.add_argument("--config", default=str(HERE / "sites.json"), help="sites.json or sites.yaml")
    p.add_argument("--db", default=str(HERE / "monitor.db"), help="SQLite database file")
    p.add_argument("--env", default=str(HERE / ".env"), help="file with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")
    p.add_argument("--once", action="store_true", help="check every service once and exit")
    p.add_argument("--no-telegram", action="store_true", help="print alerts only, do not send them")
    p.add_argument("--status-page", metavar="FILE", help="also write a static status page to FILE")
    p.add_argument("--page-every", type=seconds, default=60, help="seconds between status page rebuilds (loop mode)")
    p.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    p.add_argument("--quiet", action="store_true", help="print alerts only, not every check")
    p.add_argument("--run-for", type=seconds, metavar="SECONDS", help="stop the loop after SECONDS (demos, tests)")
    return p.parse_args(argv)


def use_color(mode: str) -> bool:
    if mode == "always":
        return True
    if mode == "never" or os.environ.get("NO_COLOR") or sys.stdout is None:
        return False  # sys.stdout is None under pythonw.exe (Task Scheduler without a window)
    if os.name == "nt":
        os.system("")  # turns on ANSI colours in the classic Windows console
    return sys.stdout.isatty()


def build_notifier(lang: str, console: Console, no_telegram: bool, color: bool) -> Notifier:
    notifiers: list[Notifier] = [ConsoleNotifier(console.stream, tr(lang, "con_alert"), color)]
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if no_telegram:
        console.line(tr(lang, "con_telegram_off", reason=tr(lang, "con_telegram_flag")))
    elif token and chat_id:
        notifiers.append(
            TelegramNotifier(
                token,
                chat_id,
                on_error=lambda msg: console.line(tr(lang, "con_telegram_failed", detail=msg)),
            )
        )
        console.line(tr(lang, "con_telegram_on", chat=chat_id))
    else:
        console.line(tr(lang, "con_telegram_off", reason=tr(lang, "con_telegram_no_env")))
    return MultiNotifier(notifiers)


async def main_async(args: argparse.Namespace) -> int:
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Помилка в налаштуваннях: {exc}", file=sys.stderr)
        return 2
    load_env(Path(args.env))
    color = use_color(args.color)
    console = Console(cfg, color=color, quiet=args.quiet)
    db_path = Path(args.db)
    services = count(cfg.lang, "n_services", len(cfg.services))
    console.line(console.paint(tr(cfg.lang, "con_start", count=services, db=db_path.name), "dim"))
    notifier = build_notifier(cfg.lang, console, args.no_telegram, color)
    page = Path(args.status_page) if args.status_page else None
    with Storage(db_path) as storage:
        monitor = Monitor(cfg, storage, notifier, console, status_page=page)
        if args.once:
            results = await monitor.run_once()
            if monitor.page_written:
                console.line(tr(cfg.lang, "con_page", path=shown_path(page)))
            return 0 if all(r.ok for r in results) else 1
        try:
            await asyncio.wait_for(monitor.run_forever(page_every=args.page_every), timeout=args.run_for)
        except asyncio.TimeoutError:
            if monitor.write_page():
                console.line(tr(cfg.lang, "con_page", path=shown_path(page)))
    return 0


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    args = parse_args(argv)
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        print(tr("uk", "con_stopped"))
        return 0


if __name__ == "__main__":
    sys.exit(main())
