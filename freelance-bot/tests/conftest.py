"""Shared helpers: a fake Telegram, an offline HTTP client and a ready-to-run engine."""

from __future__ import annotations

import io
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from freelance_bot.config import Secrets, load_config  # noqa: E402
from freelance_bot.context import Context  # noqa: E402
from freelance_bot.demo import FixtureHttp, fixture_now  # noqa: E402
from freelance_bot.engine import Engine  # noqa: E402
from freelance_bot.logsafe import SafeLog  # noqa: E402
from freelance_bot.models import Job  # noqa: E402
from freelance_bot.sources.base import FetchResult, Source  # noqa: E402
from freelance_bot.state import State  # noqa: E402
from freelance_bot.telegram.fake import FakeTelegram  # noqa: E402
from freelance_bot.telegram.htmlcheck import telegram_html_problems  # noqa: E402
from freelance_bot.telegram.render import visible_length  # noqa: E402

OWNER = 111
STRANGER = 999
TOKEN = "123456789:" + "AbCdEfGhIj" * 4          # looks like a bot token, is not one
FH_TOKEN = "fh-secret-token-value-0001"
WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet",
         "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango",
         "uniform", "victor", "whiskey", "xray", "yankee", "zulu"]


@pytest.fixture(scope="session")
def base_config():
    return load_config()


@pytest.fixture
def config(base_config):
    return base_config.copy()


@pytest.fixture
def now() -> datetime:
    return fixture_now()          # Tuesday 2026-12-22 10:00 UTC (12:00 in Kyiv)


def make_job(n: int = 0, now: datetime | None = None, **overrides: Any) -> Job:
    """A good, simple job. ``n`` makes the text unique (different fingerprint)."""
    now = now or fixture_now()
    word = WORDS[n % len(WORDS)] + ("" if n < len(WORDS) else WORDS[(n // len(WORDS)) % len(WORDS)])
    data: dict[str, Any] = dict(
        source="stub", source_id=f"id-{n}",
        title=f"Fix landing page layout for {word} shop",
        description=f"Small task about {word}: fix responsive HTML and CSS on a landing page, files are ready.",
        url=f"https://example.com/jobs/{n}", budget_min=30.0, budget_max=60.0, currency="USD",
        job_type="fixed", skills=["HTML", "CSS"], bids=3, posted_at=now - timedelta(minutes=10),
        language="en", source_label="Stub site",
    )
    data.update(overrides)
    return Job(**data)


class StubSource(Source):
    """A source driven by the test: returns the given jobs or raises the given error."""

    type_name = "stub"

    def __init__(self, name: str = "stub", jobs: list[Job] | None = None, label: str | None = None):
        super().__init__(name, {"label": label or name.capitalize(), "enabled": True}, None, Secrets(), {}, "ru")  # type: ignore[arg-type]
        self.jobs = list(jobs or [])
        self.error: Exception | None = None
        self.unavailable: Exception | None = None
        self.calls = 0

    def check_available(self) -> None:
        if self.unavailable is not None:
            raise self.unavailable

    def fetch(self, now: datetime) -> FetchResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        for job in self.jobs:
            job.source = self.name
        return FetchResult(jobs=list(self.jobs), requests=1)


class Harness:
    def __init__(self, config, now: datetime, *, owner: int | None = OWNER, secrets: Secrets | None = None,
                 sources: list[Source] | None = None, routes: dict[str, Any] | None = None):
        self.now = now
        self.tg = FakeTelegram()
        self.http = FixtureHttp(routes)
        self.state = State(None, now)
        if owner is not None:
            self.state.owner_chat_id = owner
        self.secrets = secrets or Secrets(bot_token=TOKEN, freelancehunt_token=FH_TOKEN)
        self.stream = io.StringIO()
        self.log = SafeLog(self.secrets.values(), stream=self.stream, github=False)
        self.slept: list[float] = []
        self.ctx = Context(config, self.secrets, self.state, self.tg, self.http, self.log,
                           clock=lambda: self.now, sleep=self.slept.append)
        if sources is not None:
            # stub sources are not in settings.toml: describe them so /sources and /status see them
            config.sources = {s.name: dict(s.cfg) for s in sources}
        self.engine = Engine(self.ctx, sources=sources)

    # -- actions ---------------------------------------------------------------------------
    def say(self, text: str, chat_id: int = OWNER, chat_type: str = "private") -> str:
        before = len(self.tg.sent)
        self.tg.push_message(text, chat_id=chat_id, chat_type=chat_type)
        self.engine.process_updates()
        return "\n".join(self.tg.texts[before:])

    def press(self, data: str, chat_id: int = OWNER, message_id: int = 1001) -> str | None:
        before = len(self.tg.answers)
        self.tg.push_callback(data, chat_id=chat_id, message_id=message_id)
        self.engine.process_updates()
        return self.tg.answers[-1]["text"] if len(self.tg.answers) > before else None

    def cycle(self):
        return self.engine.run_cycle()

    def advance(self, **kwargs: Any) -> None:
        self.now = self.now + timedelta(**kwargs)

    # -- views -----------------------------------------------------------------------------
    @property
    def cards(self) -> list[dict[str, Any]]:
        """Sent messages that are job cards (they carry the job buttons)."""
        out = []
        for message in self.tg.sent:
            rows = (message.get("reply_markup") or {}).get("inline_keyboard") or []
            if any(str(b.get("callback_data", "")).startswith("j:") for row in rows for b in row):
                out.append(message)
        return out

    @property
    def logs(self) -> str:
        return "\n".join(self.log.lines)

    def sid_of(self, message: dict[str, Any]) -> str:
        for row in message["reply_markup"]["inline_keyboard"]:
            for button in row:
                data = str(button.get("callback_data", ""))
                if data.startswith("j:"):
                    return data.split(":", 2)[2]
        raise AssertionError("no job button")

    def assert_messages_valid(self) -> None:
        for message in self.tg.sent:
            if message.get("parse_mode") == "HTML":
                assert telegram_html_problems(message["text"]) == [], message["text"][:300]
            assert visible_length(message["text"]) <= 4096


@pytest.fixture
def harness(config, now):
    """Engine on the three real sources, answered from the example files."""
    return Harness(config, now)


@pytest.fixture
def make_harness(config, now):
    def factory(**kwargs: Any) -> Harness:
        return Harness(config, kwargs.pop("now", now), **kwargs)
    return factory
