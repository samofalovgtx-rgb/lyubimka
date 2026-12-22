"""Обробники Telegram (aiogram 3). Логіка запису живе в booking.py, db.py і flow.py."""

from __future__ import annotations

import logging
from datetime import date, datetime, time

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter, or_f
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, User

from . import catalog, flow, keyboards, texts
from .booking import starts_too_soon, upcoming_days
from .config import Config
from .db import Database, SlotTakenError
from .keyboards import CancelCb, DayCb, MasterCb, MenuCb, NavCb, NoopCb, ServiceCb, TimeCb

log = logging.getLogger(__name__)
router = Router(name="barbershop")


class BookingForm(StatesGroup):
    service = State()
    master = State()
    day = State()
    time = State()
    confirm = State()


STATE_BY_STEP = {
    "service": BookingForm.service,
    "master": BookingForm.master,
    "day": BookingForm.day,
    "time": BookingForm.time,
    "confirm": BookingForm.confirm,
}
STEP_BY_STATE = {s.state: step for step, s in STATE_BY_STEP.items()}


# --- допоміжне ---------------------------------------------------------------------


def display_name(user: User) -> str:
    name = user.full_name
    return f"{name} (@{user.username})" if user.username else name


async def safe_edit(message: Message, text: str, markup: InlineKeyboardMarkup | None) -> None:
    """Змінити повідомлення; якщо Telegram не дає (старе повідомлення тощо), надіслати нове."""
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "message is not modified" in str(e):
            return
        await message.answer(text, reply_markup=markup)


async def lock_step(callback: CallbackQuery) -> None:
    """Позначити вибір ✅ і вимкнути кнопки пройденого кроку."""
    message = callback.message
    if not isinstance(message, Message):
        return
    try:
        await message.edit_reply_markup(reply_markup=keyboards.lock(message.reply_markup, callback.data))
    except TelegramBadRequest:
        pass


async def show_step(
    step: str, message: Message, state: FSMContext, db: Database, config: Config, *, edit: bool
) -> None:
    data = await state.get_data()
    data = {k: data[k] for k in flow.keys_before(step) if k in data}
    await state.set_data(data)
    await state.set_state(STATE_BY_STEP[step])
    text, markup = flow.render(step, data, db, config.now())
    if edit:
        await safe_edit(message, text, markup)
    else:
        await message.answer(text, reply_markup=markup)


async def notify_admin(bot: Bot, config: Config, text: str) -> None:
    if not config.admin_id:
        return
    try:
        await bot.send_message(config.admin_id, text)
    except TelegramAPIError as e:
        log.warning("Не вдалося надіслати сповіщення адміну: %s", e)


def _message(callback: CallbackQuery) -> Message | None:
    return callback.message if isinstance(callback.message, Message) else None


def _unavailable(start: datetime | None, now: datetime) -> str:
    """Що сказати людині, якщо обраний час уже не можна взяти."""
    if start is not None and starts_too_soon(start, now):
        return texts.SLOT_TOO_LATE
    return texts.SLOT_TAKEN


# --- старт і меню ---------------------------------------------------------------------


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.GREETING, reply_markup=keyboards.main_menu())


@router.callback_query(MenuCb.filter())
async def on_menu(
    callback: CallbackQuery, callback_data: MenuCb, state: FSMContext, db: Database, config: Config
) -> None:
    message = _message(callback)
    await callback.answer()
    if message is None:
        return
    action = callback_data.action
    if action == "book":
        await state.clear()
        await show_step("service", message, state, db, config, edit=False)
    elif action == "my":
        bookings = db.user_upcoming(callback.from_user.id, config.now())
        await message.answer(texts.my_bookings(bookings), reply_markup=keyboards.my_bookings(bookings))
    elif action == "info":
        await message.answer(texts.info(), reply_markup=keyboards.book_or_home())
    else:  # home
        await state.clear()
        await message.answer(texts.MENU, reply_markup=keyboards.main_menu())


