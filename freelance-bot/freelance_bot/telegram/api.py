"""A minimal Telegram Bot API client (only the methods the bot needs).

The bot token is part of every request URL, so this module never puts a URL or a low-level
exception text into an error message: errors carry only the method name, the numeric code
and Telegram's own description.
"""

from __future__ import annotations

import json
from typing import Any

import requests

from .. import USER_AGENT

API_BASE = "https://api.telegram.org"


class TelegramError(Exception):
    def __init__(self, method: str, code: int, description: str, retry_after: float | None = None):
        super().__init__(f"telegram {method}: {code} {description}")
        self.method = method
        self.code = code
        self.description = description
        self.retry_after = retry_after

    @property
    def is_network(self) -> bool:
        return self.code < 0

    @property
    def query_too_old(self) -> bool:
        text = self.description.lower()
        return self.code == 400 and ("query is too old" in text or "query id is invalid" in text)

    @property
    def not_modified(self) -> bool:
        return self.code == 400 and "message is not modified" in self.description.lower()

    @property
    def message_gone(self) -> bool:
        text = self.description.lower()
        return self.code == 400 and (
            "message to edit not found" in text or "message can't be edited" in text
            or "message to delete not found" in text
        )

    @property
    def blocked(self) -> bool:
        text = self.description.lower()
        return self.code == 403 or "chat not found" in text or "bot was blocked" in text

    @property
    def bad_markup(self) -> bool:
        text = self.description.lower()
        return self.code == 400 and ("can't parse entities" in text or "unsupported start tag" in text)


class TelegramAPI:
    def __init__(self, token: str, *, session: requests.Session | None = None, base: str = API_BASE):
        self._token = token
        self._base = base.rstrip("/")
        self._session = session or requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})

    def __repr__(self) -> str:   # never show the token
        return "TelegramAPI(token=***)"

    def call(self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 20.0) -> Any:
        url = f"{self._base}/bot{self._token}/{method}"
        payload = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = self._session.post(url, json=payload, timeout=(8.0, timeout))
        except requests.Timeout:
            raise TelegramError(method, -1, "timeout") from None
        except requests.RequestException as exc:
            raise TelegramError(method, -1, f"network error ({type(exc).__name__})") from None
        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError):
            raise TelegramError(method, response.status_code, "answer is not JSON") from None
        if not isinstance(data, dict) or not data.get("ok"):
            data = data if isinstance(data, dict) else {}
            parameters = data.get("parameters") if isinstance(data.get("parameters"), dict) else {}
            retry_after = parameters.get("retry_after")
            raise TelegramError(
                method,
                int(data.get("error_code") or response.status_code or 0),
                str(data.get("description") or "unknown error")[:200],
                float(retry_after) if isinstance(retry_after, (int, float)) else None,
            )
        return data.get("result")

    # -- methods -------------------------------------------------------------------------------
    def get_me(self) -> dict[str, Any]:
        return self.call("getMe", timeout=15.0)

    def get_updates(self, offset: int = 0, timeout: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        result = self.call(
            "getUpdates",
            {
                "offset": offset or None,
                "timeout": int(timeout),
                "limit": limit,
                "allowed_updates": ["message", "callback_query"],
            },
            timeout=float(timeout) + 15.0,
        )
        return result if isinstance(result, list) else []

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str | None = "HTML",
        reply_to: int | None = None,
        silent: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "reply_markup": reply_markup,
            "link_preview_options": {"is_disabled": True},
            "disable_notification": True if silent else None,
        }
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        result = self.call("sendMessage", params)
        return result if isinstance(result, dict) else {}

    def edit_reply_markup(self, chat_id: int, message_id: int, reply_markup: dict[str, Any] | None) -> None:
        self.call(
            "editMessageReplyMarkup",
            {"chat_id": chat_id, "message_id": message_id, "reply_markup": reply_markup or {"inline_keyboard": []}},
        )

    def edit_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str | None = "HTML",
    ) -> None:
        self.call(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
                "link_preview_options": {"is_disabled": True},
            },
        )

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        self.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

    def set_my_commands(self, commands: list[dict[str, str]]) -> None:
        self.call("setMyCommands", {"commands": commands})

    def delete_webhook(self) -> None:
        self.call("deleteWebhook", {"drop_pending_updates": False})
