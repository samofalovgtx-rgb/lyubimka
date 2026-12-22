"""Everything one run of the bot needs, in one place (config, secrets, state, clients)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import Config, Secrets, Settings
from .currency import Rates
from .net import HttpClient
from .i18n import Translator
from .logsafe import SafeLog
from .state import State


def resolve_timezone(name: str) -> tzinfo:
    """Time zone by name; falls back gracefully when the system has no tz database (Windows)."""
    for candidate in (name, "Europe/Kyiv", "Europe/Kiev"):
        try:
            return ZoneInfo(candidate)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            continue
    return timezone(timedelta(hours=2), "UTC+2")


@dataclass
class Context:
    config: Config
    secrets: Secrets
    state: State
    tg: Any                                   # TelegramAPI or FakeTelegram
    http: HttpClient
    log: SafeLog
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    sleep: Callable[[float], None] = time.sleep
    drafter: Any = None                       # optional AiDrafter
    dry_run: bool = False
    _settings: Settings | None = field(default=None, repr=False)
    _translator: Translator | None = field(default=None, repr=False)

    # -- derived values ------------------------------------------------------------------------
    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = self.config.settings(self.state.settings_overrides)
        return self._settings

    def set_override(self, name: str, value: Any) -> None:
        """Save a setting changed from Telegram and refresh the derived objects."""
        self.state.settings_overrides[name] = value
        self.invalidate()

    def invalidate(self) -> None:
        self._settings = None
        self._translator = None

    @property
    def tr(self) -> Translator:
        if self._translator is None or self._translator.lang != self.settings.language:
            self._translator = Translator(self.settings.language)
        return self._translator

    @property
    def tz(self) -> tzinfo:
        return resolve_timezone(self.settings.timezone)

    def now(self) -> datetime:
        return self.clock()

    def local_now(self) -> datetime:
        return self.clock().astimezone(self.tz)

    @property
    def rates(self) -> Rates:
        return Rates.from_dict(self.state.data.get("rates"))

    @property
    def owner(self) -> int | None:
        """The only chat the bot talks to: the secret wins over the saved value."""
        if self.secrets.chat_id is not None:
            return self.secrets.chat_id
        return self.state.owner_chat_id
