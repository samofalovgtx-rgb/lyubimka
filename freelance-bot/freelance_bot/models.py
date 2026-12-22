"""Normalised job model shared by every source."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .textutil import normalize_for_match

_FP_STRIP_RE = re.compile(r"[\W\d_]+", re.UNICODE)


@dataclass
class Job:
    """One freelance job in a source-independent form."""

    source: str                      # machine name of the source, e.g. "freelancer"
    source_id: str                   # id inside the source
    title: str                       # plain text, not escaped
    description: str = ""            # plain text, not escaped
    url: str = ""
    budget_min: float | None = None
    budget_max: float | None = None
    currency: str | None = None      # ISO code: USD, UAH, EUR...
    job_type: str = "unknown"        # "fixed" | "hourly" | "unknown"
    skills: list[str] = field(default_factory=list)
    bids: int | None = None
    posted_at: datetime | None = None  # timezone-aware UTC
    language: str | None = None      # "uk" | "ru" | "en"
    client: dict[str, Any] = field(default_factory=dict)
    usd_rate: float | None = None    # USD for one unit of `currency`, when the source provides it
    flags: list[str] = field(default_factory=list)  # e.g. "plus_only", "nda", "fulltime", "urgent"
    source_label: str = ""           # human name of the source, e.g. "Freelancer.com"

    @property
    def uid(self) -> str:
        return f"{self.source}:{self.source_id}"

    @property
    def has_budget(self) -> bool:
        return bool(self.budget_min or self.budget_max)

    @property
    def budget_top(self) -> float | None:
        """The upper end of the budget (or the single stated number)."""
        values = [v for v in (self.budget_max, self.budget_min) if v]
        return max(values) if values else None

    def fingerprint(self) -> str | None:
        """Content fingerprint used to catch the same job reposted under another id or site."""
        title = _FP_STRIP_RE.sub("", normalize_for_match(self.title))
        body = _FP_STRIP_RE.sub("", normalize_for_match(self.description))[:120]
        if len(title) < 12 and len(body) < 40:
            return None  # too generic ("Нужен сайт") to be a reliable fingerprint
        if len(title) < 20 and not body:
            return None
        raw = f"{title}|{body}".encode("utf-8")
        return hashlib.sha1(raw).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["posted_at"] = self.posted_at.isoformat() if self.posted_at else None
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Job":
        known = {f for f in cls.__dataclass_fields__}  # tolerate fields from other versions
        clean = {k: v for k, v in data.items() if k in known}
        posted = clean.get("posted_at")
        if isinstance(posted, str):
            try:
                clean["posted_at"] = ensure_utc(datetime.fromisoformat(posted))
            except ValueError:
                clean["posted_at"] = None
        return cls(**clean)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def from_timestamp(value: Any) -> datetime | None:
    """Unix seconds (int/float/str) -> aware UTC datetime; None when the value is unusable."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number > 1e11:  # milliseconds
        number /= 1000.0
    try:
        return datetime.fromtimestamp(number, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", ".").replace(" ", "").replace("\u202f", ""))
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def to_int(value: Any) -> int | None:
    number = to_float(value)
    return int(number) if number is not None else None
