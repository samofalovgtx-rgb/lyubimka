"""Offline stand-ins: recorded-style answers instead of the network.

Used by ``run-once --dry-run``, by the preview picture and by the tests. The example files
live in ``freelance_bot/fixtures`` and follow the documented formats of each site.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

from .net import HttpError, HttpResponse, host_of

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# host -> file with the answer
ROUTES = {
    "www.freelancer.com": "freelancer_active.json",
    "api.freelancehunt.com": "freelancehunt_projects.json",
    "freelance.ua": "freelance_ua.rss.xml",
    "bank.gov.ua": "nbu_exchange.json",
}


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


def fixture_now() -> datetime:
    """The moment the example data is "fresh" at (job ages are relative to it)."""
    meta = json.loads(fixture_bytes("meta.json").decode("utf-8"))
    return datetime.fromisoformat(meta["now"])


class FixtureHttp:
    """Looks like :class:`HttpClient`, answers from files. Records what was asked."""

    def __init__(self, routes: Mapping[str, Any] | None = None):
        self.routes: dict[str, Any] = dict(ROUTES if routes is None else routes)
        self.requests_made = 0
        self.calls: list[dict[str, Any]] = []

    def pause(self, seconds: float) -> None:  # no waiting offline
        return None

    def get(self, url: str, *, params: Any = None, headers: Mapping[str, str] | None = None,
            accept: str = "application/json", ok_statuses: tuple[int, ...] = (200,)) -> HttpResponse:
        self.requests_made += 1
        host = host_of(url)
        pairs = list(params.items()) if isinstance(params, Mapping) else list(params or [])
        self.calls.append({"url": url, "host": host, "params": pairs, "headers": dict(headers or {})})
        route = self.routes.get(host)
        if route is None:
            raise HttpError(f"{host}: connection error")
        if isinstance(route, Exception):
            raise route
        if callable(route):
            route = route(url, dict(pairs))
            if isinstance(route, Exception):
                raise route
        if host == "api.freelancehunt.com" and route == "freelancehunt_projects.json":
            page = dict(pairs).get("page[number]", 1)
            if int(page) > 1:
                route = "freelancehunt_empty.json"
        content = route if isinstance(route, bytes) else fixture_bytes(str(route))
        return HttpResponse(status=200, headers={"Content-Type": accept}, content=content, url=url)
