"""Адаптеры источника ленты. Каждый отдаёт async-поток RawMessage."""
from __future__ import annotations

from .base import ProtectionError, SourceError


def make_source(cfg: dict, notify=None):
    kind = cfg["source"].get("type", "ws")
    if kind == "ws":
        from .ws import WSSource
        return WSSource(cfg)
    if kind == "poll":
        from .poll import PollSource
        return PollSource(cfg)
    if kind == "dom":
        from .dom import DOMSource
        return DOMSource(cfg, notify=notify)
    raise SourceError(f"неизвестный source.type: {kind}")


__all__ = ["make_source", "ProtectionError", "SourceError"]
