"""Надсилання нагадувань з фейковим ботом замість Telegram."""

import asyncio
from datetime import timedelta

from aiogram.exceptions import TelegramForbiddenError

from barbershop.db import Database
from barbershop.reminders import send_due_reminders
from conftest import TUESDAY, at


class FakeBot:
    def __init__(self, fail_with=None):
        self.sent = []
        self.fail_with = fail_with

    async def send_message(self, chat_id, text, reply_markup=None):
        if self.fail_with:
            raise self.fail_with
        self.sent.append((chat_id, text, reply_markup))


def make(db, start, user_id=100):
    return db.create_booking(
        user_id=user_id, user_name="Клієнт", service_code="combo", master_code="andrii",
        start=start, now=start - timedelta(days=1),
    )


def test_reminder_is_sent_once(db):
    make(db, at(TUESDAY, "14:30"))
    bot = FakeBot()
    now = at(TUESDAY, "12:31")

    assert asyncio.run(send_due_reminders(bot, db, now)) == 1
    chat_id, text, markup = bot.sent[0]
    assert chat_id == 100
    assert "Сьогодні о 14:30" in text
    assert markup.inline_keyboard[0][0].text == "Скасувати запис"

    assert asyncio.run(send_due_reminders(bot, db, at(TUESDAY, "12:32"))) == 0
    assert len(bot.sent) == 1


def test_no_reminder_too_early(db):
    make(db, at(TUESDAY, "14:30"))
    bot = FakeBot()
    assert asyncio.run(send_due_reminders(bot, db, at(TUESDAY, "12:00"))) == 0


def test_blocked_user_is_skipped_and_not_retried(db):
    booking = make(db, at(TUESDAY, "14:30"))
    blocked = TelegramForbiddenError(method=None, message="Forbidden: bot was blocked by the user")
    bot = FakeBot(fail_with=blocked)
    assert asyncio.run(send_due_reminders(bot, db, at(TUESDAY, "12:31"))) == 0
    assert db.get(booking.id).reminded is True


def test_missed_reminder_is_sent_after_restart_and_only_once(db):
    make(db, at(TUESDAY, "14:30"))
    # О 12:30 бот був вимкнений. Після перезапуску все нове: і об'єкт бази, і бот.
    restarted = Database(db.path)
    bot = FakeBot()
    assert asyncio.run(send_due_reminders(bot, restarted, at(TUESDAY, "13:40"))) == 1

    # Ще один перезапуск: позначка «нагадано» зберігається в базі, повтору немає.
    again = FakeBot()
    assert asyncio.run(send_due_reminders(again, Database(db.path), at(TUESDAY, "13:41"))) == 0
    assert again.sent == []
