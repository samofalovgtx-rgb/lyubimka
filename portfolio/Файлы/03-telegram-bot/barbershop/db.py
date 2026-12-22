"""Збереження записів у SQLite.

Час зберігається як місцевий час барбершопу (TZ з налаштувань) у форматі
"YYYY-MM-DD HH:MM". Такі рядки правильно порівнюються й сортуються в SQL.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from . import catalog
from .booking import Booking, Interval, is_slot_free, select_due_reminders

FMT = "%Y-%m-%d %H:%M"

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL,
    user_name    TEXT    NOT NULL DEFAULT '',
    service_code TEXT    NOT NULL,
    master_code  TEXT    NOT NULL,
    start_at     TEXT    NOT NULL,
    end_at       TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'active',
    reminded     INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_master_start ON bookings (master_code, start_at);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings (user_id, start_at);
"""


class SlotTakenError(Exception):
    """Обраний час уже зайнятий (наприклад, хтось записався на секунду раніше)."""


def _fmt(dt: datetime) -> str:
    return dt.strftime(FMT)


def _parse(value: str) -> datetime:
    return datetime.strptime(value, FMT)


def _row_to_booking(row: sqlite3.Row) -> Booking:
    return Booking(
        id=row["id"],
        user_id=row["user_id"],
        user_name=row["user_name"],
        service_code=row["service_code"],
        master_code=row["master_code"],
        start=_parse(row["start_at"]),
        end=_parse(row["end_at"]),
        status=row["status"],
        reminded=bool(row["reminded"]),
        created_at=_parse(row["created_at"]),
    )


class Database:
    def __init__(self, path: str):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        # isolation_level=None: транзакціями керуємо самі (BEGIN IMMEDIATE нижче).
        conn = sqlite3.connect(self.path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def init(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)  # наприклад, DB_PATH=data/bookings.db
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    # --- читання -----------------------------------------------------------

    def get(self, booking_id: int) -> Booking | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        return _row_to_booking(row) if row else None

    @staticmethod
    def _busy(conn: sqlite3.Connection, master_code: str, day: date) -> list[Interval]:
        day_start = datetime.combine(day, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        rows = conn.execute(
            "SELECT start_at, end_at FROM bookings "
            "WHERE master_code = ? AND status = 'active' AND start_at < ? AND end_at > ? "
            "ORDER BY start_at",
            (master_code, _fmt(day_end), _fmt(day_start)),
        ).fetchall()
        return [(_parse(r["start_at"]), _parse(r["end_at"])) for r in rows]

    def busy_intervals(self, master_code: str, day: date) -> list[Interval]:
        """Зайняті проміжки майстра в цей день (лише активні записи)."""
        with closing(self._connect()) as conn:
            return self._busy(conn, master_code, day)

    def user_upcoming(self, user_id: int, now: datetime) -> list[Booking]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE user_id = ? AND status = 'active' AND start_at > ? "
                "ORDER BY start_at",
                (user_id, _fmt(now)),
            ).fetchall()
        return [_row_to_booking(r) for r in rows]

    def bookings_on_day(self, day: date) -> list[Booking]:
        day_start = datetime.combine(day, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE status = 'active' AND start_at >= ? AND start_at < ? "
                "ORDER BY start_at, master_code",
                (_fmt(day_start), _fmt(day_end)),
            ).fetchall()
        return [_row_to_booking(r) for r in rows]

    def due_reminders(self, now: datetime) -> list[Booking]:
        """Записи, яким саме час надіслати нагадування."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE status = 'active' AND reminded = 0 AND start_at > ?",
                (_fmt(now),),
            ).fetchall()
        return select_due_reminders([_row_to_booking(r) for r in rows], now)

    # --- зміни -------------------------------------------------------------

    def create_booking(
        self,
        *,
        user_id: int,
        user_name: str,
        service_code: str,
        master_code: str,
        start: datetime,
        now: datetime,
    ) -> Booking:
        """Зберегти запис. Якщо час уже зайняли, кидає SlotTakenError.

        Перевірка й вставка йдуть в одній транзакції BEGIN IMMEDIATE, тож двоє
        людей не зможуть одночасно записатися до одного майстра на один час.
        """
        service = catalog.SERVICES[service_code]
        if master_code not in catalog.MASTERS:
            raise KeyError(master_code)
        end = start + timedelta(minutes=service.duration)

        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                busy = self._busy(conn, master_code, start.date())
                if not is_slot_free(start, service.duration, busy):
                    raise SlotTakenError
                cur = conn.execute(
                    "INSERT INTO bookings "
                    "(user_id, user_name, service_code, master_code, start_at, end_at, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_id, user_name, service_code, master_code, _fmt(start), _fmt(end), _fmt(now)),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            booking_id = cur.lastrowid
        booking = self.get(booking_id)
        assert booking is not None
        return booking

    def cancel_booking(self, booking_id: int, user_id: int | None = None) -> Booking | None:
        """Скасувати активний запис. Якщо передано user_id, скасувати можна лише свій.

        Повертає скасований запис або None, якщо скасовувати нічого.
        """
        query = "UPDATE bookings SET status = 'cancelled' WHERE id = ? AND status = 'active'"
        params: tuple = (booking_id,)
        if user_id is not None:
            query += " AND user_id = ?"
            params = (booking_id, user_id)
        with closing(self._connect()) as conn:
            changed = conn.execute(query, params).rowcount
        return self.get(booking_id) if changed else None

    def mark_reminded(self, booking_id: int) -> None:
        with closing(self._connect()) as conn:
            conn.execute("UPDATE bookings SET reminded = 1 WHERE id = ?", (booking_id,))
