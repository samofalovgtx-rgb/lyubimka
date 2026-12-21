"""Build a static status page (status.html) from the monitor's SQLite database.

    python make_status_page.py
    python make_status_page.py --config demo/sites.demo.json --db demo/demo.db --out demo/status.html
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from uptime.config import ConfigError, load_config
from uptime.statuspage import write_status_page
from uptime.storage import Storage

HERE = Path(__file__).resolve().parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Generate status.html from monitor.db")
    p.add_argument("--config", default=str(HERE / "sites.json"))
    p.add_argument("--db", default=str(HERE / "monitor.db"))
    p.add_argument("--out", default=str(HERE / "status.html"))
    p.add_argument("--now", help="pretend it is this moment (ISO 8601, e.g. 2026-12-21T14:00:00+02:00)")
    args = p.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Помилка в налаштуваннях: {exc}", file=sys.stderr)
        return 2
    if not Path(args.db).exists():
        print(f"Базу не знайдено: {args.db}. Спершу запустіть monitor.py.", file=sys.stderr)
        return 2
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=cfg.tz())
    with Storage(args.db) as storage:
        out = write_status_page(cfg, storage, args.out, now)
    print(f"Готово: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