# --- кроки запису ------------------------------------------------------------------------


@router.callback_query(BookingForm.service, ServiceCb.filter())
async def on_service(
    callback: CallbackQuery, callback_data: ServiceCb, state: FSMContext, db: Database, config: Config
) -> None:
    message = _message(callback)
    if message is None or callback_data.code not in catalog.SERVICES:
        await callback.answer(texts.STALE_BUTTON, show_alert=True)
        return
    await callback.answer()
    await state.update_data(service=callback_data.code)
    await lock_step(callback)
    await show_step("master", message, state, db, config, edit=False)


@router.callback_query(BookingForm.master, MasterCb.filter())
async def on_master(
    callback: CallbackQuery, callback_data: MasterCb, state: FSMContext, db: Database, config: Config
) -> None:
    message = _message(callback)
    if message is None or callback_data.code not in catalog.MASTERS:
        await callback.answer(texts.STALE_BUTTON, show_alert=True)
        return
    await callback.answer()
    await state.update_data(master=callback_data.code)
    await lock_step(callback)
    await show_step("day", message, state, db, config, edit=False)


@router.callback_query(BookingForm.day, DayCb.filter())
async def on_day(
    callback: CallbackQuery, callback_data: DayCb, state: FSMContext, db: Database, config: Config
) -> None:
    message = _message(callback)
    if message is None:
        await callback.answer()
        return
    data = await state.get_data()
    now = config.now()
    try:
        day = date.fromisoformat(callback_data.day)
    except ValueError:
        day = None
    # Приймаємо лише дні, які бот справді пропонує: кнопка могла застаріти.
    if day not in upcoming_days(now.date()) or not flow.slots_for(data, day, db, now):
        await callback.answer(texts.DAY_FULL, show_alert=True)
        await show_step("day", message, state, db, config, edit=True)
        return
    await callback.answer()
    await state.update_data(day=callback_data.day)
    await lock_step(callback)
    await show_step("time", message, state, db, config, edit=False)


@router.callback_query(BookingForm.time, TimeCb.filter())
async def on_time(
    callback: CallbackQuery, callback_data: TimeCb, state: FSMContext, db: Database, config: Config
) -> None:
    message = _message(callback)
    if message is None:
        await callback.answer()
        return
    data = await state.get_data()
    now = config.now()
    day = date.fromisoformat(data["day"])
    try:
        start = datetime.combine(day, time(int(callback_data.hhmm[:2]), int(callback_data.hhmm[2:])))
    except ValueError:
        start = None
    if start not in flow.slots_for(data, day, db, now):
        await callback.answer(_unavailable(start, now), show_alert=True)
        await show_step("time", message, state, db, config, edit=True)
        return
    await callback.answer()
    await state.update_data(start=start.isoformat(sep=" ", timespec="minutes"))
    await lock_step(callback)
    await show_step("confirm", message, state, db, config, edit=False)


@router.callback_query(BookingForm.confirm, NavCb.filter(F.action == "confirm"))
async def on_confirm(
    callback: CallbackQuery, state: FSMContext, db: Database, config: Config, bot: Bot
) -> None:
    message = _message(callback)
    if message is None:
        await callback.answer()
        return
    data = await state.get_data()
    now = config.now()
    start = datetime.fromisoformat(data["start"])
    try:
        # Поки людина дивилася на екран підтвердження, час міг минути або його могли зайняти.
        if start not in flow.slots_for(data, start.date(), db, now):
            raise SlotTakenError
        booking = db.create_booking(
            user_id=callback.from_user.id,
            user_name=display_name(callback.from_user),
            service_code=data["service"],
            master_code=data["master"],
            start=start,
            now=now,
        )
    except SlotTakenError:
        await callback.answer(_unavailable(start, now), show_alert=True)
        await show_step("time", message, state, db, config, edit=True)
        return
    await callback.answer()
    await state.clear()
    await safe_edit(message, texts.booked(booking), keyboards.after_booking())
    await notify_admin(bot, config, texts.admin_new(booking))


