"""The whole demo in one command (about 40 seconds, localhost only).

    python demo/run_demo.py

1. starts the demo services (demo_server.py) in the background;
2. fills demo/demo.db with 90 days of history (seed_history.py);
3. runs monitor.py with 5-second checks;
4. makes the catalogue API slow for a while, then breaks the checkout page
   (HTTP 503) and brings it back, so you see a DOWN alert and a recovery alert;
5. writes the status page to demo/status.html.

Telegram is off here (--no-telegram); alerts are printed to the console.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

try:
    import demo_server  # noqa: E402
    from seed_history import seed  # noqa: E402
    from uptime import utf8_output  # noqa: E402
except ModuleNotFoundError as exc:
    sys.exit(f"Не знайдено модуль {exc.name}. Спершу встановіть залежності: pip install -r requirements-dev.txt")

# seconds after the monitor starts -> (service, mode)
SCENARIO = [
    (3, "api", "slow"),
    (13, "api", "up"),
    (9, "checkout", "down"),
    (24, "checkout", "up"),
]
RUN_FOR = 34


def flip(service: str, mode: str) -> None:
    with urlopen(f"http://127.0.0.1:8765/_demo/set?service={service}&mode={mode}", timeout=5):
        pass


def main() -> int:
    utf8_output()
    p = argparse.ArgumentParser(description="Run the full uptime demo")
    p.add_argument("--color", choices=["auto", "always", "never"], default="auto")
    args = p.parse_args()

    servers = demo_server.serve()
    print("[demo] сервіси Обжар запущено на localhost:8765 і :8766", flush=True)
    counts = seed(HERE / "sites.demo.json", HERE / "demo.db")
    print(f"[demo] історія за 90 днів: {sum(counts.values())} перевірок у demo/demo.db", flush=True)

    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(
        [
            sys.executable, str(ROOT / "monitor.py"),
            "--config", str(HERE / "sites.demo.json"),
            "--db", str(HERE / "demo.db"),
            "--env", str(HERE / "no.env"),
            "--no-telegram",
            "--status-page", str(HERE / "status.html"),
            "--page-every", "300",
            "--run-for", str(RUN_FOR),
            "--color", args.color,
        ],
        cwd=ROOT,
        env=env,
    )
    started = time.monotonic()
    try:
        for at, service, mode in sorted(SCENARIO):
            time.sleep(max(0.0, at - (time.monotonic() - started)))
            flip(service, mode)
        proc.wait(timeout=RUN_FOR + 30)
    except KeyboardInterrupt:
        print("[demo] зупинено.", flush=True)
        return 130
    finally:
        if proc.poll() is None:
            proc.terminate()
        for srv in servers:
            srv.shutdown()
    if proc.returncode:
        print(f"[demo] монітор завершився з помилкою (код {proc.returncode}), дивіться повідомлення вище.", flush=True)
        return proc.returncode
    page = HERE / "status.html"
    try:
        shown = page.relative_to(Path.cwd().resolve())
    except ValueError:
        shown = page
    print(f"[demo] готово. Відкрийте {shown} у браузері.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
