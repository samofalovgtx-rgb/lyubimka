"""Тексти, які залежать від часу запису й налаштувань у catalog.py."""

from datetime import timedelta

from barbershop import texts
from conftest import TUESDAY, at, make_booking

START = at(TUESDAY, "14:30")


def test_booked_promises_reminder_only_if_it_will_come():
    in_advance = make_booking(START, created_at=at(TUESDAY, "09:00"))
    assert "Нагадаю про візит за 2 години." in texts.booked(in_advance)
    # записалися за півтори години до візиту: нагадування вже не буде, тож і не обіцяємо
    last_minute = make_booking(START, created_at=at(TUESDAY, "13:00"))
    assert "Нагадаю" not in texts.booked(last_minute)
    assert "Скасувати можна в «Мої записи»." in texts.booked(last_minute)


def test_time_before_is_grammatical_for_other_settings():
    expected = {120: "2 години", 60: "1 годину", 90: "1 годину 30 хвилин", 45: "45 хвилин",
                300: "5 годин", 1440: "24 години", 21 * 60: "21 годину", 11 * 60: "11 годин"}
    assert {n: texts.time_before(n) for n in expected} == expected


def test_reminder_names_the_day_if_visit_is_not_today():
    booking = make_booking(START)
    assert "Сьогодні о 14:30 у вас запис" in texts.reminder(booking, TUESDAY)
    day_before = TUESDAY - timedelta(days=1)
    assert "Вівторок, 22 грудня о 14:30 у вас запис" in texts.reminder(booking, day_before)