@router.callback_query(StateFilter(BookingForm), NavCb.filter(F.action == "back"))
async def on_back(callback: CallbackQuery, state: FSMContext, db: Database, config: Config) -> None:
    message = _message(callback)
    await callback.answer()
    if message is None:
        return
    current = STEP_BY_STATE.get(await state.get_state() or "", "service")
    index = flow.STEPS.index(current)
    previous = flow.STEPS[max(index - 1, 0)]
    await show_step(previous, message, state, db, config, edit=True)


@router.callback_query(StateFilter(BookingForm), NavCb.filter(F.action == "cancel"))
async def on_cancel_flow(callback: CallbackQuery, state: FSMContext) -> None:
    message = _message(callback)
    await callback.answer()
    await state.clear()
    if message is not None:
        await safe_edit(message, texts.FLOW_CANCELLED, keyboards.home_only())


@router.callback_query(or_f(ServiceCb.filter(), MasterCb.filter(), DayCb.filter(), TimeCb.filter(), NavCb.filter()))
async def on_stale(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка, яка вже нічого не робить."""
    if await state.get_state() is None:
        # запис уже завершено чи скасовано або бота перезапустили
        await callback.answer(texts.STALE_BUTTON, show_alert=True)
    else:
        # запис триває: це кнопка вже пройденого кроку (наприклад, подвійне натискання)
        await callback.answer(texts.STEP_DONE)


@router.callback_query(NoopCb.filter())
async def on_noop(callback: CallbackQuery, callback_data: NoopCb) -> None:
    reasons = {"sunday": texts.SUNDAY_CLOSED, "full": texts.DAY_FULL, "done": texts.STEP_DONE}
    await callback.answer(reasons.get(callback_data.reason, texts.STEP_DONE), show_alert=callback_data.reason != "done")


# --- мої записи та скасування -------------------------------------------------------------


@router.callback_query(CancelCb.filter())
async def on_cancel_booking(
    callback: CallbackQuery, callback_data: CancelCb, db: Database, config: Config, bot: Bot
) -> None:
    message = _message(callback)
    booking = db.get(callback_data.booking_id)
    now = config.now()
    usable = (
        booking is not None
        and booking.user_id == callback.from_user.id
        and booking.status == "active"
        and booking.start > now
    )
    if message is None or not usable:
        await callback.answer(texts.CANCEL_NOT_FOUND, show_alert=True)
        return
    await callback.answer()

    if callback_data.step == "ask":
        await safe_edit(message, texts.cancel_question(booking), keyboards.cancel_question(booking.id))
    elif callback_data.step == "no":
        bookings = db.user_upcoming(callback.from_user.id, now)
        await safe_edit(message, texts.my_bookings(bookings), keyboards.my_bookings(bookings))
    else:  # yes
        cancelled = db.cancel_booking(booking.id, user_id=callback.from_user.id)
        if cancelled is None:
            await safe_edit(message, texts.CANCEL_NOT_FOUND, keyboards.home_only())
            return
        await safe_edit(message, texts.CANCELLED, keyboards.book_or_home())
        await notify_admin(bot, config, texts.admin_cancelled(cancelled))


# --- адміністратор ------------------------------------------------------------------------


@router.message(Command("today"))
async def cmd_today(message: Message, db: Database, config: Config) -> None:
    if message.from_user is None or message.from_user.id != config.admin_id:
        await message.answer(texts.ADMIN_ONLY)
        return
    today = config.now().date()
    await message.answer(texts.admin_today(today, db.bookings_on_day(today)))


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    """Підказує власнику його Telegram ID, щоб вписати в ADMIN_ID."""
    if message.from_user is not None:
        await message.answer(texts.your_id(message.from_user.id))


# --- усе інше ------------------------------------------------------------------------------


@router.message()
async def fallback(message: Message) -> None:
    await message.answer(texts.MENU, reply_markup=keyboards.main_menu())
