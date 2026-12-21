"""Кроки запису: який текст і яку клавіатуру показати на кожному кроці.

Модуль не надсилає повідомлень, лише готує вміст. Його використовують
обробники Telegram і скрипт, що генерує прев'ю чату.
"""

from __future__ import annotations

from datetime import date, datetime

from aiogram.types import InlineKeyboardMarkup

from . import catalog, keyboards, texts
from .booking import free_slots, is_working_day, upcoming_days
from .db import Database

# Порядок кроків і ключ, який зберігає вибір на кожному кроці.
STEPS = ["service", "master", "day", "time", "confirm"]
KEYS = ["service", "master", "day", "start"]

Screen = tuple[str, InlineKeyboardMarkup]


def keys_before(step: str) -> list[str]:
    return KEYS[: STEPS.index(step)]


def slots_for(data: dict, day: date, db: Database, now: datetime) -> list[datetime]:
    service = catalog.SERVICES[data["service"]]
    busy = db.busy_intervals(data["master"], day)
    return free_slots(day, service.duration, busy, now)


def day_options(data: dict, db: Database, now: datetime) -> list[tuple[date, bool]]:
    options = []
    for day in upcoming_days(now.date()):
        has_slots = is_working_day(day) and bool(slots_for(data, day, db, now))
        options.append((day, has_slots))
    return options


def render(step: str, data: dict, db: Database, now: datetime) -> Screen:
    if step == "service":
        return texts.step_service(), keyboards.services()
    if step == "master":
        return texts.step_master(data), keyboards.masters()
    if step == "day":
        return texts.step_day(data), keyboards.days(day_options(data, db, now), now.date())
    if step == "time":
        slots = slots_for(data, date.fromisoformat(data["day"]), db, now)
        return texts.step_time(data, bool(slots)), keyboards.times(slots)
    if step == "confirm":
        return texts.confirm(data, datetime.fromisoformat(data["start"])), keyboards.confirm()
    raise ValueError(step)
