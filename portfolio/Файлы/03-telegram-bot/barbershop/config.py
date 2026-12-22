"""Налаштування з змінних оточення (або файлу .env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent  # папка проєкту, де лежить bot.py
ENV_FILE = ROOT / ".env"


@dataclass(frozen=True)
class Config:
    bot_token: str = field(repr=False)  # токен не має потрапити в журнал разом із print(config)
    admin_id: int | None
    tz: ZoneInfo
    db_path: str

    def now(self) -> datetime:
        """Поточний місцевий час барбершопу без tzinfo (так він зберігається в БД)."""
        return datetime.now(self.tz).replace(tzinfo=None, second=0, microsecond=0)


def _read_env() -> dict[str, str]:
    """Змінні оточення плюс файл .env із папки проєкту. Оточення має пріоритет.

    Значення з файлу не копіюються в os.environ: інакше TZ із .env посеред роботи
    змінив би часовий пояс самого процесу (і час у журналі).
    """
    try:
        # utf-8-sig: Блокнот у Windows може додати на початок файлу невидиму позначку BOM.
        from_file = dotenv_values(ENV_FILE, encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SystemExit("Не вдалося прочитати .env: збережіть файл у кодуванні UTF-8.") from None
    return {**{k: v for k, v in from_file.items() if v is not None}, **os.environ}


def load_config() -> Config:
    env = _read_env()

    token = env.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Не задано BOT_TOKEN. Скопіюйте .env.example у .env і вставте токен від @BotFather."
        )

    admin_raw = env.get("ADMIN_ID", "").strip()
    admin_id = None
    if admin_raw:
        try:
            admin_id = int(admin_raw)
        except ValueError:
            raise SystemExit("ADMIN_ID має бути числом (ваш Telegram user id).") from None

    tz_name = env.get("TZ", "").strip() or "Europe/Kyiv"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        # ValueError: шлях на кшталт /etc/localtime; OSError: назва папки, наприклад Europe.
        raise SystemExit(f"Невідомий часовий пояс TZ={tz_name}. Приклад: Europe/Kyiv.") from None

    # Відносний шлях рахуємо від папки проєкту, а не від місця, звідки запустили бота.
    db_path = Path(env.get("DB_PATH", "").strip() or "bookings.db").expanduser()
    if not db_path.is_absolute():
        db_path = ROOT / db_path
    return Config(bot_token=token, admin_id=admin_id, tz=tz, db_path=str(db_path))
