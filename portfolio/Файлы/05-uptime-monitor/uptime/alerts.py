"""Alert texts and where they are sent (console, Telegram)."""

from __future__ import annotations

import sys
from datetime import tzinfo
from typing import Any, Awaitable, Callable, Protocol, TextIO

from .i18n import count, tr
from .state import CertEvent, DownEvent, Event, RecoveryEvent
from .stats import format_dt, format_duration

TELEGRAM_API = "https://api.telegram.org"
TELEGRAM_LIMIT = 4096


# --- texts -------------------------------------------------------------------


def format_down(event: DownEvent, tz: tzinfo, lang: str = "uk") -> str:
    return "\n".join(
        [
            tr(lang, "alert_down_title", name=event.service),
            tr(lang, "alert_down_error", error=event.error),
            tr(lang, "alert_down_since", since=format_dt(event.since, tz), failures=count(lang, "n_checks", event.failures)),
            tr(lang, "alert_url", url=event.url),
        ]
    )


def _whole_seconds_between(start, end) -> int:
    return int(end.replace(microsecond=0).timestamp() - start.replace(microsecond=0).timestamp())


def format_recovery(event: RecoveryEvent, tz: tzinfo, lang: str = "uk") -> str:
    same_day = event.down_since.astimezone(tz).date() == event.recovered_at.astimezone(tz).date()
    lines = [
        tr(lang, "alert_up_title", name=event.service),
        tr(
            lang,
            "alert_up_period",
            start=format_dt(event.down_since, tz),
            end=format_dt(event.recovered_at, tz, with_date=not same_day),
        ),
        # Whole seconds on both ends, so the duration matches the times shown above.
        tr(lang, "alert_up_duration", duration=format_duration(_whole_seconds_between(event.down_since, event.recovered_at), lang)),
    ]
    if event.last_error:
        lines.append(tr(lang, "alert_up_last_error", error=event.last_error))
    lines.append(tr(lang, "alert_url", url=event.url))
    return "\n".join(lines)


def format_cert(event: CertEvent, tz: tzinfo, lang: str = "uk") -> str:
    when = event.expires.astimezone(tz).strftime("%d.%m.%Y")
    if event.days_left < 0:
        body = tr(lang, "alert_cert_expired", date=when)
    else:
        body = tr(lang, "alert_cert_soon", date=when, days=event.days_left)
    return "\n".join(
        [
            tr(lang, "alert_cert_title", name=event.service),
            body,
            tr(lang, "alert_cert_hint"),
            tr(lang, "alert_url", url=event.url),
        ]
    )


def format_event(event: Event, tz: tzinfo, lang: str = "uk") -> str:
    if isinstance(event, DownEvent):
        return format_down(event, tz, lang)
    if isinstance(event, RecoveryEvent):
        return format_recovery(event, tz, lang)
    return format_cert(event, tz, lang)


# --- senders -----------------------------------------------------------------


class Notifier(Protocol):
    async def send(self, text: str) -> bool: ...


PostFunc = Callable[[str, dict[str, Any], float], Awaitable[tuple[int, str]]]


async def aiohttp_post(url: str, payload: dict[str, Any], timeout: float) -> tuple[int, str]:
    """The only place that talks to the Telegram API. Tests replace it."""
    import aiohttp

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
        async with session.post(url, json=payload) as resp:
            return resp.status, await resp.text()


class TelegramNotifier:
    """Sends a message with the Bot API method sendMessage."""

    def __init__(
        self,
        token: str,
        chat_id: str,
        post: PostFunc | None = None,
        timeout: float = 10.0,
        on_error: Callable[[str], None] | None = None,
    ):
        self.token = token
        self.chat_id = chat_id
        self._post = post or aiohttp_post
        self.timeout = timeout
        self._on_error = on_error or (lambda msg: print(msg, file=sys.stderr))

    @property
    def url(self) -> str:
        return f"{TELEGRAM_API}/bot{self.token}/sendMessage"

    def payload(self, text: str) -> dict[str, Any]:
        if len(text) > TELEGRAM_LIMIT:
            text = text[: TELEGRAM_LIMIT - 1] + "…"
        return {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True}

    def _safe(self, text: str) -> str:
        """The token is part of the request URL; keep it out of anything that gets printed."""
        text = text.replace(f"bot{self.token}", "bot***")
        return text.replace(self.token, "***") if len(self.token) >= 10 else text

    async def send(self, text: str) -> bool:
        try:
            status, body = await self._post(self.url, self.payload(text), self.timeout)
        except Exception as exc:  # network down, DNS, timeout...
            self._on_error(self._safe(f"Telegram: {exc.__class__.__name__}: {exc}"))
            return False
        if status != 200:
            self._on_error(self._safe(f"Telegram: HTTP {status}: {body[:200]}"))
            return False
        return True


class ConsoleNotifier:
    """Prints the alert as a framed block."""

    def __init__(self, stream: TextIO | None = None, title: str = "ALERT", color: bool = False):
        self.stream = stream or sys.stdout
        self.title = title
        self.color = color

    async def send(self, text: str) -> bool:
        first, *rest = text.splitlines()
        if self.color:
            code = "31" if first.startswith("🔴") else "32" if first.startswith("🟢") else "33"
            bar = f"\033[{code}m│\033[0m"
            print(f"\033[{code};1m┌ {self.title}\033[0m", file=self.stream)
            print(f"{bar} \033[1m{first}\033[0m", file=self.stream)
            for line in rest:
                print(f"{bar} {line}", file=self.stream)
            print(f"\033[{code}m└\033[0m", file=self.stream)
        else:
            print(f"┌ {self.title}", file=self.stream)
            for line in [first, *rest]:
                print(f"│ {line}", file=self.stream)
            print("└", file=self.stream)
        if self.stream is not None:  # None under pythonw.exe
            self.stream.flush()
        return True


class MultiNotifier:
    def __init__(self, notifiers: list[Notifier]):
        self.notifiers = notifiers

    async def send(self, text: str) -> bool:
        results = [await n.send(text) for n in self.notifiers]
        return all(results)
