from datetime import datetime, timedelta

import pytest

from barbershop.booking import Booking
from barbershop.db import Database

# Вівторок, 22 грудня 2026 року; неділя цього тижня — 27 грудня.
TUESDAY = datetime(2026, 12, 22).date()
SATURDAY = datetime(2026, 12, 26).date()
SUNDAY = datetime(2026, 12, 27).date()


def at(day, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m)


def make_booking(start: datetime, **kw) -> Booking:
    """Запис без бази даних: для перевірки чистої логіки й текстів."""
    defaults = dict(
        id=1,
        user_id=100,
        user_name="Клієнт",
        service_code="haircut",
        master_code="andrii",
        start=start,
        end=start + timedelta(minutes=45),
        status="active",
        reminded=False,
        created_at=start - timedelta(days=1),
    )
    defaults.update(kw)
    return Booking(**defaults)


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    database.init()
    return database
