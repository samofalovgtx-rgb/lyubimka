"""An in-memory stand-in for the Telegram API: used by tests, ``--dry-run`` and the preview."""

from __future__ import annotations

from typing import Any, Callable

from .api import TelegramError


class FakeTelegram:
    """Records every call and returns canned answers. No network."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.sent: list[dict[str, Any]] = []          # sendMessage payloads
        self.edits: list[dict[str, Any]] = []
        self.answers: list[dict[str, Any]] = []
        self.commands: list[dict[str, str]] = []
        self.updates: list[dict[str, Any]] = []       # pending updates for get_updates
        self.fail: dict[str, list[TelegramError]] = {}  # method -> errors to raise (in order)
        self.on_send: Callable[[dict[str, Any]], None] | None = None
        self._message_id = 1000
        self._update_id = 500

    # -- test helpers --------------------------------------------------------------------------
    def fail_next(self, method: str, code: int, description: str, retry_after: float | None = None) -> None:
        self.fail.setdefault(method, []).append(TelegramError(method, code, description, retry_after))

    def _maybe_fail(self, method: str) -> None:
        queue = self.fail.get(method)
        if queue:
            raise queue.pop(0)

    def push_message(self, text: str, chat_id: int = 111, chat_type: str = "private") -> dict[str, Any]:
        self._update_id += 1
        self._message_id += 1
        update = {
            "update_id": self._update_id,
            "message": {
                "message_id": self._message_id,
                "date": 0,
                "chat": {"id": chat_id, "type": chat_type},
                "from": {"id": chat_id, "is_bot": False, "first_name": "Tester"},
                "text": text,
            },
        }
        self.updates.append(update)
        return update

    def push_callback(self, data: str, chat_id: int = 111, message_id: int = 1001) -> dict[str, Any]:
        self._update_id += 1
        update = {
            "update_id": self._update_id,
            "callback_query": {
                "id": f"cb{self._update_id}",
                "from": {"id": chat_id, "is_bot": False, "first_name": "Tester"},
                "message": {"message_id": message_id, "chat": {"id": chat_id, "type": "private"}},
                "data": data,
            },
        }
        self.updates.append(update)
        return update

    @property
    def texts(self) -> list[str]:
        return [m["text"] for m in self.sent]

    def last_text(self) -> str:
        return self.sent[-1]["text"] if self.sent else ""

    # -- API surface (the same names as TelegramAPI) --------------------------------------------
    def get_me(self) -> dict[str, Any]:
        self.calls.append(("getMe", {}))
        self._maybe_fail("getMe")
        return {"id": 42, "is_bot": True, "username": "fake_bot"}

    def get_updates(self, offset: int = 0, timeout: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        self.calls.append(("getUpdates", {"offset": offset, "timeout": timeout}))
        self._maybe_fail("getUpdates")
        ready = [u for u in self.updates if u["update_id"] >= (offset or 0)]
        self.updates = [u for u in self.updates if u["update_id"] >= (offset or 0)]
        return ready[:limit]

    def send_message(self, chat_id: int, text: str, *, reply_markup: dict[str, Any] | None = None,
                     parse_mode: str | None = "HTML", reply_to: int | None = None,
                     silent: bool = False) -> dict[str, Any]:
        payload = {
            "chat_id": chat_id, "text": text, "reply_markup": reply_markup,
            "parse_mode": parse_mode, "reply_to": reply_to, "silent": silent,
        }
        self.calls.append(("sendMessage", payload))
        self._maybe_fail("sendMessage")
        self._message_id += 1
        payload["message_id"] = self._message_id
        self.sent.append(payload)
        if self.on_send:
            self.on_send(payload)
        return {"message_id": self._message_id, "chat": {"id": chat_id}}

    def edit_reply_markup(self, chat_id: int, message_id: int, reply_markup: dict[str, Any] | None) -> None:
        payload = {"chat_id": chat_id, "message_id": message_id, "reply_markup": reply_markup}
        self.calls.append(("editMessageReplyMarkup", payload))
        self._maybe_fail("editMessageReplyMarkup")
        self.edits.append(payload)

    def edit_text(self, chat_id: int, message_id: int, text: str, *,
                  reply_markup: dict[str, Any] | None = None, parse_mode: str | None = "HTML") -> None:
        payload = {"chat_id": chat_id, "message_id": message_id, "text": text,
                   "reply_markup": reply_markup, "parse_mode": parse_mode}
        self.calls.append(("editMessageText", payload))
        self._maybe_fail("editMessageText")
        self.edits.append(payload)

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        payload = {"callback_query_id": callback_id, "text": text}
        self.calls.append(("answerCallbackQuery", payload))
        self._maybe_fail("answerCallbackQuery")
        self.answers.append(payload)

    def set_my_commands(self, commands: list[dict[str, str]]) -> None:
        self.calls.append(("setMyCommands", {"commands": commands}))
        self._maybe_fail("setMyCommands")
        self.commands = commands

    def delete_webhook(self) -> None:
        self.calls.append(("deleteWebhook", {}))
        self._maybe_fail("deleteWebhook")
