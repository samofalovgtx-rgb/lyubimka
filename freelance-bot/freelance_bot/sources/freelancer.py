"""Freelancer.com public projects API.

Endpoint and parameter names are taken from the official SDK (``freelancersdk`` on PyPI):
``GET /api/projects/0.1/projects/active/`` with ``query``, ``limit``, ``offset``,
``full_description``, ``job_details``, ``languages[]``, ``sort_field``. The answer is
``{"status": "success", "result": {"projects": [...]}}``. See ``docs/SOURCES.md``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..net import HttpError
from ..models import Job, from_timestamp, to_float, to_int
from ..textutil import clean_text, detect_language, one_line, strip_tags
from .base import FetchResult, Source, SourceError, SourceFormatError

API_PATH = "/api/projects/0.1/projects/active/"


def parse_project(item: Any, base_url: str, source: str = "freelancer", label: str = "Freelancer.com") -> Job | None:
    """One project object -> Job. Returns None for projects that cannot be bid on.

    Raises KeyError/TypeError/ValueError when a required field is missing or has a wrong type;
    the caller counts such items as skipped.
    """
    if not isinstance(item, dict):
        raise TypeError("project is not an object")
    project_id = item["id"]
    title = one_line(strip_tags(item.get("title")))
    if not title:
        raise ValueError("title is empty")

    if item.get("deleted") or item.get("nonpublic") or item.get("hireme"):
        return None
    status = str(item.get("status") or "active").lower()
    frontend_status = str(item.get("frontend_project_status") or "open").lower()
    if status != "active" or frontend_status != "open":
        return None

    description = strip_tags(item.get("description") or item.get("preview_description"))
    seo_url = str(item.get("seo_url") or "").strip().lstrip("/")
    base = base_url.rstrip("/")
    url = f"{base}/projects/{seo_url}" if seo_url else f"{base}/projects/{project_id}"

    currency = item.get("currency") if isinstance(item.get("currency"), dict) else {}
    code = str(currency.get("code") or "").upper() or None
    usd_rate = to_float(currency.get("exchange_rate"))
    budget = item.get("budget") if isinstance(item.get("budget"), dict) else {}
    budget_min = to_float(budget.get("minimum")) or None
    budget_max = to_float(budget.get("maximum")) or None

    raw_type = str(item.get("type") or "").lower()
    job_type = raw_type if raw_type in ("fixed", "hourly") else "unknown"

    skills = []
    for job in item.get("jobs") or []:
        if isinstance(job, dict) and job.get("name"):
            skills.append(one_line(str(job["name"])))

    bid_stats = item.get("bid_stats") if isinstance(item.get("bid_stats"), dict) else {}
    upgrades = item.get("upgrades") if isinstance(item.get("upgrades"), dict) else {}
    flags = []
    if upgrades.get("fulltime"):
        flags.append("fulltime")
    if upgrades.get("NDA") or item.get("nda"):
        flags.append("nda")
    if upgrades.get("sealed"):
        flags.append("sealed")
    if upgrades.get("urgent") or item.get("urgent"):
        flags.append("urgent")
    if upgrades.get("qualified"):
        flags.append("qualified")
    if item.get("local"):
        flags.append("local")

    language = str(item.get("language") or "").lower()[:2]
    if language not in ("en", "ru", "uk"):
        language = language or detect_language(f"{title}\n{description}", default="en")

    return Job(
        source=source,
        source_id=str(project_id),
        title=title,
        description=clean_text(description),
        url=url,
        budget_min=budget_min,
        budget_max=budget_max,
        currency=code,
        job_type=job_type,
        skills=skills,
        bids=to_int(bid_stats.get("bid_count")),
        posted_at=from_timestamp(item.get("time_submitted") or item.get("submitdate")),
        language=language,
        usd_rate=usd_rate if usd_rate and usd_rate > 0 else None,
        flags=flags,
        source_label=label,
    )


def extract_projects(payload: Any) -> list[Any]:
    """Pull the project list out of the API answer or explain what is wrong with it."""
    if not isinstance(payload, dict):
        raise SourceFormatError(f"answer is {type(payload).__name__}, expected an object")
    if str(payload.get("status") or "").lower() == "error":
        code = payload.get("error_code") or "unknown"
        raise SourceError(f"API error: {one_line(str(code))[:80]}")
    result = payload.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("projects"), list):
        keys = ", ".join(sorted(str(k) for k in payload.keys())[:12])
        inner = ", ".join(sorted(str(k) for k in result.keys())[:12]) if isinstance(result, dict) else "-"
        raise SourceFormatError(f"no result.projects list (top keys: {keys}; result keys: {inner})")
    return result["projects"]


class FreelancerSource(Source):
    type_name = "freelancer"

    def _params(self, query: str | None, minimal: bool = False) -> list[tuple[str, Any]]:
        limit = max(1, min(100, int(self.cfg.get("limit") or 50)))
        params: list[tuple[str, Any]] = [("limit", limit), ("offset", 0), ("full_description", "true")]
        if query:
            params.append(("query", query))
        if minimal:
            return params
        params.append(("job_details", "true"))
        params.append(("sort_field", "time_updated"))
        for language in self.cfg.get("languages") or []:
            params.append(("languages[]", str(language)))
        return params

    def _next_queries(self) -> list[str | None]:
        """Queries for this cycle: a rotating slice, or all of them on the very first fetch.

        The first fetch walks every query once so that everything already on the site is
        marked as seen; later cycles only take a few queries each.
        """
        queries = [str(q) for q in self.cfg.get("queries") or [] if str(q).strip()]
        per_cycle = max(0, int(self.cfg.get("queries_per_cycle") or 4))
        picked: list[str | None] = []
        if self.cfg.get("latest", True) or not queries:
            picked.append(None)  # no query = simply the most recently updated projects
        if queries and per_cycle:
            start = int(self.cursor.get("next_query") or 0) % len(queries)
            count = len(queries) if not self.cursor.get("primed") else min(per_cycle, len(queries))
            picked.extend(queries[(start + i) % len(queries)] for i in range(count))
            self._next_start = (start + count) % len(queries)
        return picked

    def _request(self, url: str, query: str | None, headers: dict[str, str], result: FetchResult) -> Any:
        result.requests += 1
        try:
            return self.http.get(url, params=self._params(query), headers=headers).json()
        except HttpError as exc:
            if exc.status != 400:
                raise
        # The API rejected a parameter: retry once with the smallest safe set.
        result.requests += 1
        if "minimal-params" not in result.notes:
            result.notes.append("minimal-params")
        return self.http.get(url, params=self._params(query, minimal=True), headers=headers).json()

    def fetch(self, now: datetime) -> FetchResult:
        base_url = str(self.cfg.get("base_url") or "https://www.freelancer.com").rstrip("/")
        url = base_url + API_PATH
        headers = {}
        if self.secrets.freelancer_token:
            headers["Freelancer-OAuth-V1"] = self.secrets.freelancer_token
        result = FetchResult()
        seen: set[str] = set()
        skipped: set[str] = set()
        errors: list[str] = []
        succeeded = 0
        self._next_start = None
        queries = self._next_queries()
        pause = float(self.cfg.get("pause_seconds", 0.5) or 0)
        for index, query in enumerate(queries):
            if index:
                self.http.pause(pause)
            try:
                projects = extract_projects(self._request(url, query, headers, result))
            except HttpError as exc:
                if exc.status in (401, 403):
                    raise SourceError(f"{exc} (the site may now require a token)") from None
                errors.append(str(exc))
                if exc.status is None or exc.status == 429 or exc.status >= 500:
                    break  # the site is down or asks us to slow down: do not push it
                continue
            except SourceError as exc:
                errors.append(str(exc))
                continue
            succeeded += 1
            for item in projects:
                # the same project comes back for several queries: count a skipped one once
                key = str(item.get("id") or item.get("title")) if isinstance(item, dict) else repr(item)[:80]
                try:
                    job = parse_project(item, base_url, self.name, self.label)
                except (KeyError, TypeError, ValueError, AttributeError):
                    job = None
                if job is None:
                    if key not in skipped:
                        skipped.add(key)
                        result.skipped += 1
                    continue
                if job.source_id not in seen:
                    seen.add(job.source_id)
                    result.jobs.append(job)
        if not succeeded:
            raise SourceError(errors[0] if errors else "no requests were made")
        if self._next_start is not None:
            self.cursor["next_query"] = self._next_start
        if errors:
            result.notes.append(f"partial: {len(errors)} of {len(queries)} requests failed")
        else:
            self.cursor["primed"] = True
        return result
