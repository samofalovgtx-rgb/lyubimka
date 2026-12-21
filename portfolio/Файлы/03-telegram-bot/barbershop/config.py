"""Налаштування з змінних оточення (або файлу .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_id: int | None
    tz: ZoneInfo
    db_path: str

    def now(self) -> datetime:
        """Поточний місцевий час барбершопу без tzinfo (так він зберігається в БД)."""
        return datetime.now(self.tz).replace(tzinfo=None, second=0, microsecond=0)


def load_config() -> Config:
    load_dotenv()

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Не задано BOT_TOKEN. Скопіюйте .env.example у .env і вставте токен від @BotFather."
        )

    admin_raw = os.getenv("ADMIN_ID", "").strip()
    admin_id = None
    if admin_raw:
        if not admin_raw.lstrip("-").isdigit():
            raise SystemExit("ADMIN_ID має бути числом (ваш Telegram user id).")
        admin_id = int(admin_raw)

    tz_name = os.getenv("TZ", "").strip() or "Europe/Kyiv"
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        raise SystemExit(f"Невідомий часовий пояс TZ={tz_name}. Приклад: Europe/Kyiv.") from None

    db_path = os.getenv("DB_PATH", "").strip() or "bookings.db"
    return Config(bot_token=token, admin_id=admin_id, tz=tz, db_path=db_path)
