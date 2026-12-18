"""Воспроизведение записи из fixtures/*.jsonl, без сети.

Формат файла: первая строка {"meta": {...}}, дальше {"t": <unix>, "d": "<кадр>"}.
"""
from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path
from typing import AsyncIterator, Iterator

from ..model import RawMessage


def open_text(path: str | Path, mode: str = "rt"):
    """Открывает .jsonl или .jsonl.gz как текст."""
    path = Path(path)
    if path.name.endswith(".gz"):
        return gzip.open(path, mode, encoding="utf-8")
    return path.open(mode.replace("t", ""), encoding="utf-8")


def read_fixture(path: str | Path) -> Iterator[RawMessage]:
    with open_text(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if "meta" in rec:
                continue
            yield RawMessage(float(rec["t"]), rec["d"])


def read_meta(path: str | Path) -> dict:
    with open_text(path) as f:
        first = f.readline()
    try:
        return json.loads(first).get("meta", {})
    except ValueError:
        return {}


class ReplaySource:
    def __init__(self, path: str | Path, speed: float = 20.0, max_gap: float = 5.0):
        self.path = Path(path)
        self.speed = speed
        self.max_gap = max_gap
        self.connected = True
        self.reconnects = 0
        self.last_message_at: float | None = None

    async def messages(self) -> AsyncIterator[RawMessage]:
        prev = None
        for msg in read_fixture(self.path):
            if self.speed > 0 and prev is not None and msg.t > prev:
                await asyncio.sleep(min((msg.t - prev) / self.speed, self.max_gap))
            prev = msg.t
            self.last_message_at = msg.t
            yield msg
        self.connected = False
