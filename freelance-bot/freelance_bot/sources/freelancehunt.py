"""Freelancehunt API v2 (the project list is public; a personal token is optional).

Format confirmed from the API documentation example quoted in the ``freelancehunt-api``
package on PyPI: ``GET https://api.freelancehunt.com/v2/projects`` with
``Authorization: Bearer <token>``, filters like ``filter[skill_id]`` and ``page[number]``;
the answer is ``{"data": [{"id", "type", "attributes": {...}, "links": {...}}], "links": {...}}``.
See ``docs/SOURCES.md``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..net import HttpError
from ..models import Job, ensure_utc, to_float, to_int
from ..textutil import clean_text, detect_language, one_line, strip_tags
from .base import FetchResult, Source, SourceError, SourceFormatError, SourceUnavailable


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def parse_project(item: Any, now: datetime, source: str = "freelancehunt", label: str = "Freelancehunt") -> Job | None:
    """One ``data[]`` element -> Job. None for projects that are closed or invitation-only."""
    if not isinstance(item, dict):
        raise TypeError("project is not an object")
    project_id = item["id"]
    attrs = item.get("attributes")
    if not isinstance(attrs, dict):
        raise TypeError("attributes are missing")
    title = one_line(strip_tags(attrs.get("name")))
    if not title:
        raise ValueError("name is empty")

    if attrs.get("is_personal"):
        return None  # a personal offer to one freelancer
    expired_at = _parse_time(attrs.get("expired_at"))
    if expired_at is not None and expired_at < now:
        return None

    description = strip_tags(attrs.get("description_html")) or clean_text(attrs.get("description"))
    links = item.get("links") if isinstance(item.get("links"), dict) else {}
    self_link = links.get("self") if isinstance(links.get("self"), dict) else {}
    url = str(self_link.get("web") or f"https://freelancehunt.com/project/{project_id}.html")

    budget = attrs.get("budget") if isinstance(attrs.get("budget"), dict) else {}
    amount = to_float(budget.get("amount")) or None
    currency = str(budget.get("currency") or "").upper() or None

    skills = []
    for skill in attrs.get("skills") or []:
        if isinstance(skill, dict) and skill.get("name"):
            skills.append(one_line(str(skill["name"])))

    flags = []
    if attrs.get("is_only_for_plus"):
        flags.append("plus_only")
    if attrs.get("is_premium"):
        flags.append("premium")
    if attrs.get("is_remote_job"):
        flags.append("remote_job")   # a vacancy-like listing rather than a one-off project
    if attrs.get("location"):
        # A city is attached. Whether that always means on-site work is not confirmed, so this
        # only lowers the score a little instead of hiding the project.
        flags.append("located")

    return Job(
        source=source,
        source_id=str(project_id),
        title=title,
        description=description,
        url=url,
        budget_min=amount,
        budget_max=amount,
        currency=currency if amount else None,
        job_type="fixed" if amount else "unknown",
        skills=skills,
        bids=to_int(attrs.get("bid_count")),
        posted_at=_parse_time(attrs.get("published_at")),
        language=detect_language(f"{title}\n{description}", default="uk"),
        flags=flags,
        source_label=label,
    )


def extract_projects(payload: Any) -> list[Any]:
    if not isinstance(payload, dict):
        raise SourceFormatError(f"answer is {type(payload).__name__}, expected an object")
    if isinstance(payload.get("error"), dict):
        title = one_line(str(payload["error"].get("title") or "error"))[:80]
        raise SourceError(f"API error: {title}")
    data = payload.get("data")
    if not isinstance(data, list):
        keys = ", ".join(sorted(str(k) for k in payload.keys())[:12])
        raise SourceFormatError(f"no data list (top keys: {keys})")
    return data


class FreelancehuntSource(Source):
    type_name = "freelancehunt"

    def check_available(self) -> None:
        # The list of projects is public (checked live from GitHub on 2026-12-22: HTTP 200
        # without a token), so the token is optional. If the site starts to refuse anonymous
        # requests, fetch() reports that the token is needed.
        return None

    def fetch(self, now: datetime) -> FetchResult:
        self.check_available()
        base_url = str(self.cfg.get("base_url") or "https://api.freelancehunt.com/v2").rstrip("/")
        token = self.secrets.freelancehunt_token
        headers = {"Accept-Language": self.ui_language if self.ui_language in ("uk", "ru", "en") else "uk"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        pages = max(1, min(5, int(self.cfg.get("pages") or 1)))
        skill_ids = str(self.cfg.get("skill_ids") or "").replace(" ", "")
        result = FetchResult()
        seen: set[str] = set()
        for page in range(1, pages + 1):
            params: list[tuple[str, Any]] = [("page[number]", page)]
            if skill_ids:
                params.append(("filter[skill_id]", skill_ids))
            result.requests += 1
            try:
                payload = self.http.get(f"{base_url}/projects", params=params, headers=headers).json()
            except HttpError as exc:
                if exc.status in (401, 403) and not token:
                    raise SourceUnavailable("source_hint_fh_token") from None
                if exc.status == 401:
                    raise SourceError("the Freelancehunt token was rejected (HTTP 401)") from None
                if page == 1:
                    raise SourceError(str(exc)) from None
                result.notes.append(f"page {page} failed")
                break
            projects = extract_projects(payload)
            for item in projects:
                try:
                    job = parse_project(item, now, self.name, self.label)
                except (KeyError, TypeError, ValueError, AttributeError):
                    result.skipped += 1
                    continue
                if job is None:
                    result.skipped += 1
                    continue
                if job.source_id not in seen:
                    seen.add(job.source_id)
                    result.jobs.append(job)
            if not projects:
                break
        return result
