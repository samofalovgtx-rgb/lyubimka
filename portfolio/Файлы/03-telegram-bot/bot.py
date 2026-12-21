"""Точка входу. Запуск: python bot.py"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

from barbershop.config import Config, load_config
from barbershop.db import Database
from barbershop.handlers import router
from barbershop.reminders import reminder_loop

log = logging.getLogger("bot")


async def set_commands(bot: Bot, config: Config) -> None:
    """Меню команд у Telegram. Помилка тут не повинна зупиняти бота."""
    common = [BotCommand(command="start", description="Головне меню")]
    try:
        await bot.set_my_commands(common, scope=BotCommandScopeDefault())
        if config.admin_id:
            admin = common + [BotCommand(command="today", description="Записи на сьогодні")]
            await bot.set_my_commands(admin, scope=BotCommandScopeChat(chat_id=config.admin_id))
    except TelegramAPIError as e:
        # Наприклад, немає мережі або адмін ще жодного разу не писав боту.
        log.warning("Не вдалося встановити меню команд: %s", e)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_config()

    db = Database(config.db_path)
    db.init()

    bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    # db і config потраплять в обробники як аргументи з такими самими назвами.
    dp = Dispatcher(storage=MemoryStorage(), db=db, config=config)
    dp.include_router(router)

    reminders = asyncio.create_task(reminder_loop(bot, db, config))
    try:
        await set_commands(bot, config)
        await dp.start_polling(bot)
    finally:
        reminders.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
