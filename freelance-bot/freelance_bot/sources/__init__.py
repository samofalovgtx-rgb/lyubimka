"""Job sources. To add a site: write a Source subclass and register its type here."""

from __future__ import annotations

from typing import Any, Mapping

from ..config import Config, Secrets
from ..net import HttpClient
from .base import (
    FetchResult,
    Source,
    SourceError,
    SourceFormatError,
    SourceUnavailable,
)
from .freelancehunt import FreelancehuntSource
from .freelancer import FreelancerSource
from .rss import RssSource

SOURCE_TYPES: dict[str, type[Source]] = {
    FreelancerSource.type_name: FreelancerSource,
    FreelancehuntSource.type_name: FreelancehuntSource,
    RssSource.type_name: RssSource,
}

__all__ = [
    "FetchResult", "Source", "SourceError", "SourceFormatError", "SourceUnavailable",
    "SOURCE_TYPES", "build_sources", "source_enabled",
]


def source_enabled(name: str, cfg: Mapping[str, Any], toggles: Mapping[str, Any] | None) -> bool:
    """A source is on when the config enables it, unless the owner switched it in Telegram."""
    if toggles and name in toggles:
        return bool(toggles[name])
    return bool(cfg.get("enabled", True))


def build_sources(
    config: Config,
    http: HttpClient,
    secrets: Secrets,
    cursors: dict[str, dict[str, Any]],
    ui_language: str = "ru",
) -> list[Source]:
    """Create every source described in the config (enabled or not), in config order."""
    sources: list[Source] = []
    for name, cfg in config.sources.items():
        source_type = str(cfg.get("type") or name)
        cls = SOURCE_TYPES.get(source_type)
        if cls is None:
            continue  # unknown type: ignored, reported by /status as "unknown source type"
        sources.append(cls(name, cfg, http, secrets, cursors.setdefault(name, {}), ui_language))
    return sources
