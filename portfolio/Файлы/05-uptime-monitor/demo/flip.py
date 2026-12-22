"""Switch a demo service between working and broken.

    python demo/flip.py checkout down
    python demo/flip.py checkout up
    python demo/flip.py            # show current modes

Services: shop, api, checkout, admin, img
Modes:    up, down (503), error (500), slow (1.8 s), timeout (10 s), wrong (no keyword)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uptime import utf8_output  # noqa: E402

BASE = "http://127.0.0.1:8765/_demo"


def main(argv: list[str]) -> int:
    utf8_output()
    if len(argv) == 2:
        url = f"{BASE}/set?{urlencode({'service': argv[0], 'mode': argv[1]})}"
    elif not argv:
        url = f"{BASE}/state"
    else:
        print(__doc__)
        return 2
    try:
        with urlopen(url, timeout=5) as resp:
            state = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        print(exc.read().decode("utf-8", "replace"))
        return 1
    except URLError as exc:
        print(f"Демо-сервер не відповідає ({exc.reason}). Запустіть: python demo/demo_server.py")
        return 1
    for name, mode in state.items():
        print(f"{name:9} {mode}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
