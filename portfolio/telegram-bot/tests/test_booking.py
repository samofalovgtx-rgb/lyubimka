"""Чиста логіка розкладу: без Telegram і без бази даних."""

from datetime import datetime, timedelta

import pytest

from barbershop.booking import (
    Booking,
    free_slots,
    is_working_day,
    needs_reminder,
    overlaps,
    select_due_reminders,
    upcoming_days,
    working_window,
)
from conftest import SATURDAY, SUNDAY, TUESDAY, at

YESTERDAY_EVENING = at(TUESDAY - timedelta(days=1), "21:00")


def times(slots):
    return [s.strftime("%H:%M") for s in slots]


# --- генерація слотів ------------------------------------------------------------------


def test_weekday_slots_cover_working_hours():
    slots = times(free_slots(TUESDAY, 45, busy=[], now=YESTERDAY_EVENING))
    assert slots[0] == "10:00"
    assert slots[-1] == "19:00"  # 19:00–19:45, ще до закриття о 20:00
    assert len(slots) == 19  # кожні 30 хвилин


def test_long_service_must_end_before_closing():
    slots = times(free_slots(TUESDAY, 75, busy=[], now=YESTERDAY_EVENING))
    assert slots[-1] == "18:30"  # 18:30–19:45
    assert "19:00" not in slots  # 19:00–20:15 вже після закриття


def test_saturday_closes_earlier():
    slots = times(free_slots(SATURDAY, 45, busy=[], now=YESTERDAY_EVENING))
    assert slots[0] == "10:00"
    assert slots[-1] == "17:00"  # субота до 18:00


# --- неділя --------------------------------------------------------------------------------


def test_sunday_is_closed():
    assert not is_working_day(SUNDAY)
    assert working_window(SUNDAY) is None
    assert free_slots(SUNDAY, 30, busy=[], now=YESTERDAY_EVENING) == []


def test_upcoming_days_are_seven_days_from_today():
    days = upcoming_days(at(TUESDAY, "09:00").date())
    assert len(days) == 7
    assert days[0] == TUESDAY
    assert SUNDAY in days  # неділю показуємо, але як «вихідний»
    assert [is_working_day(d) for d in days].count(False) == 1


# --- перетини із зайнятим часом -------------------------------------------------------------


@pytest.mark.parametrize(
    "a, b, expected",
    [
        (("10:00", "10:45"), ("10:45", "11:30"), False),  # один за одним, без перетину
        (("10:45", "11:30"), ("10:00", "10:45"), False),
        (("10:00", "10:45"), ("10:30", "11:00"), True),  # частковий перетин
        (("10:00", "12:00"), ("10:30", "11:00"), True),  # один усередині іншого
        (("10:00", "10:30"), ("10:00", "10:30"), True),  # однаковий час
        (("09:00", "09:30"), ("10:00", "10:30"), False),
    ],
    ids=["back-to-back", "back-to-back-reversed", "partial", "inside", "same-time", "apart"],
)
def test_overlaps(a, b, expected):
    assert overlaps(at(TUESDAY, a[0]), at(TUESDAY, a[1]), at(TUESDAY, b[0]), at(TUESDAY, b[1])) is expected


def test_busy_time_removes_conflicting_slots():
    busy = [(at(TUESDAY, "12:00"), at(TUESDAY, "13:15"))]
    slots = times(free_slots(TUESDAY, 45, busy=busy, now=YESTERDAY_EVENING))
    assert "11:00" in slots  # 11:00–11:45, закінчується до 12:00
    for taken in ["11:30", "12:00", "12:30", "13:00"]:
        assert taken not in slots
    assert "13:30" in slots  # після 13:15 знову вільно


def test_slot_right_after_busy_time_is_free():
    busy = [(at(TUESDAY, "10:00"), at(TUESDAY, "10:30"))]
    slots = times(free_slots(TUESDAY, 30, busy=busy, now=YESTERDAY_EVENING))
    assert slots[0] == "10:30"


def test_fully_booked_day_has_no_slots():
    busy = [(at(TUESDAY, "10:00"), at(TUESDAY, "20:00"))]
    assert free_slots(TUESDAY, 30, busy=busy, now=YESTERDAY_EVENING) == []


# --- минулий час ------------------------------------------------------------------------------


def test_past_slots_are_hidden_today():
    now = at(TUESDAY, "13:10")
    slots = times(free_slots(TUESDAY, 45, busy=[], now=now))
    # 13:30 почнеться менш ніж за 30 хв, тому перший доступний слот 14:00
    assert slots[0] == "14:00"
    assert all(s > "13:10" for s in slots)


def test_without_lead_time_next_slot_is_available():
    now = at(TUESDAY, "13:10")
    slots = times(free_slots(TUESDAY, 45, busy=[], now=now, lead_min=0))
    assert slots[0] == "13:30"


def test_no_slots_after_closing_time():
    assert free_slots(TUESDAY, 30, busy=[], now=at(TUESDAY, "19:50")) == []


# --- вибір нагадувань ----------------------------------------------------------------------


def make_booking(start: datetime, **kw) -> Booking:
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


START = at(TUESDAY, "14:30")


@pytest.mark.parametrize(
    "now, expected",
    [
        (at(TUESDAY, "12:29"), False),  # ще рано
        (at(TUESDAY, "12:30"), True),  # рівно за 2 години
        (at(TUESDAY, "13:45"), True),  # бот був вимкнений, але візит ще попереду
        (at(TUESDAY, "14:30"), False),  # візит уже почався
        (at(TUESDAY, "16:00"), False),
    ],
    ids=["too-early", "exactly-2h-before", "bot-was-offline", "visit-started", "after-visit"],
)
def test_reminder_window(now, expected):
    assert needs_reminder(make_booking(START), now) is expected


def test_no_reminder_for_cancelled_or_already_reminded():
    now = at(TUESDAY, "12:45")
    assert not needs_reminder(make_booking(START, status="cancelled"), now)
    assert not needs_reminder(make_booking(START, reminded=True), now)


def test_no_reminder_if_booked_less_than_two_hours_before():
    booked_late = make_booking(START, created_at=at(TUESDAY, "13:00"))
    assert not needs_reminder(booked_late, at(TUESDAY, "13:05"))


def test_select_due_reminders_picks_only_due():
    now = at(TUESDAY, "12:40")
    due = make_booking(START, id=1)
    later = make_booking(at(TUESDAY, "17:00"), id=2)
    cancelled = make_booking(at(TUESDAY, "14:00"), id=3, status="cancelled")
    assert [b.id for b in select_due_reminders([due, later, cancelled], now)] == [1]
