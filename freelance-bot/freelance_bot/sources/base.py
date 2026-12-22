"""Common interface for job sources.

A source turns one site's API or feed into a list of normalised :class:`Job` objects.
Sources never talk to Telegram and never touch the state directly: the engine wraps every
call, so a failure in one source cannot break the cycle or the other sources.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from ..config import Secrets
from ..net import HttpClient
from ..models import Job


class SourceError(Exception):
    """Fetching or parsing failed. The text is short and safe to log and to show the owner."""


class SourceFormatError(SourceError):
    """The site answered, but the structure is not what the parser expects."""


class SourceUnavailable(Exception):
    """The source cannot work in this setup (for example, no API token yet).

    ``hint`` is a locale key with a friendly explanation for the owner. This is not an error:
    the source is simply skipped.
    """

    def __init__(self, hint: str):
        super().__init__(hint)
        self.hint = hint


@dataclass
class FetchResult:
    jobs: list[Job] = field(default_factory=list)
    skipped: int = 0                 # items the parser had to skip (broken or not open)
    requests: int = 0                # HTTP requests made
    notes: list[str] = field(default_factory=list)  # short technical notes for /status


class Source:
    """Base class. Subclasses implement :meth:`fetch`."""

    type_name = "base"

    def __init__(
        self,
        name: str,
        cfg: Mapping[str, Any],
        http: HttpClient,
        secrets: Secrets,
        cursor: dict[str, Any] | None = None,
        ui_language: str = "ru",
    ) -> None:
        self.name = name
        self.cfg = dict(cfg)
        self.http = http
        self.secrets = secrets
        self.cursor = cursor if cursor is not None else {}   # small persisted memory of the source
        self.ui_language = ui_language
        self.label = str(self.cfg.get("label") or name)

    def check_available(self) -> None:
        """Raise :class:`SourceUnavailable` when the source cannot be used right now."""

    def fetch(self, now: datetime) -> FetchResult:  # pragma: no cover - interface
        raise NotImplementedError


def first_item_keys(items: Any) -> list[str]:
    """Keys of the first item of a list: handy for format diagnostics."""
    if isinstance(items, list) and items and isinstance(items[0], dict):
        return sorted(str(k) for k in items[0].keys())
    return []
