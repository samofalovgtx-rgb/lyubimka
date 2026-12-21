"""SQLite storage: check history, incidents and the current state of each service."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .checks import CheckResult
from .state import ServiceState

SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY,
    service TEXT NOT NULL,
    checked_at TEXT NOT NULL,          -- UTC, 'YYYY-MM-DD HH:MM:SS'
    ok INTEGER NOT NULL,
    status_code INTEGER,
    response_ms REAL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS checks_service_time ON checks (service, checked_at);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY,
    service TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,                     -- NULL while the incident is ongoing
    error TEXT
);
CREATE INDEX IF NOT EXISTS incidents_start ON incidents (started_at);

CREATE TABLE IF NOT EXISTS service_state (
    service TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    fail_streak INTEGER NOT NULL DEFAULT 0,
    first_fail_at TEXT,
    down_since TEXT,
    last_error TEXT,
    last_checked_at TEXT,
    cert_expires TEXT,
    cert_checked_at TEXT,
    cert_warned_on TEXT
);
"""

TS_FORMAT = "%Y-%m-%d %H:%M:%S"


def to_db(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).strftime(TS_FORMAT)


def from_db(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, TS_FORMAT).replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Incident:
    service: str
    started_at: datetime
    ended_at: datetime | None
    error: str | None


@dataclass(frozen=True)
class CheckRow:
    checked_at: datetime
    ok: bool
    response_ms: float | None


@dataclass(frozen=True)
class CertInfo:
    expires: datetime | None
    checked_at: datetime | None
    warned_on: str | None


class Storage:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- checks -----------------------------------------------------------

    def add_check(self, result: CheckResult) -> None:
        self.add_checks([result])

    def add_checks(self, results: Iterable[CheckResult]) -> None:
        self.conn.executemany(
            "INSERT INTO checks (service, checked_at, ok, status_code, response_ms, error)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (r.service, to_db(r.checked_at), int(r.ok), r.status_code, r.response_ms, r.error)
                for r in results
            ],
        )
        self.conn.commit()

    def checks_between(self, service: str, start: datetime, end: datetime) -> list[CheckRow]:
        rows = self.conn.execute(
            "SELECT checked_at, ok, response_ms FROM checks"
            " WHERE service = ? AND checked_at >= ? AND checked_at <= ? ORDER BY checked_at",
            (service, to_db(start), to_db(end)),
        ).fetchall()
        return [CheckRow(from_db(ts), bool(ok), ms) for ts, ok, ms in rows]  # type: ignore[arg-type]

    def last_check(self, service: str) -> CheckResult | None:
        row = self.conn.execute(
            "SELECT checked_at, ok, status_code, response_ms, error FROM checks"
            " WHERE service = ? ORDER BY checked_at DESC, id DESC LIMIT 1",
            (service,),
        ).fetchone()
        if not row:
            return None
        return CheckResult(service, from_db(row[0]), bool(row[1]), row[2], row[3], row[4])  # type: ignore[arg-type]

    # --- incidents --------------------------------------------------------

    def open_incident(self, service: str, started_at: datetime, error: str | None) -> None:
        self.conn.execute(
            "INSERT INTO incidents (service, started_at, error) VALUES (?, ?, ?)",
            (service, to_db(started_at), error),
        )
        self.conn.commit()

    def close_incident(self, service: str, ended_at: datetime) -> None:
        self.conn.execute(
            "UPDATE incidents SET ended_at = ? WHERE service = ? AND ended_at IS NULL",
            (to_db(ended_at), service),
        )
        self.conn.commit()

    def add_incidents(self, incidents: Iterable[Incident]) -> None:
        self.conn.executemany(
            "INSERT INTO incidents (service, started_at, ended_at, error) VALUES (?, ?, ?, ?)",
            [(i.service, to_db(i.started_at), to_db(i.ended_at), i.error) for i in incidents],
        )
        self.conn.commit()

    def incidents_since(self, start: datetime) -> list[Incident]:
        rows = self.conn.execute(
            "SELECT service, started_at, ended_at, error FROM incidents"
            " WHERE ended_at IS NULL OR ended_at >= ? ORDER BY started_at DESC",
            (to_db(start),),
        ).fetchall()
        return [Incident(s, from_db(a), from_db(b), e) for s, a, b, e in rows]  # type: ignore[arg-type]

    # --- state ------------------------------------------------------------

    def load_state(self, service: str) -> ServiceState:
        row = self.conn.execute(
            "SELECT status, fail_streak, first_fail_at, down_since, last_error"
            " FROM service_state WHERE service = ?",
            (service,),
        ).fetchone()
        if not row:
            return ServiceState()
        return ServiceState(row[0], row[1], from_db(row[2]), from_db(row[3]), row[4])

    def save_state(self, service: str, state: ServiceState, checked_at: datetime | None = None) -> None:
        self.conn.execute(
            "INSERT INTO service_state (service, status, fail_streak, first_fail_at, down_since,"
            " last_error, last_checked_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(service) DO UPDATE SET status = excluded.status,"
            " fail_streak = excluded.fail_streak, first_fail_at = excluded.first_fail_at,"
            " down_since = excluded.down_since, last_error = excluded.last_error,"
            " last_checked_at = COALESCE(excluded.last_checked_at, service_state.last_checked_at)",
            (
                service,
                state.status,
                state.fail_streak,
                to_db(state.first_fail_at),
                to_db(state.down_since),
                state.last_error,
                to_db(checked_at),
            ),
        )
        self.conn.commit()

    def load_cert(self, service: str) -> CertInfo:
        row = self.conn.execute(
            "SELECT cert_expires, cert_checked_at, cert_warned_on FROM service_state WHERE service = ?",
            (service,),
        ).fetchone()
        if not row:
            return CertInfo(None, None, None)
        return CertInfo(from_db(row[0]), from_db(row[1]), row[2])

    def save_cert(
        self, service: str, expires: datetime, checked_at: datetime, warned_on: str | None
    ) -> None:
        self.conn.execute(
            "INSERT INTO service_state (service, status, cert_expires, cert_checked_at, cert_warned_on)"
            " VALUES (?, 'unknown', ?, ?, ?) ON CONFLICT(service) DO UPDATE SET"
            " cert_expires = excluded.cert_expires, cert_checked_at = excluded.cert_checked_at,"
            " cert_warned_on = COALESCE(excluded.cert_warned_on, service_state.cert_warned_on)",
            (service, to_db(expires), to_db(checked_at), warned_on),
        )
        self.conn.commit()
