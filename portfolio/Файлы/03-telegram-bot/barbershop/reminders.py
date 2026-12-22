"""Нагадування за 2 години до візиту: фонове завдання, що раз на хвилину перевіряє БД."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError

from . import keyboards, texts
from .config import Config
from .db import Database

log = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 60


async def send_due_reminders(bot: Bot, db: Database, now: datetime) -> int:
    """Надіслати всі нагадування, яким настав час. Повертає кількість надісланих."""
    sent = 0
    for booking in db.due_reminders(now):
        try:
            await bot.send_message(
                booking.user_id,
                texts.reminder(booking, now.date()),
                reply_markup=keyboards.reminder(booking.id),
            )
            sent += 1
        except TelegramForbiddenError:
            log.info("Клієнт %s заблокував бота, нагадування пропущено", booking.user_id)
        except TelegramAPIError as e:
            # Тимчасова помилка: спробуємо ще раз на наступній перевірці.
            log.warning("Не вдалося надіслати нагадування #%s: %s", booking.id, e)
            continue
        db.mark_reminded(booking.id)
    return sent


async def reminder_loop(bot: Bot, db: Database, config: Config, every: int = CHECK_EVERY_SECONDS) -> None:
    while True:
        try:
            await send_due_reminders(bot, db, config.now())
        except Exception:  # щоб одна помилка не зупинила нагадування назавжди
            log.exception("Помилка під час перевірки нагадувань")
        await asyncio.sleep(every)
