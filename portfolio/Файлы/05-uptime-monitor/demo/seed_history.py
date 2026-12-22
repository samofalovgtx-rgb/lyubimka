"""Fill the demo database with ~90 days of believable check history.

    python demo/seed_history.py                # writes demo/demo.db (overwrites it)
    python demo/seed_history.py --seed 7

A check every 5 minutes for each demo service, response times with a daily
rhythm and noise, single random failures (below the alert threshold) and a
few real incidents. The random generator is seeded, so the history is the
same every run (relative to the current date).
"""

from __future__ import annotations

import argparse
import math
import random
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from uptime import utf8_output  # noqa: E402
from uptime.checks import CheckResult  # noqa: E402
from uptime.config import load_config  # noqa: E402
from uptime.i18n import tr  # noqa: E402
from uptime.state import UP, ServiceState  # noqa: E402
from uptime.storage import Incident, Storage  # noqa: E402

STEP = timedelta(minutes=5)
DAYS = 90

# base response time (ms) and the day the service was added (days ago)
PROFILES = {
    "Сайт магазину": (168, DAYS),
    "API каталогу": (92, DAYS),
    "Сторінка оплати": (236, DAYS),
    "Адмін-панель": (305, DAYS),
    "Зображення товарів": (41, 61),
}

# service, days ago, local start time, duration in minutes, error key, extra
INCIDENTS = [
    ("Сторінка оплати", 4, time(19, 42), 23, "err_status", {"got": 502}),
    ("API каталогу", 17, time(3, 10), 9, "err_timeout", {}),
    ("Зображення товарів", 33, time(14, 20), 14, "err_status", {"got": 503}),
    ("Сайт магазину", 38, time(11, 5), 41, "err_keyword", {}),
    ("Адмін-панель", 52, time(1, 30), 130, "err_connect", {"detail": "Connection refused"}),
    ("Сторінка оплати", 86, time(21, 15), 6, "err_status", {"got": 500}),
]
SLOW_DAYS = {("API каталогу", 26): 2.6, ("Сайт магазину", 9): 1.5}
SINGLE_FAIL_P = 1 / 3500


def response_ms(rng: random.Random, base: float, at_local: datetime, slow: float) -> float:
    hour = at_local.hour + at_local.minute / 60
    daily = 1 + 0.22 * math.sin(2 * math.pi * (hour - 14) / 24)  # busier in the evening
    weekend = 1.08 if at_local.weekday() >= 5 else 1.0
    spike = 2.4 if rng.random() < 0.008 else 1.0
    value = base * daily * weekend * slow * spike * rng.lognormvariate(0, 0.16)
    return round(max(8.0, value), 1)


def seed(config_path: Path, db_path: Path, rng_seed: int = 42, now: datetime | None = None) -> dict[str, int]:
    cfg = load_config(config_path)
    tz = cfg.tz()
    lang = cfg.lang
    rng = random.Random(rng_seed)
    now = now or datetime.now(timezone.utc)
    end = now - timedelta(minutes=1)
    today = now.astimezone(tz).date()

    try:
        db_path.unlink(missing_ok=True)
    except PermissionError:  # Windows does not delete a file that another program has open
        raise SystemExit(f"{db_path.name} зайнята: зупиніть monitor.py, який з нею працює (Ctrl+C), і повторіть.")
    counts: dict[str, int] = {}
    with Storage(db_path) as storage:
        for service in cfg.services:
            base, days_back = PROFILES.get(service.name, (150, DAYS))
            start_day = today - timedelta(days=min(days_back, DAYS) - 1)
            start = datetime.combine(start_day, time(0, 0), tzinfo=tz).astimezone(timezone.utc)
            windows = []
            for name, ago, at, minutes, key, extra in INCIDENTS:
                if name != service.name:
                    continue
                local_start = datetime.combine(today - timedelta(days=ago), at, tzinfo=tz)
                kwargs = dict(extra)
                if key == "err_status":
                    kwargs["expected"] = ", ".join(map(str, service.expected_status))
                if key == "err_timeout":
                    kwargs["seconds"] = f"{service.timeout:g}"
                if key == "err_keyword":
                    kwargs["keyword"] = service.keyword or ""
                windows.append((local_start, local_start + timedelta(minutes=minutes), tr(lang, key, **kwargs), extra.get("got")))

            results: list[CheckResult] = []
            incidents: list[Incident] = []
            open_incident: dict | None = None
            t = start + timedelta(seconds=rng.uniform(0, 40))
            while t <= end:
                at = t + timedelta(seconds=rng.uniform(-3, 3))
                local = at.astimezone(tz)
                window = next((w for w in windows if w[0] <= local < w[1]), None)
                if window:
                    status = window[3]
                    ms = round(rng.uniform(4, 30), 1) if status else None
                    results.append(CheckResult(service.name, at, False, status, ms, window[2]))
                    if open_incident is None:
                        open_incident = {"start": at, "error": window[2]}
                elif rng.random() < SINGLE_FAIL_P:
                    error = tr(lang, "err_timeout", seconds=f"{service.timeout:g}")
                    results.append(CheckResult(service.name, at, False, None, None, error))
                else:
                    if open_incident:
                        incidents.append(Incident(service.name, open_incident["start"], at, open_incident["error"]))
                        open_incident = None
                    slow = SLOW_DAYS.get((service.name, (today - local.date()).days), 1.0)
                    results.append(
                        CheckResult(service.name, at, True, 200, response_ms(rng, base, local, slow), None)
                    )
                t += STEP
            storage.add_checks(results)
            storage.add_incidents(incidents)
            storage.save_state(service.name, ServiceState(status=UP), results[-1].checked_at)
            counts[service.name] = len(results)
    return counts


def main() -> None:
    utf8_output()
    p = argparse.ArgumentParser(description="Seed demo history into SQLite")
    p.add_argument("--config", default=str(HERE / "sites.demo.json"))
    p.add_argument("--db", default=str(HERE / "demo.db"))
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()
    counts = seed(Path(args.config), Path(args.db), args.seed)
    total = sum(counts.values())
    print(f"Записано {total} перевірок за {DAYS} днів у {args.db}")
    for name, n in counts.items():
        print(f"  {name}: {n}")


if __name__ == "__main__":
    main()
