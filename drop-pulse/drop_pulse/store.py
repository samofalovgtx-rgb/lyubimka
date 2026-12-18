"""SQLite: таблицы drops и windows."""
from __future__ import annotations

import sqlite3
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
        self.db = sqlite3.connect(str(path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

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
