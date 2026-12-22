"""Configuration: TOML files (editable, with comments) plus overrides the owner sets in Telegram.

Layout:
* ``config/settings.toml``  - general settings and sources
* ``config/keywords.toml``  - keyword lists for categories and stop-lists
* ``config/portfolio.toml`` - portfolio demos used in draft replies
* ``config/drafts.toml``    - draft reply templates

Secrets never live in these files: they come from environment variables only.
"""

from __future__ import annotations

import copy
import os
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent

CATEGORIES = ("sites", "bots", "data", "manual")
LANGS = ("ru", "uk")

ENV_TOKEN = "TELEGRAM_BOT_TOKEN"
ENV_CHAT_ID = "TELEGRAM_CHAT_ID"
ENV_FH_TOKEN = "FREELANCEHUNT_TOKEN"
ENV_FL_TOKEN = "FREELANCER_OAUTH_TOKEN"
ENV_ANTHROPIC = "ANTHROPIC_API_KEY"
ENV_ANTHROPIC_MODEL = "ANTHROPIC_MODEL"

_TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,}$")


class ConfigError(Exception):
    """The configuration files are broken; the message is safe to show to the owner."""


def config_dir() -> Path:
    return Path(os.environ.get("FREELANCE_BOT_CONFIG_DIR") or PROJECT_DIR / "config")


def data_dir() -> Path:
    return Path(os.environ.get("FREELANCE_BOT_DATA_DIR") or PROJECT_DIR / "data")


def load_dotenv(path: Path | None = None) -> list[str]:
    """Read ``KEY=VALUE`` lines from ``.env`` into the environment (existing values win).

    Returns the names that were set. Values are never logged.
    """
    path = path or PROJECT_DIR / ".env"
    loaded: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return loaded
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.lower().startswith("export "):
            key = key[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key) and value and not os.environ.get(key):
            os.environ[key] = value
            loaded.append(key)
    return loaded


def looks_like_bot_token(value: str | None) -> bool:
    return bool(value and _TOKEN_RE.match(value.strip()))


@dataclass
class Secrets:
    """Secrets from the environment. ``repr`` never shows the values."""

    bot_token: str = field(default="", repr=False)
    chat_id: int | None = field(default=None, repr=False)
    freelancehunt_token: str = field(default="", repr=False)
    freelancer_token: str = field(default="", repr=False)
    anthropic_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Secrets":
        env = os.environ if env is None else env  # type: ignore[assignment]
        chat_raw = (env.get(ENV_CHAT_ID) or "").strip()
        chat_id: int | None = None
        if re.fullmatch(r"-?\d{1,20}", chat_raw):
            chat_id = int(chat_raw)
        return cls(
            bot_token=(env.get(ENV_TOKEN) or "").strip(),
            chat_id=chat_id,
            freelancehunt_token=(env.get(ENV_FH_TOKEN) or "").strip(),
            freelancer_token=(env.get(ENV_FL_TOKEN) or "").strip(),
            anthropic_key=(env.get(ENV_ANTHROPIC) or "").strip(),
        )

    def values(self) -> list[str]:
        """Every secret value (and the chat id) for log masking."""
        out = [self.bot_token, self.freelancehunt_token, self.freelancer_token, self.anthropic_key]
        if self.chat_id is not None:
            out.append(str(self.chat_id))
        return [v for v in out if v]


# --- settings the owner can change from Telegram ---------------------------------------------


