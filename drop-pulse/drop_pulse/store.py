"""SQLite: таблицы drops и windows."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Iterable

from .model import Drop

SCHEMA = """
CREATE TABLE IF NOT EXISTS drops(
    id        INTEGER PRIMARY KEY,
    uid       TEXT UNIQUE,
    ts        REAL NOT NULL,
    source    TEXT NOT NULL,
    kind      TEXT NOT NULL,
    case_name TEXT,
    item      TEXT NOT NULL,
    price     REAL,
    rarity    TEXT
);
CREATE INDEX IF NOT EXISTS drops_src_ts ON drops(source, ts);
CREATE TABLE IF NOT EXISTS windows(
    source     TEXT NOT NULL,
    ts         REAL NOT NULL,
    n          INTEGER,
    tempo      REAL,
    value_rate REAL,
    high_share REAL,
    max_drop   REAL,
    score      REAL,
    level      TEXT,
    PRIMARY KEY(source, ts)
);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=30)
        self._init()

    def _init(self, tries: int = 60) -> None:
        """Базу одновременно открывают лента (пишет) и окно приложения (читает, из нескольких потоков).

        Перевод новой базы в WAL требует монопольного доступа, и SQLite при этом не ждёт, а сразу
        отвечает «database is locked». Поэтому повторяем: режим WAL запоминается в файле, второй раз
        он уже не переключается.
        """
        for attempt in range(tries):
            try:
                if self.db.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                    self.db.execute("PRAGMA journal_mode=WAL")
                self.db.execute("PRAGMA synchronous=NORMAL")
                self.db.executescript(SCHEMA)
                return
            except sqlite3.OperationalError as e:
                text = str(e).lower()
                if ("locked" not in text and "busy" not in text) or attempt == tries - 1:
                    raise
                time.sleep(min(0.5, 0.02 * (attempt + 1)))

    def add_drops(self, drops: Iterable[Drop]) -> list[Drop]:
        """Пишет события, возвращает только новые (повторы по uid отбрасываются)."""
        new: list[Drop] = []
        cur = self.db.cursor()
        for d in drops:
            cur.execute(
                "INSERT OR IGNORE INTO drops(uid, ts, source, kind, case_name, item, price, rarity)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (d.uid, d.ts, d.source, d.kind, d.case, d.item, d.price, d.rarity),
            )
            if cur.rowcount:
                new.append(d)
        self.db.commit()
        return new

    def drops(self, source: str, since: float | None = None, until: float | None = None,
              kind: str | None = None) -> list[Drop]:
        q = "SELECT ts, source, kind, case_name, item, price, rarity, uid FROM drops WHERE source=?"
        args: list = [source]
        if since is not None:
            q += " AND ts>=?"
            args.append(since)
        if until is not None:
            q += " AND ts<=?"
            args.append(until)
        if kind is not None:
            q += " AND kind=?"
            args.append(kind)
        q += " ORDER BY ts, id"
        return [Drop(*row) for row in self.db.execute(q, args)]

    def kinds(self, source: str) -> dict[str, dict]:
        """Сводка по типам событий: {kind: {n, first, last}} — сколько и за какой период накоплено."""
        q = "SELECT kind, COUNT(*), MIN(ts), MAX(ts) FROM drops WHERE source=? GROUP BY kind"
        return {k: {"n": n, "first": a, "last": b} for k, n, a, b in self.db.execute(q, (source,))}

    def count(self, source: str) -> int:
        return self.db.execute("SELECT COUNT(*) FROM drops WHERE source=?", (source,)).fetchone()[0]

    def save_window(self, source: str, ts: float, n: int, tempo: float, value_rate: float,
                    high_share: float | None, max_drop: float | None, score: float | None,
                    level: str | None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO windows VALUES (?,?,?,?,?,?,?,?,?)",
            (source, ts, n, tempo, value_rate, high_share, max_drop, score, level),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()
