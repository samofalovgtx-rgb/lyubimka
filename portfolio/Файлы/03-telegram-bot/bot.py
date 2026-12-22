"""Точка входу. Запуск: python bot.py"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
from aiogram.utils.token import TokenValidationError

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

    try:
        bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    except TokenValidationError:
        raise SystemExit(
            "BOT_TOKEN має неправильний формат. Скопіюйте токен від @BotFather повністю (вигляд: 1234567890:AA...)."
        ) from None
    # db і config потраплять в обробники як аргументи з такими самими назвами.
    # SimpleEventIsolation: натискання одного користувача обробляються по черзі,
    # тому подвійний клік не запускає один крок двічі.
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation(), db=db, config=config)
    dp.include_router(router)

    reminders = None
    try:
        await bot.me()  # перевіряємо токен і зв'язок, перш ніж запускати все інше
        log.info("Часовий пояс %s, зараз у барбершопі %s", config.tz, f"{config.now():%d.%m.%Y %H:%M}")
        reminders = asyncio.create_task(reminder_loop(bot, db, config))
        await set_commands(bot, config)
        await dp.start_polling(bot)
    except TelegramUnauthorizedError:
        raise SystemExit(
            "Telegram не прийняв BOT_TOKEN. Перевірте токен у .env або отримайте новий у @BotFather."
        ) from None
    except TelegramNetworkError as e:
        raise SystemExit(f"Немає зв'язку з Telegram, перевірте інтернет. Подробиці: {e}") from None
    finally:
        if reminders:
            reminders.cancel()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass  # Ctrl+C у Windows: зупиняємося без трасування на пів екрана
