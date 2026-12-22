"""Scan one URL end to end and turn the result into plain data."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Sequence

from . import __version__
from .checks import FAIL, INFO, PASS, WARN, Check, grade, mask_cookie, run_checks, score
from .fetch import USER_AGENT, FetchResult, fetch
from .i18n import T
from .snippets import build


@dataclass
class UrlReport:
    url: str
    result: FetchResult
    checks: list[Check] = field(default_factory=list)
    score: int = 0
    grade: str = "F"
    nginx: str = ""
    apache: str = ""

    @property
    def ok(self) -> bool:
        return not self.result.error

    def counts(self) -> dict[str, int]:
        out = {PASS: 0, WARN: 0, FAIL: 0, INFO: 0}
        for c in self.checks:
            out[c.status] += 1
        return out


def scan_url(url: str, timeout: float = 10.0, verify: bool | str = True, lang: str = "uk", session=None,
             user_agent: str = USER_AGENT) -> UrlReport:
    result = fetch(url, timeout=timeout, verify=verify, session=session, user_agent=user_agent)
    rep = UrlReport(url=url, result=result)
    if result.error:
        return rep
    rep.checks = run_checks(result)
    rep.score = score([c for c in rep.checks if c.max_points])
    rep.grade = grade(rep.score)
    rep.nginx, rep.apache = build(rep.checks, result.final_url or url, lang)
    return rep


def to_json(reports: Sequence[UrlReport], t: T, now: datetime, demo: bool = False) -> str:
    data = {
        "tool": f"hdrscan {__version__}",
        "generated": now.isoformat(timespec="seconds"),
        "demo": demo,
        "results": [],
    }
    for r in reports:
        data["results"].append({
            "url": r.url,
            "final_url": r.result.final_url,
            "status": r.result.status,
            "error": t.note(r.result.error_note) if r.result.error_note else None,
            "error_kind": r.result.error_note[0].removeprefix("err_") if r.result.error_note else None,
            "redirects": [{"url": h.url, "status": h.status, "location": h.location} for h in r.result.chain],
            "score": r.score if r.ok else None,
            "grade": r.grade if r.ok else None,
            "checks": [{"id": c.id, "name": t(f"c_{c.id}"), "status": c.status, "points": c.points,
                        "max_points": c.max_points, "value": c.value, "notes": t.notes(c)} for c in r.checks],
            "headers": [[k, mask_cookie(v) if k.lower() == "set-cookie" else v] for k, v in r.result.raw_headers],
            "fix": {"nginx": r.nginx, "apache": r.apache},
        })
    return json.dumps(data, ensure_ascii=False, indent=2)
