"""Усі тексти бота українською. Розмітка: HTML (parse_mode=HTML)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from html import escape

from . import catalog
from .booking import Booking

WEEKDAYS = ["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]
WEEKDAYS_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]
MONTHS_GEN = [
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
]

# --- кнопки ------------------------------------------------------------------

BTN_BOOK = "Записатися"
BTN_MY = "Мої записи"
BTN_INFO = "Ціни й адреса"
BTN_HOME = "Головне меню"
BTN_BACK = "← Назад"
BTN_CANCEL_FLOW = "Скасувати"
BTN_CONFIRM = "Підтвердити запис"
BTN_CANCEL_YES = "Так, скасувати"
BTN_CANCEL_NO = "Ні, залишити"
BTN_CANCEL_BOOKING = "Скасувати запис"
CHOSEN_MARK = "✅ "

# --- форматування --------------------------------------------------------------


NBSP = "\u00a0"  # нерозривний пробіл: «650 грн» не розірветься між рядками


def money(amount: int) -> str:
    return f"{amount}{NBSP}грн"


def minutes(n: int) -> str:
    return f"{n}{NBSP}хв"


def fmt_time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def fmt_day_long(day: date) -> str:
    """«вівторок, 22 грудня»"""
    return f"{WEEKDAYS[day.weekday()]}, {day.day} {MONTHS_GEN[day.month - 1]}"


def fmt_day_short(day: date) -> str:
    """«Вт 22.12»"""
    return f"{WEEKDAYS_SHORT[day.weekday()]} {day:%d.%m}"


def service_line(service: catalog.Service) -> str:
    return f"{service.title} · {service.price} грн · {service.duration} хв"


def day_button(day: date, today: date, has_slots: bool) -> str:
    if day == today:
        label = f"Сьогодні, {day:%d.%m}"
    elif (day - today).days == 1:
        label = f"Завтра, {day:%d.%m}"
    else:
        label = fmt_day_short(day)
    if day.weekday() not in catalog.WORKING_HOURS:
        return f"{label} · вихідний"
    if not has_slots:
        return f"{label} · немає часу"
    return label


def booking_short(b: Booking) -> str:
    """«Вт 22.12, 13:30»"""
    return f"{fmt_day_short(b.start.date())}, {fmt_time(b.start)}"


# --- головне меню та довідка --------------------------------------------------

GREETING = (
    f"Вітаємо в барбершопі <b>«{catalog.SHOP_NAME}»</b>!\n\n"
    "Тут можна записатися на стрижку, переглянути або скасувати свої записи."
)

MENU = "Головне меню. Оберіть, що потрібно:"


def _schedule_lines() -> list[str]:
    hours = catalog.WORKING_HOURS
    weekdays = {hours[i] for i in range(5)}
    lines = []
    if len(weekdays) == 1:
        opens, closes = hours[0]
        lines.append(f"Пн–Пт: {opens:%H:%M}–{closes:%H:%M}")
    else:
        for i in range(5):
            opens, closes = hours[i]
            lines.append(f"{WEEKDAYS_SHORT[i]}: {opens:%H:%M}–{closes:%H:%M}")
    if 5 in hours:
        opens, closes = hours[5]
        lines.append(f"Сб: {opens:%H:%M}–{closes:%H:%M}")
    lines.append("Нд: вихідний")
    return lines


def info() -> str:
    prices = "\n".join(
        f"{s.title} — {money(s.price)} ({minutes(s.duration)})" for s in catalog.SERVICES.values()
    )
    masters = "\n".join(f"{m.name}: {m.about}" for m in catalog.MASTERS.values())
    return (
        "<b>Ціни</b>\n"
        f"{prices}\n\n"
        "<b>Майстри</b>\n"
        f"{masters}\n\n"
        "<b>Графік</b>\n"
        + "\n".join(_schedule_lines())
        + "\n\n<b>Адреса</b>\n"
        f"{catalog.SHOP_ADDRESS}"
    )


# --- кроки запису ------------------------------------------------------------------


def _summary(data: dict) -> str:
    lines = []
    if "service" in data:
        s = catalog.SERVICES[data["service"]]
        lines.append(f"Послуга: {s.title}, {money(s.price)}")
    if "master" in data:
        lines.append(f"Майстер: {catalog.MASTERS[data['master']].name}")
    if "day" in data:
        lines.append(f"Дата: {fmt_day_long(date.fromisoformat(data['day']))}")
    return "\n".join(lines)


def step_service() -> str:
    return "<b>Крок 1 з 4. Послуга</b>\n\nОберіть послугу:"


def step_master(data: dict) -> str:
    return f"<b>Крок 2 з 4. Майстер</b>\n{_summary(data)}\n\nОберіть майстра:"


def step_day(data: dict) -> str:
    return f"<b>Крок 3 з 4. Дата</b>\n{_summary(data)}\n\nОберіть день. У неділю ми не працюємо."


def step_time(data: dict, has_slots: bool) -> str:
    head = f"<b>Крок 4 з 4. Час</b>\n{_summary(data)}\n\n"
    if not has_slots:
        return head + "На цей день вільного часу вже немає. Поверніться назад і оберіть інший день."
    return head + "Оберіть вільний час:"


def confirm(data: dict, start: datetime) -> str:
    s = catalog.SERVICES[data["service"]]
    m = catalog.MASTERS[data["master"]]
    end = start + timedelta(minutes=s.duration)
    return (
        "<b>Перевірте запис</b>\n\n"
        f"Послуга: {s.title}\n"
        f"Майстер: {m.name}\n"
        f"Коли: {fmt_day_long(start.date())}, {fmt_time(start)}–{fmt_time(end)}\n"
        f"Вартість: {money(s.price)}\n\n"
        "Усе правильно?"
    )


def booked(b: Booking) -> str:
    return (
        f"{CHOSEN_MARK}<b>Готово, ви записані!</b>\n\n"
        f"Послуга: {b.service.title}\n"
        f"Майстер: {b.master.name}\n"
        f"Коли: {fmt_day_long(b.start.date())}, {fmt_time(b.start)}\n"
        f"Адреса: {catalog.SHOP_ADDRESS}\n\n"
        f"Нагадаю про візит за {catalog.REMIND_BEFORE_MINUTES // 60} години. "
        f"Скасувати можна в «{BTN_MY}»."
    )


FLOW_CANCELLED = "Запис не створено. Повернутися до меню можна кнопкою нижче."
SLOT_TAKEN = "На жаль, цей час щойно зайняли. Оберіть, будь ласка, інший."
STEP_DONE = "Цей крок уже пройдено. Продовжуйте в останньому повідомленні."
STALE_BUTTON = "Ця кнопка вже не активна. Почніть запис знову через «Записатися»."
SUNDAY_CLOSED = "У неділю барбершоп не працює. Оберіть інший день."
DAY_FULL = "На цей день вільного часу вже немає. Оберіть інший день."

# --- мої записи ----------------------------------------------------------------------

NO_BOOKINGS = "У вас поки немає запланованих записів."


def my_bookings(bookings: list[Booking]) -> str:
    if not bookings:
        return NO_BOOKINGS
    lines = [
        f"{i}. {fmt_day_long(b.start.date())}, {fmt_time(b.start)}\n"
        f"    {b.service.title}, майстер {b.master.name}"
        for i, b in enumerate(bookings, 1)
    ]
    return "<b>Ваші записи</b>\n\n" + "\n\n".join(lines) + "\n\nЩоб скасувати запис, натисніть на нього нижче."


def cancel_button(b: Booking) -> str:
    return f"Скасувати: {booking_short(b)}"


def cancel_question(b: Booking) -> str:
    return (
        "Скасувати цей запис?\n\n"
        f"{b.service.title}, майстер {b.master.name}\n"
        f"{fmt_day_long(b.start.date())}, {fmt_time(b.start)}"
    )


CANCELLED = "Запис скасовано. Цей час знову вільний для інших клієнтів."
CANCEL_NOT_FOUND = "Цей запис уже скасовано або він минув."

# --- нагадування --------------------------------------------------------------------


def reminder(b: Booking) -> str:
    return (
        "⏰ <b>Нагадування</b>\n\n"
        f"Сьогодні о {fmt_time(b.start)} у вас запис:\n"
        f"{b.service.title}, майстер {b.master.name}.\n"
        f"Адреса: {catalog.SHOP_ADDRESS}\n\n"
        "Не встигаєте? Скасуйте запис, щоб час звільнився для інших."
    )


# --- для адміністратора ---------------------------------------------------------


def _admin_booking(b: Booking) -> str:
    return (
        f"{fmt_day_long(b.start.date())}, {fmt_time(b.start)}–{fmt_time(b.end)}\n"
        f"Майстер: {b.master.name}\n"
        f"Послуга: {b.service.title} ({money(b.service.price)})\n"
        f"Клієнт: {escape(b.user_name) or '—'} (id {b.user_id})"
    )


def admin_new(b: Booking) -> str:
    return f"<b>Новий запис #{b.id}</b>\n{_admin_booking(b)}"


def admin_cancelled(b: Booking) -> str:
    return f"<b>Скасовано запис #{b.id}</b>\n{_admin_booking(b)}"


def admin_today(day: date, bookings: list[Booking]) -> str:
    head = f"<b>Записи на сьогодні, {fmt_day_long(day)}</b>\n\n"
    if not bookings:
        return head + "Записів немає."
    lines = [
        f"{fmt_time(b.start)}–{fmt_time(b.end)} · {b.master.name} · {b.service.title} · "
        f"{escape(b.user_name) or '—'}"
        for b in bookings
    ]
    total = sum(b.service.price for b in bookings)
    return head + "\n".join(lines) + f"\n\nУсього: {len(bookings)}, на суму {money(total)}"


ADMIN_ONLY = "Ця команда доступна лише адміністратору."


def your_id(user_id: int) -> str:
    return f"Ваш Telegram ID: <code>{user_id}</code>\nВпишіть його в ADMIN_ID, щоб отримувати сповіщення."