@dataclass
class Settings:
    """Effective settings: defaults from ``settings.toml`` + overrides saved in the state."""

    language: str = "ru"
    timezone: str = "Europe/Kyiv"
    weekly_goal_usd: float = 300.0
    assumed_avg_order_usd: float = 25.0
    max_per_cycle: int = 8
    starter_count: int = 5
    score_threshold: int = 55
    min_budget_uah: float = 500.0
    min_budget_usd: float = 12.0
    show_no_budget: bool = True
    quiet_hours: str = ""          # "23-8" or "" (off)
    digest_hour: int = -1          # 0..23 or -1 (off)
    weekly_summary: bool = True
    weekly_summary_hour: int = 9
    paused: bool = False
    serve_interval_minutes: int = 5
    seen_ttl_days: int = 21
    queue_ttl_hours: int = 72
    queue_max: int = 200
    max_age_hours: int = 72
    integrity_filter: bool = True
    skip_plus_only: bool = True
    fail_alert_after: int = 3
    send_delay_seconds: float = 1.1

    # Only these can be changed from Telegram; the rest are edited in settings.toml.
    OVERRIDABLE = (
        "language", "weekly_goal_usd", "score_threshold", "min_budget_uah", "min_budget_usd",
        "quiet_hours", "digest_hour", "paused",
    )

    @classmethod
    def build(cls, general: dict[str, Any], overrides: dict[str, Any] | None = None) -> "Settings":
        settings = cls()
        for source, allowed in ((general, None), (overrides or {}, cls.OVERRIDABLE)):
            for f in fields(cls):
                if f.name not in source or (allowed is not None and f.name not in allowed):
                    continue
                value = _coerce(source[f.name], getattr(settings, f.name))
                if value is not None:
                    setattr(settings, f.name, value)
        settings._sanitize()
        return settings

    def _sanitize(self) -> None:
        if self.language not in LANGS:
            self.language = "ru"
        self.score_threshold = _clamp(self.score_threshold, 0, 100)
        self.max_per_cycle = _clamp(self.max_per_cycle, 1, 20)
        self.starter_count = _clamp(self.starter_count, 0, 10)
        self.min_budget_uah = max(0.0, self.min_budget_uah)
        self.min_budget_usd = max(0.0, self.min_budget_usd)
        self.weekly_goal_usd = max(0.0, self.weekly_goal_usd)
        self.assumed_avg_order_usd = max(1.0, self.assumed_avg_order_usd)
        self.digest_hour = self.digest_hour if 0 <= self.digest_hour <= 23 else -1
        self.weekly_summary_hour = _clamp(self.weekly_summary_hour, 0, 23)
        self.serve_interval_minutes = _clamp(self.serve_interval_minutes, 1, 120)
        self.seen_ttl_days = _clamp(self.seen_ttl_days, 2, 90)
        self.queue_ttl_hours = _clamp(self.queue_ttl_hours, 1, 24 * 14)
        self.queue_max = _clamp(self.queue_max, 10, 1000)
        self.fail_alert_after = _clamp(self.fail_alert_after, 1, 50)
        self.send_delay_seconds = min(5.0, max(0.0, self.send_delay_seconds))
        if parse_quiet_hours(self.quiet_hours) is None:
            self.quiet_hours = ""


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def _coerce(value: Any, example: Any) -> Any:
    """Convert a raw value to the type of ``example``; None when it cannot be converted."""
    try:
        if isinstance(example, bool):
            if isinstance(value, bool):
                return value
            if isinstance(value, str):
                return value.strip().lower() in ("1", "true", "yes", "on", "да")
            return bool(value)
        if isinstance(example, int):
            return int(float(value))
        if isinstance(example, float):
            return float(value)
        if isinstance(example, str):
            return str(value)
    except (TypeError, ValueError):
        return None
    return value


def parse_quiet_hours(value: str | None) -> tuple[int, int] | None:
    """'23-8' -> (23, 8); '' -> None is "off". Returns None for anything that is not a range."""
    match = re.fullmatch(r"\s*(\d{1,2})\s*[-–—:]\s*(\d{1,2})\s*", value or "")
    if not match:
        return None
    start, end = int(match.group(1)), int(match.group(2))
    if start > 24 or end > 24:
        return None
    start, end = start % 24, end % 24
    if start == end:
        return None
    return start, end


def in_quiet_hours(value: str | None, hour: int) -> bool:
    span = parse_quiet_hours(value)
    if span is None:
        return False
    start, end = span
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end


# --- the config files -------------------------------------------------------------------------


