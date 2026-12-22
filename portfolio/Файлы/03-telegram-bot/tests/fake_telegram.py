"""Імітація Telegram Bot API в пам'яті, щоб проганяти справжні обробники без мережі.

Бот надсилає запити не в Telegram, а в RecordingSession: вона веде «історію чату»
(повідомлення, їхні зміни, спливаючі підказки), а тест натискає кнопки за їхнім текстом.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
)
from aiogram.types import InlineKeyboardMarkup, Message, Update

from barbershop import handlers
from barbershop.config import Config
from barbershop.db import Database

FAKE_TOKEN = "123456:NOT-A-REAL-TOKEN"
BOT_USER = {"id": 123456, "is_bot": True, "first_name": "Гострий кут"}


class ManualClockConfig(Config):
    """Config, у якого «зараз» задає тест."""

    def __init__(self, now: datetime, **kwargs):
        super().__init__(**kwargs)
        object.__setattr__(self, "current", now)

    def now(self) -> datetime:
        return self.current  # type: ignore[attr-defined]

    def set_now(self, value: datetime) -> None:
        object.__setattr__(self, "current", value)


@dataclass
class ChatMessage:
    id: int
    chat_id: int
    sender: str  # "user" або "bot"
    text: str
    markup: InlineKeyboardMarkup | None
    sent_at: datetime
    edited: bool = False

    def buttons(self) -> list[str]:
        if not self.markup:
            return []
        return [b.text for row in self.markup.inline_keyboard for b in row]


@dataclass
class Alert:
    text: str
    show_alert: bool


class RecordingSession(BaseSession):
    def __init__(self, fake: "FakeTelegram"):
        super().__init__()
        self.fake = fake

    async def make_request(self, bot, method, timeout=None):
        fake = self.fake
        # Як справжній запит у мережу: дає попрацювати іншим завданням
        # (потрібно для тесту з двома натисканнями одночасно).
        await asyncio.sleep(0)
        if isinstance(method, SendMessage):
            msg = fake._add(int(method.chat_id), "bot", method.text, method.reply_markup)
            return fake._as_message(msg, bot)
        if isinstance(method, EditMessageText):
            msg = fake.find(int(method.chat_id), method.message_id)
            msg.text = method.text
            msg.markup = method.reply_markup
            msg.edited = True
            return True
        if isinstance(method, EditMessageReplyMarkup):
            msg = fake.find(int(method.chat_id), method.message_id)
            msg.markup = method.reply_markup
            return True
        if isinstance(method, AnswerCallbackQuery):
            if method.text:
                fake.alerts.append(Alert(method.text, bool(method.show_alert)))
            return True
        return True  # setMyCommands тощо

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        raise NotImplementedError
        yield b""

    async def close(self) -> None:
        pass


_dispatcher: Dispatcher | None = None


def _get_dispatcher() -> Dispatcher:
    # Router можна підключити лише до одного диспетчера, тому диспетчер спільний,
    # а сховище станів і залежності оновлюються для кожного FakeTelegram.
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
        _dispatcher.include_router(handlers.router)
    return _dispatcher


@dataclass
class FakeTelegram:
    db: Database
    now: datetime
    admin_id: int | None = 999
    messages: list[ChatMessage] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)

    def __post_init__(self):
        self.config = ManualClockConfig(
            self.now, bot_token=FAKE_TOKEN, admin_id=self.admin_id,
            tz=ZoneInfo("Europe/Kyiv"), db_path=self.db.path,
        )
        self.bot = Bot(FAKE_TOKEN, session=RecordingSession(self),
                       default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        self.dp = _get_dispatcher()
        self.dp.fsm.storage = MemoryStorage()
        self.dp["db"] = self.db
        self.dp["config"] = self.config
        self._next_id = 1
        self._next_update = 1

    # --- історія чату ---------------------------------------------------------------

    def _add(self, chat_id, sender, text, markup) -> ChatMessage:
        msg = ChatMessage(self._next_id, chat_id, sender, text, markup, self.config.now())
        self._next_id += 1
        self.messages.append(msg)
        return msg

    def find(self, chat_id: int, message_id: int) -> ChatMessage:
        return next(m for m in self.messages if m.chat_id == chat_id and m.id == message_id)

    def chat(self, chat_id: int) -> list[ChatMessage]:
        return [m for m in self.messages if m.chat_id == chat_id]

    def last_bot_message(self, chat_id: int) -> ChatMessage:
        return [m for m in self.chat(chat_id) if m.sender == "bot"][-1]

    def _message_dict(self, msg: ChatMessage) -> dict:
        user = BOT_USER if msg.sender == "bot" else self._user(msg.chat_id)
        data = {
            "message_id": msg.id,
            "date": int(msg.sent_at.timestamp()),
            "chat": {"id": msg.chat_id, "type": "private"},
            "from": user,
            "text": msg.text,
        }
        if msg.markup is not None:
            data["reply_markup"] = msg.markup.model_dump(exclude_none=True)
        return data

    def _as_message(self, msg: ChatMessage, bot: Bot) -> Message:
        return Message.model_validate(self._message_dict(msg), context={"bot": bot})

    @staticmethod
    def _user(user_id: int) -> dict:
        return {"id": user_id, "is_bot": False, "first_name": "Клієнт", "username": f"client{user_id}"}

    # --- дії користувача ---------------------------------------------------------------

    async def _feed(self, payload: dict) -> None:
        payload["update_id"] = self._next_update
        self._next_update += 1
        update = Update.model_validate(payload, context={"bot": self.bot})
        await self.dp.feed_update(self.bot, update)

    async def send(self, user_id: int, text: str) -> None:
        msg = self._add(user_id, "user", text, None)
        await self._feed({"message": self._message_dict(msg)})

    async def press(self, user_id: int, button_text: str, message: ChatMessage | None = None) -> None:
        """Натиснути кнопку з таким текстом в останньому (або вказаному) повідомленні бота."""
        msg = message or self.last_bot_message(user_id)
        buttons = [b for row in (msg.markup.inline_keyboard if msg.markup else []) for b in row]
        try:
            button = next(b for b in buttons if b.text == button_text)
        except StopIteration:
            raise AssertionError(f"Кнопки «{button_text}» немає. Є: {[b.text for b in buttons]}") from None
        await self.callback(user_id, button.callback_data, msg)

    async def callback(self, user_id: int, data: str, message: ChatMessage | None = None) -> None:
        """Надіслати довільні дані кнопки: так тести перевіряють застарілі й підроблені натискання."""
        msg = message or self.last_bot_message(user_id)
        await self._feed({
            "callback_query": {
                "id": str(self._next_update),
                "from": self._user(user_id),
                "chat_instance": "test",
                "data": data,
                "message": self._message_dict(msg),
            }
        })
