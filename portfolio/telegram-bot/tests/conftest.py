from datetime import datetime

import pytest

from barbershop.db import Database

# Вівторок, 22 грудня 2026 року; неділя цього тижня — 27 грудня.
TUESDAY = datetime(2026, 12, 22).date()
SATURDAY = datetime(2026, 12, 26).date()
SUNDAY = datetime(2026, 12, 27).date()


def at(day, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m)


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "test.db"))
    database.init()
    return database