@dataclass
class Config:
    """Everything read from the TOML files (no secrets, no owner overrides)."""

    general: dict[str, Any] = field(default_factory=dict)
    currency: dict[str, Any] = field(default_factory=dict)
    http: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    ai: dict[str, Any] = field(default_factory=dict)
    categories: dict[str, list[str]] = field(default_factory=dict)
    stop_words: list[str] = field(default_factory=list)
    penalty_words: list[str] = field(default_factory=list)
    integrity_words: list[str] = field(default_factory=list)
    easy_words: list[str] = field(default_factory=list)
    hard_words: list[str] = field(default_factory=list)
    portfolio: dict[str, Any] = field(default_factory=dict)
    drafts: dict[str, Any] = field(default_factory=dict)

    def settings(self, overrides: dict[str, Any] | None = None) -> Settings:
        return Settings.build(self.general, overrides)

    def copy(self) -> "Config":
        return copy.deepcopy(self)


def _flatten_lang_lists(table: Any) -> list[str]:
    """A table like {en=[...], ru=[...], uk=[...]} or a plain list -> one de-duplicated list."""
    items: list[str] = []
    if isinstance(table, dict):
        for value in table.values():
            items.extend(_flatten_lang_lists(value))
    elif isinstance(table, (list, tuple)):
        items.extend(str(v) for v in table if isinstance(v, (str, int, float)))
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError as exc:
        raise ConfigError(f"config file is missing: {path.name}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config file {path.name} has a syntax error: {exc}") from exc


def load_config(directory: Path | None = None) -> Config:
    directory = Path(directory) if directory else config_dir()
    settings = _read_toml(directory / "settings.toml")
    keywords = _read_toml(directory / "keywords.toml")
    portfolio = _read_toml(directory / "portfolio.toml")
    drafts = _read_toml(directory / "drafts.toml")

    categories = {
        name: _flatten_lang_lists((keywords.get("categories") or {}).get(name)) for name in CATEGORIES
    }
    for name, words in categories.items():
        if not words:
            raise ConfigError(f"keywords.toml: category '{name}' has no keywords")

    sources = settings.get("sources") or {}
    if not isinstance(sources, dict) or not sources:
        raise ConfigError("settings.toml: no [sources.*] sections")

    return Config(
        general=dict(settings.get("general") or {}),
        currency=dict(settings.get("currency") or {}),
        http=dict(settings.get("http") or {}),
        sources={str(k): dict(v) for k, v in sources.items() if isinstance(v, dict)},
        ai=dict(settings.get("ai") or {}),
        categories=categories,
        stop_words=_flatten_lang_lists(keywords.get("stop_words")),
        penalty_words=_flatten_lang_lists(keywords.get("penalty_words")),
        integrity_words=_flatten_lang_lists(keywords.get("integrity")),
        easy_words=_flatten_lang_lists(keywords.get("easy_words")),
        hard_words=_flatten_lang_lists(keywords.get("hard_words")),
        portfolio=portfolio,
        drafts=drafts,
    )


# --- keyword overrides from Telegram ----------------------------------------------------------

KEYWORD_LISTS = CATEGORIES + ("stop",)


def effective_keywords(config: Config, overrides: dict[str, Any] | None) -> dict[str, list[str]]:
    """Config lists with the owner's additions and removals applied.

    ``overrides`` has the shape ``{"add": {list_name: [...]}, "remove": {list_name: [...]}}``.
    """
    overrides = overrides or {}
    added = overrides.get("add") or {}
    removed = overrides.get("remove") or {}
    base = {name: list(config.categories.get(name, [])) for name in CATEGORIES}
    base["stop"] = list(config.stop_words)
    out: dict[str, list[str]] = {}
    for name, words in base.items():
        gone = {str(w).strip().lower() for w in removed.get(name, [])}
        merged = [w for w in words if w.strip().lower() not in gone]
        present = {w.strip().lower() for w in merged}
        for word in added.get(name, []):
            word = str(word).strip()
            if word and word.lower() not in present:
                merged.append(word)
                present.add(word.lower())
        out[name] = merged
    return out
