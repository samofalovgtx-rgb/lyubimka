"""Live check of the public sources. Needs no secrets.

Runs in GitHub Actions on every push to the work branch. Whoever reads the result may see
only the run's annotations (not the raw log), so everything important is packed into a few
compact ``::notice`` / ``::warning`` / ``::error`` lines: HTTP status, how many items came
back, which keys the answer has, one shortened normalised sample and, when something breaks,
the exception with the field that caused it.

The job itself never fails because of the network: problems are reported, not raised.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

from . import __version__
from .config import ENV_FH_TOKEN, Config, ConfigError, Secrets, load_config
from .currency import Rates, fallback_rates, parse_nbu
from .drafts import build_draft
from .i18n import Translator
from .logsafe import annotation, redact
from .models import Job
from .net import HttpClient, HttpError, HttpResponse, host_of
from .scoring import Scorer
from .sources import freelancehunt as fh
from .sources import freelancer as fl
from .sources import rss
from .sources.base import SourceError, first_item_keys
from .telegram.htmlcheck import telegram_html_problems
from .telegram.render import render_job, visible_length
from .textutil import one_line, truncate

MAX_PER_LEVEL = 8
MAX_CHARS = 2900

# Feeds that are NOT used by the bot yet: the self-test only looks whether they exist, so a
# later version can add them with confidence. See docs/SOURCES.md.
CANDIDATE_FEEDS = (
    ("freelancer.com rss", "https://www.freelancer.com/rss.xml"),
    ("guru.com rss", "https://www.guru.com/rss/jobs/"),
    ("jobs.wordpress.net feed", "https://jobs.wordpress.net/feed/"),
    ("freelancehunt rss (guess 1)", "https://freelancehunt.com/projects.rss"),
    ("freelancehunt rss (guess 2)", "https://freelancehunt.com/rss/projects"),
)


@dataclass
class Finding:
    level: str
    title: str
    lines: list[str] = field(default_factory=list)


class Report:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(self, level: str, title: str, lines: list[str]) -> None:
        self.findings.append(Finding(level, title, [str(line) for line in lines if str(line).strip()]))

    def worst(self) -> str:
        levels = {f.level for f in self.findings}
        return "error" if "error" in levels else "warning" if "warning" in levels else "notice"

    def render(self, secrets: list[str] | None = None) -> list[str]:
        """Annotations, at most MAX_PER_LEVEL per level (extra ones are merged into the last)."""
        out: list[str] = []
        for level in ("error", "warning", "notice"):
            group = [f for f in self.findings if f.level == level]
            if len(group) > MAX_PER_LEVEL:
                rest = group[MAX_PER_LEVEL - 1:]
                merged = Finding(level, "more results", [f"[{f.title}] " + " | ".join(f.lines)[:300] for f in rest])
                group = group[: MAX_PER_LEVEL - 1] + [merged]
            for finding in group:
                body = redact("\n".join(finding.lines), secrets or [])
                out.append(annotation(level, f"selftest: {finding.title}", body, limit=MAX_CHARS))
        return out


# --- helpers ----------------------------------------------------------------------------------


def _get(http: HttpClient, url: str, **kwargs: Any) -> tuple[HttpResponse | None, str]:
    """GET that never raises: (response, "") or (None, short error with a body snippet)."""
    try:
        return http.get(url, **kwargs), ""
    except HttpError as exc:
        snippet = one_line(getattr(exc, "snippet", "") or "")[:160]
        return None, f"{exc}" + (f" | body starts: {snippet}" if snippet else "")
    except Exception as exc:  # noqa: BLE001 - the self-test reports, it does not crash
        return None, f"{type(exc).__name__}"


def _headers_of_interest(response: HttpResponse) -> str:
    wanted = ("content-type", "x-ratelimit-limit", "x-ratelimit-remaining", "ratelimit-remaining", "retry-after", "cf-cache-status")
    pairs = [f"{k.lower()}={one_line(str(v))[:60]}" for k, v in response.headers.items() if k.lower() in wanted]
    return ", ".join(pairs) or "-"


def _keys(value: Any, limit: int = 70) -> str:
    if isinstance(value, dict):
        keys = sorted(str(k) for k in value.keys())
        return ", ".join(keys[:limit]) + (f" ... (+{len(keys) - limit})" if len(keys) > limit else "")
    return f"<{type(value).__name__}>"


def sample_of(job: Job, now: datetime) -> str:
    """One normalised job, shortened: enough to judge the parser, not a copy of the post."""
    age = f"{int((now - job.posted_at).total_seconds() // 60)} min" if job.posted_at else "unknown"
    data = {
        "source": job.source, "id": job.source_id, "title": truncate(one_line(job.title), 60),
        "description_chars": len(job.description), "url": job.url[:120],
        "budget": [job.budget_min, job.budget_max, job.currency], "type": job.job_type,
        "skills": job.skills[:5], "bids": job.bids, "age": age, "language": job.language,
        "usd_rate": job.usd_rate, "flags": job.flags,
    }
    return json.dumps(data, ensure_ascii=False)


def _ages(jobs: list[Job], now: datetime) -> str:
    minutes = sorted(int((now - j.posted_at).total_seconds() // 60) for j in jobs if j.posted_at)
    if not minutes:
        return "no dates parsed"
    return f"newest {minutes[0]} min, oldest {minutes[-1]} min, with date {len(minutes)}/{len(jobs)}"


def _parse_all(items: list[Any], parse: Any) -> tuple[list[Job], int, str]:
    """Parse every item; return jobs, the number of skipped ones and the first failure."""
    jobs: list[Job] = []
    skipped = 0
    first_error = ""
    for item in items:
        try:
            job = parse(item)
        except Exception as exc:  # noqa: BLE001
            skipped += 1
            if not first_error:
                first_error = f"{type(exc).__name__}: {one_line(str(exc))[:120]}"
            continue
        if job is None:
            skipped += 1
        else:
            jobs.append(job)
    return jobs, skipped, first_error


# --- probes -----------------------------------------------------------------------------------


def probe_freelancer(http: HttpClient, config: Config, now: datetime, report: Report) -> list[Job]:
    cfg = dict(config.sources.get("freelancer") or {})
    base_url = str(cfg.get("base_url") or "https://www.freelancer.com").rstrip("/")
    url = base_url + fl.API_PATH
    source = fl.FreelancerSource("freelancer", cfg, http, Secrets(), {}, "ru")
    title = "freelancer.com API (no token)"

    response, error = _get(http, url, params=source._params(None))
    mode = "full params"
    lines = [f"GET {host_of(url)}{fl.API_PATH}"]
    if response is None and " 400" in error:
        lines.append(f"full params rejected: {error}")
        response, error = _get(http, url, params=source._params(None, minimal=True))
        mode = "minimal params"
    if response is None:
        report.add("error", title, lines + [f"FAILED ({mode}): {error}",
                                             "The bot would mark this source as down. If the status is 401/403 the API now needs a token."])
        return []
    lines.append(f"HTTP {response.status} ({mode}), {len(response.content)} bytes, headers: {_headers_of_interest(response)}")
    try:
        payload = response.json()
        projects = fl.extract_projects(payload)
    except (HttpError, SourceError) as exc:
        report.add("error", title, lines + [f"FORMAT PROBLEM: {exc}", f"body starts: {one_line(response.text)[:200]}"])
        return []
    result = payload.get("result") if isinstance(payload, dict) else {}
    lines.append(f"top keys: {_keys(payload)} | result keys: {_keys(result)}")
    lines.append(f"projects: {len(projects)}; first project keys: {', '.join(first_item_keys(projects)) or '-'}")

    dicts = [p for p in projects if isinstance(p, dict)]

    def share(test: Any) -> str:
        return f"{sum(1 for p in dicts if test(p))}/{len(dicts)}"

    lines.append(
        "field presence: "
        f"seo_url {share(lambda p: p.get('seo_url'))}, "
        f"time_submitted {share(lambda p: isinstance(p.get('time_submitted'), (int, float)))}, "
        f"budget.minimum {share(lambda p: isinstance(p.get('budget'), dict) and p['budget'].get('minimum') is not None)}, "
        f"currency.code {share(lambda p: isinstance(p.get('currency'), dict) and p['currency'].get('code'))}, "
        f"currency.exchange_rate {share(lambda p: isinstance(p.get('currency'), dict) and p['currency'].get('exchange_rate'))}, "
        f"bid_stats.bid_count {share(lambda p: isinstance(p.get('bid_stats'), dict) and p['bid_stats'].get('bid_count') is not None)}, "
        f"jobs[] {share(lambda p: p.get('jobs'))}, "
        f"description>120 chars {share(lambda p: len(str(p.get('description') or '')) > 120)}, "
        f"upgrades {share(lambda p: isinstance(p.get('upgrades'), dict))}"
    )
    counters = {
        name: dict(Counter(str(p.get(name)) for p in dicts).most_common(4))
        for name in ("type", "status", "frontend_project_status", "language")
    }
    lines.append(f"values: {json.dumps(counters, ensure_ascii=False)}")

    jobs, skipped, first_error = _parse_all(projects, lambda item: fl.parse_project(item, base_url))
    lines.append(f"parsed: {len(jobs)} jobs, skipped {skipped}" + (f", first failure: {first_error}" if first_error else ""))
    stamps = [p.get("time_submitted") for p in dicts if isinstance(p.get("time_submitted"), (int, float))]
    order = "newest first" if stamps == sorted(stamps, reverse=True) else "NOT sorted by time_submitted"
    lines.append(f"ages: {_ages(jobs, now)}; order: {order}")
    if jobs:
        lines.append(f"sample: {sample_of(jobs[0], now)}")
    level = "notice" if jobs else "warning"
    report.add(level, title, lines)

    # second request: does the keyword search work, and does a job link open?
    extra = []
    queries = [str(q) for q in cfg.get("queries") or [] if str(q).strip()]
    if queries:
        http.pause(1.0)
        response2, error2 = _get(http, url, params=source._params(queries[0]))
        if response2 is None:
            extra.append(f"query '{queries[0]}': FAILED {error2}")
        else:
            try:
                found = fl.extract_projects(response2.json())
                found_jobs, found_skipped, _ = _parse_all(found, lambda item: fl.parse_project(item, base_url))
                overlap = len({j.source_id for j in found_jobs} & {j.source_id for j in jobs})
                extra.append(f"query '{queries[0]}': HTTP {response2.status}, {len(found)} projects, parsed {len(found_jobs)}, "
                             f"skipped {found_skipped}, {_ages(found_jobs, now)}, same as the no-query list: {overlap}")
                if found_jobs:
                    extra.append(f"query sample: {sample_of(found_jobs[0], now)}")
                jobs = jobs + [j for j in found_jobs if j.source_id not in {x.source_id for x in jobs}]
            except (HttpError, SourceError) as exc:
                extra.append(f"query '{queries[0]}': FORMAT PROBLEM {exc}")
    if jobs:
        http.pause(1.0)
        page, page_error = _get(http, jobs[0].url, accept="text/html,*/*;q=0.5")
        extra.append(f"job link check: {'HTTP ' + str(page.status) + ', ' + str(len(page.content)) + ' bytes' if page else 'FAILED ' + page_error}"
                     f" for {jobs[0].url[:110]}")
    if extra:
        bad = any("FAILED" in line or "PROBLEM" in line for line in extra)
        report.add("warning" if bad else "notice", "freelancer.com search and links", extra)
    return jobs


def probe_freelancehunt(http: HttpClient, config: Config, now: datetime, report: Report) -> list[Job]:
    cfg = dict(config.sources.get("freelancehunt") or {})
    base_url = str(cfg.get("base_url") or "https://api.freelancehunt.com/v2").rstrip("/")
    url = f"{base_url}/projects"
    token = os.environ.get(ENV_FH_TOKEN, "").strip()
    title = "freelancehunt API"
    if not token:
        # Without a token the API should refuse: this still proves the address and error shape.
        try:
            response = http.get(url, ok_statuses=(200, 401, 403))
        except HttpError as exc:
            report.add("warning", title, [f"GET {host_of(url)}/v2/projects without a token: {exc}",
                                           "Expected HTTP 401 with a JSON error. The source is optional (needs the owner's token)."])
            return []
        try:
            payload = response.json()
        except HttpError:
            payload = None
        lines = [
            f"GET {host_of(url)}/v2/projects without a token: HTTP {response.status}, headers: {_headers_of_interest(response)}",
            f"top keys: {_keys(payload)}",
        ]
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            lines.append(f"error object keys: {_keys(payload['error'])}; title: {one_line(str(payload['error'].get('title')))[:80]}")
        if response.status == 200 and isinstance(payload, dict) and isinstance(payload.get("data"), list):
            lines.append(f"UNEXPECTED: the list is public, {len(payload['data'])} items; first item keys: {', '.join(first_item_keys(payload['data']))}")
        lines.append("As expected the full check needs FREELANCEHUNT_TOKEN, which this self-test does not have.")
        report.add("notice", title, lines)
        return []

    response, error = _get(http, url, headers={"Authorization": f"Bearer {token}", "Accept-Language": "uk"})
    if response is None:
        report.add("error", title, [f"with token: FAILED {error}"])
        return []
    try:
        payload = response.json()
        items = fh.extract_projects(payload)
    except (HttpError, SourceError) as exc:
        report.add("error", title, [f"HTTP {response.status}; FORMAT PROBLEM: {exc}"])
        return []
    jobs, skipped, first_error = _parse_all(items, lambda item: fh.parse_project(item, now))
    first_attrs = items[0].get("attributes") if items and isinstance(items[0], dict) else None
    lines = [
        f"with token: HTTP {response.status}, headers: {_headers_of_interest(response)}",
        f"top keys: {_keys(payload)}; items: {len(items)}; first item keys: {', '.join(first_item_keys(items))}",
        f"attributes keys: {_keys(first_attrs)}",
        f"parsed: {len(jobs)}, skipped {skipped}" + (f", first failure: {first_error}" if first_error else ""),
        f"ages: {_ages(jobs, now)}; languages: {dict(Counter(j.language for j in jobs))}",
    ]
    if jobs:
        lines.append(f"sample: {sample_of(jobs[0], now)}")
    report.add("notice" if jobs else "warning", title, lines)
    return jobs


def probe_nbu(http: HttpClient, config: Config, report: Report) -> Rates:
    lines = []
    best: Rates | None = None
    for url in config.currency.get("nbu_urls") or []:
        response, error = _get(http, str(url))
        if response is None:
            lines.append(f"{str(url)[:90]}: FAILED {error}")
            continue
        try:
            payload = response.json()
            rates = parse_nbu(payload)
        except Exception as exc:  # noqa: BLE001
            lines.append(f"{str(url)[:90]}: HTTP {response.status}, FORMAT PROBLEM {type(exc).__name__}: {one_line(str(exc))[:100]}; "
                         f"body starts: {one_line(response.text)[:120]}")
            continue
        date = payload[0].get("exchangedate") if payload and isinstance(payload[0], dict) else "?"
        lines.append(
            f"{str(url)[:90]}: HTTP {response.status}, {len(payload)} rows, first row keys: {', '.join(first_item_keys(payload))}; "
            f"USD={rates.get('USD')}, EUR={rates.get('EUR')}, PLN={rates.get('PLN')}, date {date}"
        )
        if best is None:
            best = Rates(uah_per=rates, origin="nbu", fetched_at=datetime.now(timezone.utc))
    if best is None:
        fallback = fallback_rates(config.currency)
        lines.append(f"No address worked: the bot would use the fallback table from settings.toml (USD={fallback.usd}) and say so in /status.")
        report.add("error", "NBU exchange rates", lines)
        return fallback
    level = "warning" if any("FAILED" in line or "PROBLEM" in line for line in lines) else "notice"
    report.add(level, "NBU exchange rates", lines)
    return best


def probe_rss_source(http: HttpClient, name: str, cfg: Mapping[str, Any], now: datetime, report: Report) -> list[Job]:
    url = str(cfg.get("url") or "")
    title = f"{name} feed"
    response, error = _get(http, url, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5")
    if response is None:
        report.add("warning", title, [f"GET {url[:110]}: FAILED {error}",
                                       "This source is enabled in settings.toml but its format was never confirmed: consider turning it off."])
        return []
    lines = [f"GET {url[:110]}: HTTP {response.status}, {len(response.content)} bytes, headers: {_headers_of_interest(response)}"]
    try:
        items, kind = rss.parse_feed(response.content)
    except SourceError as exc:
        report.add("warning", title, lines + [f"FORMAT PROBLEM: {exc}", f"body starts: {one_line(response.text)[:200]}"])
        return []
    tags = sorted({rss._local(child.tag) for child in items[0]}) if items else []
    default_language = str(cfg.get("default_language") or "uk")
    jobs, skipped, first_error = _parse_all(
        items, lambda item: rss.parse_item(item, kind, name, str(cfg.get("label") or name), default_language, str(cfg.get("site_url") or ""))
    )
    lines += [
        f"kind: {kind}; items: {len(items)}; first item tags: {', '.join(tags) or '-'}",
        f"parsed: {len(jobs)}, skipped {skipped}" + (f", first failure: {first_error}" if first_error else ""),
        f"ages: {_ages(jobs, now)}; with budget: {sum(1 for j in jobs if j.has_budget)}/{len(jobs)}; "
        f"with categories: {sum(1 for j in jobs if j.skills)}/{len(jobs)}; languages: {dict(Counter(j.language for j in jobs))}",
    ]
    if jobs:
        lines.append(f"sample: {sample_of(jobs[0], now)}")
    report.add("notice" if jobs else "warning", title, lines)
    return jobs


def probe_candidates(http: HttpClient, report: Report) -> None:
    lines = ["Not used by the bot yet; checked only to see what could be added later."]
    for label, url in CANDIDATE_FEEDS:
        http.pause(0.5)
        response, error = _get(http, url, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5")
        if response is None:
            lines.append(f"{label}: {error[:150]}")
            continue
        try:
            items, kind = rss.parse_feed(response.content)
        except SourceError as exc:
            lines.append(f"{label}: HTTP {response.status}, not a feed ({str(exc)[:90]})")
            continue
        tags = sorted({rss._local(child.tag) for child in items[0]}) if items else []
        lines.append(f"{label}: HTTP {response.status}, {kind}, {len(items)} items, tags: {', '.join(tags)[:150]}")
    report.add("notice", "candidate feeds", lines)


def probe_pipeline(config: Config, jobs: list[Job], rates: Rates, now: datetime, report: Report) -> None:
    """Run the real filters over what the sites returned: counts, plus a few short titles."""
    if not jobs:
        report.add("warning", "filters on live data", ["No jobs were fetched, so the filters could not be tried on live data."])
        return
    settings = config.settings({})
    scorer = Scorer(config, settings, rates, {})
    unique: dict[str, Job] = {}
    fingerprints: set[str] = set()
    duplicates = 0
    for job in jobs:
        fingerprint = job.fingerprint()
        if job.uid in unique or (fingerprint and fingerprint in fingerprints):
            duplicates += 1
            continue
        unique[job.uid] = job
        if fingerprint:
            fingerprints.add(fingerprint)
    scored = [(job, scorer.score(job, now)) for job in unique.values()]
    accepted = sorted((item for item in scored if item[1].accepted), key=lambda item: -item[1].score)
    rejected = Counter(result.rejected for _, result in scored if not result.accepted)
    with_category = [result for _, result in scored if result.category]
    buckets = Counter(min(90, (result.score // 10) * 10) for result in with_category if result.rejected in (None, "low_score"))
    lines = [
        f"jobs {len(jobs)}, unique {len(unique)}, duplicates {duplicates}; accepted {len(accepted)} "
        f"(threshold {settings.score_threshold}, min budget {settings.min_budget_uah:.0f} UAH / ${settings.min_budget_usd:.0f})",
        f"filtered out: {dict(rejected)}",
        f"categories (accepted): {dict(Counter(r.category for _, r in accepted))}; difficulty: {dict(Counter(r.difficulty for _, r in accepted))}",
        f"score histogram (on-topic jobs): {dict(sorted(buckets.items()))}",
    ]
    for job, result in accepted[:4]:
        lines.append(f"accepted {result.score} {result.category}/{result.difficulty}: {truncate(one_line(job.title), 48)} [{', '.join(result.matched[:3])}]")
    for job, result in [item for item in scored if item[1].rejected == "no_category"][:4]:
        lines.append(f"no category: {truncate(one_line(job.title), 48)}")

    problems: list[str] = []
    longest = 0
    tr = Translator(settings.language)
    for job, result in accepted[:25]:
        try:
            text = render_job(job, result, build_draft(job, result.category, config), tr, rates, now)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"render crashed: {type(exc).__name__}")
            continue
        longest = max(longest, visible_length(text))
        problems += telegram_html_problems(text)[:1]
    lines.append(f"messages rendered: {min(25, len(accepted))}, longest {longest} of 4096 chars, markup problems: {len(problems)}"
                 + (f" ({problems[0]})" if problems else ""))
    report.add("warning" if problems or longest > 4096 else "notice", "filters on live data", lines)


# --- entry point ------------------------------------------------------------------------------


def run_selftest(strict: bool = False, http: HttpClient | None = None, stream: Any = None) -> int:
    stream = stream or sys.stdout
    report = Report()
    try:
        config = load_config()
    except ConfigError as exc:
        print(annotation("error", "selftest: configuration", str(exc)), file=stream)
        return 1
    http = http or HttpClient.from_config(config.http, retries=1)
    now = datetime.now(timezone.utc)
    jobs: list[Job] = []

    steps = [
        ("freelancer", lambda: jobs.extend(probe_freelancer(http, config, now, report))),
        ("freelancehunt", lambda: jobs.extend(probe_freelancehunt(http, config, now, report))),
    ]
    for name, cfg in config.sources.items():
        if str(cfg.get("type") or name) == "rss":
            steps.append((name, lambda name=name, cfg=cfg: jobs.extend(probe_rss_source(http, name, cfg, now, report))))
    rates_box: list[Rates] = []
    steps.append(("nbu", lambda: rates_box.append(probe_nbu(http, config, report))))
    steps.append(("candidates", lambda: probe_candidates(http, report)))
    for name, step in steps:
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - one broken probe must not hide the others
            report.add("error", f"{name} probe crashed", [f"{type(exc).__name__}: {one_line(str(exc))[:200]}"])
    try:
        probe_pipeline(config, jobs, rates_box[0] if rates_box else fallback_rates(config.currency), now, report)
    except Exception as exc:  # noqa: BLE001
        report.add("error", "filters probe crashed", [f"{type(exc).__name__}: {one_line(str(exc))[:200]}"])

    secrets = [os.environ.get(ENV_FH_TOKEN, "")]
    for line in report.render(secrets):
        print(line, file=stream)
    print(f"selftest {__version__}: {len(report.findings)} results, worst level: {report.worst()}, "
          f"http requests: {http.requests_made}", file=stream)
    return 1 if strict and report.worst() == "error" else 0
