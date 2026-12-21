"""Inline-клавіатури та дані кнопок (callback data)."""

from __future__ import annotations

from datetime import date, datetime

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from . import catalog, texts
from .booking import Booking


class MenuCb(CallbackData, prefix="menu"):
    action: str  # book | my | info | home


class ServiceCb(CallbackData, prefix="svc"):
    code: str


class MasterCb(CallbackData, prefix="mst"):
    code: str


class DayCb(CallbackData, prefix="day"):
    day: str  # 2026-12-22


class TimeCb(CallbackData, prefix="tm"):
    hhmm: str  # 1330 (двокрапка зайнята як роздільник callback data)


class NavCb(CallbackData, prefix="nav"):
    action: str  # back | cancel | confirm


class NoopCb(CallbackData, prefix="noop"):
    reason: str  # sunday | full | done


class CancelCb(CallbackData, prefix="cnl"):
    booking_id: int
    step: str  # ask | yes | no


def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_BOOK, callback_data=MenuCb(action="book"))
    kb.button(text=texts.BTN_MY, callback_data=MenuCb(action="my"))
    kb.button(text=texts.BTN_INFO, callback_data=MenuCb(action="info"))
    kb.adjust(1, 2)
    return kb.as_markup()


def home_only() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_HOME, callback_data=MenuCb(action="home"))
    return kb.as_markup()


def book_or_home() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_BOOK, callback_data=MenuCb(action="book"))
    kb.button(text=texts.BTN_HOME, callback_data=MenuCb(action="home"))
    kb.adjust(2)
    return kb.as_markup()


def _nav_row(back: bool = True) -> list[InlineKeyboardButton]:
    row = []
    if back:
        row.append(InlineKeyboardButton(text=texts.BTN_BACK, callback_data=NavCb(action="back").pack()))
    row.append(InlineKeyboardButton(text=texts.BTN_CANCEL_FLOW, callback_data=NavCb(action="cancel").pack()))
    return row


def services() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in catalog.SERVICES.values():
        kb.button(text=texts.service_line(s), callback_data=ServiceCb(code=s.code))
    kb.adjust(1)
    kb.row(*_nav_row(back=False))
    return kb.as_markup()


def masters() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for m in catalog.MASTERS.values():
        kb.button(text=f"{m.name} — {m.about}", callback_data=MasterCb(code=m.code))
    kb.adjust(1)
    kb.row(*_nav_row())
    return kb.as_markup()


def days(options: list[tuple[date, bool]], today: date) -> InlineKeyboardMarkup:
    """options: список (день, чи є вільний час)."""
    kb = InlineKeyboardBuilder()
    for day, has_slots in options:
        label = texts.day_button(day, today, has_slots)
        if day.weekday() not in catalog.WORKING_HOURS:
            data = NoopCb(reason="sunday")
        elif not has_slots:
            data = NoopCb(reason="full")
        else:
            data = DayCb(day=day.isoformat())
        kb.button(text=label, callback_data=data)
    kb.adjust(2)
    kb.row(*_nav_row())
    return kb.as_markup()


def times(slots: list[datetime]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for start in slots:
        kb.button(text=texts.fmt_time(start), callback_data=TimeCb(hhmm=start.strftime("%H%M")))
    kb.adjust(4)
    kb.row(*_nav_row())
    return kb.as_markup()


def confirm() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_CONFIRM, callback_data=NavCb(action="confirm"))
    kb.adjust(1)
    kb.row(*_nav_row())
    return kb.as_markup()


def after_booking() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_MY, callback_data=MenuCb(action="my"))
    kb.button(text=texts.BTN_HOME, callback_data=MenuCb(action="home"))
    kb.adjust(2)
    return kb.as_markup()


def my_bookings(bookings: list[Booking]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for b in bookings:
        kb.button(text=texts.cancel_button(b), callback_data=CancelCb(booking_id=b.id, step="ask"))
    if not bookings:
        kb.button(text=texts.BTN_BOOK, callback_data=MenuCb(action="book"))
    kb.button(text=texts.BTN_HOME, callback_data=MenuCb(action="home"))
    kb.adjust(1)
    return kb.as_markup()


def cancel_question(booking_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_CANCEL_YES, callback_data=CancelCb(booking_id=booking_id, step="yes"))
    kb.button(text=texts.BTN_CANCEL_NO, callback_data=CancelCb(booking_id=booking_id, step="no"))
    kb.adjust(2)
    return kb.as_markup()


def reminder(booking_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=texts.BTN_CANCEL_BOOKING, callback_data=CancelCb(booking_id=booking_id, step="ask"))
    return kb.as_markup()


def lock(markup: InlineKeyboardMarkup | None, chosen: str) -> InlineKeyboardMarkup | None:
    """«Заморозити» клавіатуру пройденого кроку.

    Обрана кнопка отримує позначку ✅, усі кнопки стають неактивними,
    а ряд «Назад / Скасувати» прибирається. Так в історії чату видно,
    що саме обрала людина.
    """
    if markup is None:
        return None
    done = NoopCb(reason="done").pack()
    nav_prefix = NavCb.__prefix__ + ":"
    rows = []
    for row in markup.inline_keyboard:
        new_row = []
        for button in row:
            if (button.callback_data or "").startswith(nav_prefix):
                continue
            text = button.text
            if button.callback_data == chosen:
                text = texts.CHOSEN_MARK + text
            new_row.append(InlineKeyboardButton(text=text, callback_data=done))
        if new_row:
            rows.append(new_row)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
