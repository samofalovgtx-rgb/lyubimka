"""Логіка запису без Telegram і без бази даних.

Тут лише чисті функції: розклад, вільні слоти, перетини, вибір нагадувань.
Їх легко тестувати, бо «зараз» завжди передається параметром.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable, Sequence

from . import catalog

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class Booking:
    id: int
    user_id: int
    user_name: str
    service_code: str
    master_code: str
    start: datetime
    end: datetime
    status: str  # "active" або "cancelled"
    reminded: bool
    created_at: datetime

    # Послугу чи майстра могли прибрати з довідника вже після запису.
    # Тоді показуємо збережений код, щоб «Мої записи» й нагадування не падали.

    @property
    def service(self) -> catalog.Service:
        code = self.service_code
        return catalog.SERVICES.get(code) or catalog.Service(code, code, 0, 0)

    @property
    def master(self) -> catalog.Master:
        code = self.master_code
        return catalog.MASTERS.get(code) or catalog.Master(code, code, "")


def is_working_day(day: date) -> bool:
    return day.weekday() in catalog.WORKING_HOURS


def working_window(day: date) -> Interval | None:
    """Час роботи в конкретний день або None, якщо вихідний."""
    hours = catalog.WORKING_HOURS.get(day.weekday())
    if hours is None:
        return None
    opens, closes = hours
    return datetime.combine(day, opens), datetime.combine(day, closes)


def upcoming_days(today: date, count: int = catalog.DAYS_AHEAD) -> list[date]:
    """Наступні `count` днів, починаючи з сьогодні (неділі теж, щоб показати «вихідний»)."""
    return [today + timedelta(days=i) for i in range(count)]


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """Чи перетинаються проміжки [a_start, a_end) і [b_start, b_end).

    Якщо один запис закінчується о 12:00, а інший починається о 12:00,
    це не перетин.
    """
    return a_start < b_end and b_start < a_end


def is_slot_free(start: datetime, duration_min: int, busy: Iterable[Interval]) -> bool:
    end = start + timedelta(minutes=duration_min)
    return not any(overlaps(start, end, b_start, b_end) for b_start, b_end in busy)


def starts_too_soon(start: datetime, now: datetime, lead_min: int = catalog.MIN_LEAD_MINUTES) -> bool:
    """Час уже минув або до нього лишилося менше `lead_min` хвилин."""
    return start < now + timedelta(minutes=lead_min)


def free_slots(
    day: date,
    duration_min: int,
    busy: Sequence[Interval],
    now: datetime,
    step_min: int = catalog.SLOT_STEP_MINUTES,
    lead_min: int = catalog.MIN_LEAD_MINUTES,
) -> list[datetime]:
    """Вільні моменти початку послуги в день `day` для одного майстра.

    Слот підходить, якщо:
    - послуга повністю вміщується в робочий час;
    - не перетинається з уже зайнятими проміжками майстра (`busy`);
    - починається не раніше ніж через `lead_min` хвилин від `now`.
    """
    window = working_window(day)
    if window is None:
        return []
    opens, closes = window
    duration = timedelta(minutes=duration_min)

    slots = []
    start = opens
    while start + duration <= closes:
        if not starts_too_soon(start, now, lead_min) and is_slot_free(start, duration_min, busy):
            slots.append(start)
        start += timedelta(minutes=step_min)
    return slots


def needs_reminder(
    booking: Booking,
    now: datetime,
    before_min: int = catalog.REMIND_BEFORE_MINUTES,
) -> bool:
    """Чи час надіслати нагадування про цей запис.

    Нагадуємо один раз, коли до початку лишилося `before_min` хвилин або менше.
    Не нагадуємо про скасовані та вже минулі записи, а також про записи,
    зроблені вже всередині цього вікна (людина щойно записалася й і так пам'ятає).
    """
    if booking.status != "active" or booking.reminded:
        return False
    remind_at = booking.start - timedelta(minutes=before_min)
    if booking.created_at >= remind_at:
        return False
    return remind_at <= now < booking.start


def select_due_reminders(
    bookings: Iterable[Booking],
    now: datetime,
    before_min: int = catalog.REMIND_BEFORE_MINUTES,
) -> list[Booking]:
    return [b for b in bookings if needs_reminder(b, now, before_min)]
