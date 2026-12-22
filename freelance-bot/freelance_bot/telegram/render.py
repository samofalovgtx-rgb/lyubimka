"""Turns a job into a Telegram message (HTML parse mode) and its buttons.

Titles and descriptions come from untrusted sites. They reach this module as plain text
(tags already stripped by the sources) and every piece is escaped right here, at the point
where it is placed into the HTML.
"""

from __future__ import annotations

import html
import re
from datetime import datetime
from typing import Any

from ..currency import Rates, money
from ..drafts import Draft
from ..i18n import Translator
from ..models import Job
from ..scoring import ScoreResult
from ..textutil import esc, fmt_amount, fmt_int, one_line, summarize, truncate, utf16_len

TELEGRAM_LIMIT = 4096
SAFE_LIMIT = 3900            # room for anything Telegram counts differently
TITLE_LIMIT = 180
SUMMARY_LIMIT = 230
DRAFT_LIMIT = 1400
CALLBACK_LIMIT = 64

CATEGORY_ICONS = {"sites": "🌐", "bots": "🤖", "data": "📊", "manual": "📝"}
_TAG_RE = re.compile(r"<[^>]+>")


def visible_length(markup: str) -> int:
    """Length the way Telegram counts it: after removing tags, in UTF-16 units."""
    return utf16_len(html.unescape(_TAG_RE.sub("", markup)))


def time_ago(posted_at: datetime | None, now: datetime, tr: Translator) -> str:
    if posted_at is None:
        return ""
    minutes = max(0, int((now - posted_at).total_seconds() // 60))
    if minutes < 2:
        return tr.t("ago_now")
    if minutes < 60:
        return tr.t("ago_min", n=minutes)
    hours = minutes // 60
    if hours < 24:
        return tr.t("ago_hours", n=hours)
    return tr.t("ago_days", n=hours // 24)


def budget_line(job: Job, rates: Rates, tr: Translator) -> str:
    """Budget in the original currency plus approximate UAH and USD. Plain text."""
    if not job.has_budget:
        return tr.t("budget_none")
    original = money(job.budget_min, job.budget_max, job.currency)
    per_hour = f" {tr.t('per_hour')}" if job.job_type == "hourly" else ""
    parts = [original + per_hour]
    code = (job.currency or "").upper()
    values = [v for v in (job.budget_min, job.budget_max) if v]
    low, high = min(values), max(values)

    def converted(target: str) -> str:
        convert = rates.to_uah if target == "UAH" else rates.to_usd
        a, b = convert(low, code, job.usd_rate), convert(high, code, job.usd_rate)
        if a is None or b is None:
            return ""
        if target == "UAH":
            a, b = _round_uah(a), _round_uah(b)
            number = fmt_int(a) if a == b else f"{fmt_int(a)}–{fmt_int(b)}"
            return f"≈ {number} {tr.t('uah')}{per_hour}"
        number = fmt_amount(round(a)) if round(a) == round(b) else f"{fmt_amount(round(a))}–{fmt_amount(round(b))}"
        return f"≈ ${number}{per_hour}"

    extra = [converted(t) for t in ("UAH", "USD") if t != code]
    extra = [e for e in extra if e]
    if not extra and code not in ("UAH", "USD"):
        parts.append(tr.t("rate_unknown"))
    parts.extend(extra)
    return " · ".join(parts)


def _round_uah(value: float) -> float:
    """Converted hryvnia amounts are approximate: round them so they do not look exact."""
    if value >= 10000:
        return round(value / 100.0) * 100
    if value >= 1000:
        return round(value / 50.0) * 50
    return round(value / 10.0) * 10


def _reason_text(reason: Any, tr: Translator) -> str:
    params = {k: esc(v) for k, v in (reason.params or {}).items()}
    if reason.key == "reason_few_bids":
        number = int(reason.params.get("n") or 0)
        params["bids"] = esc(tr.count("bids_forms", number))
    return tr.t(reason.key, **params)


def render_job(
    job: Job,
    score: ScoreResult,
    draft: Draft | None,
    tr: Translator,
    rates: Rates,
    now: datetime,
    *,
    limit: int = SAFE_LIMIT,
) -> str:
    """The full job card. Guaranteed to stay under Telegram's 4096-character limit."""
    title_limit, summary_limit, draft_limit = TITLE_LIMIT, SUMMARY_LIMIT, DRAFT_LIMIT
    text = ""
    for _ in range(8):
        text = _compose(job, score, draft, tr, rates, now, title_limit, summary_limit, draft_limit)
        if visible_length(text) <= limit and len(text) <= limit * 3:
            return text
        # too long: shrink the least important parts first
        if draft_limit > 300:
            draft_limit = max(300, draft_limit // 2)
        elif summary_limit > 120:
            summary_limit = 120
        elif title_limit > 80:
            title_limit = 80
        else:
            draft_limit = 0
            summary_limit = 0
    return text


def _compose(job, score, draft, tr, rates, now, title_limit, summary_limit, draft_limit) -> str:
    icon = CATEGORY_ICONS.get(score.category or "", "📌")
    category = tr.t(f"cat_{score.category}") if score.category else tr.t("cat_unknown")
    source = one_line(job.source_label or job.source)[:40]
    lines = [
        f"{icon} <b>{esc(category)}</b> · {esc(source)}",
        f"<b>{esc(truncate(one_line(job.title), title_limit))}</b>",
        "",
        f"💰 {esc(budget_line(job, rates, tr))}",
    ]
    facts = []
    if job.bids is not None:
        facts.append(f"👥 {esc(tr.count('bids_forms', job.bids))}")
    ago = time_ago(job.posted_at, now, tr)
    if ago:
        facts.append(f"🕒 {esc(ago)}")
    if facts:
        lines.append(" · ".join(facts))
    skills = [one_line(s)[:30] for s in job.skills[:5] if one_line(s)]
    if skills:
        lines.append(f"🧩 {esc(', '.join(skills))}")

    summary = summarize(job.description, summary_limit) if summary_limit else ""
    if summary:
        lines += ["", esc(summary)]

    good = [r for r in score.reasons if not r.key.startswith("reason_warn")]
    warn = [r for r in score.reasons if r.key.startswith("reason_warn")]
    if good:
        lines += ["", f"<b>{esc(tr.t('why_fits'))}</b>"]
        lines += [f"• {_reason_text(r, tr)}" for r in good[:4]]
    if warn:
        lines += [f"⚠️ {_reason_text(r, tr)}" for r in warn[:2]]

    difficulty = tr.t(f"difficulty_{score.difficulty}")
    lines += ["", f"🎯 {esc(tr.t('difficulty_line', difficulty=difficulty, score=score.score))}"]

    if draft is not None and draft.text and draft_limit:
        body = truncate(draft.text, draft_limit)
        header = tr.t("draft_header_ai" if draft.by_ai else "draft_header", lang=draft.lang.upper())
        lines += ["", f"<blockquote expandable><b>{esc(header)}</b>\n{esc(body)}</blockquote>"]
    return "\n".join(lines)


def render_job_plain(job: Job, score: ScoreResult, tr: Translator, rates: Rates, now: datetime) -> str:
    """A fallback without any markup, used if Telegram rejects the HTML version."""
    lines = [
        truncate(one_line(job.title), TITLE_LIMIT),
        budget_line(job, rates, tr),
        tr.t("difficulty_line", difficulty=tr.t(f"difficulty_{score.difficulty}"), score=score.score),
        summarize(job.description, SUMMARY_LIMIT),
        job.url,
    ]
    return truncate("\n\n".join(line for line in lines if line), SAFE_LIMIT)


def render_draft_message(title: str, draft_text: str, tr: Translator) -> str:
    """The draft as a separate message; <pre> lets the owner copy it with one tap."""
    head = tr.t("draft_separate_header", title=esc(truncate(one_line(title), 100)))
    body = truncate(draft_text, 3300)
    return f"{head}\n<pre>{esc(body)}</pre>"


# --- buttons ----------------------------------------------------------------------------------


def _callback(action: str, sid: str) -> str:
    data = f"j:{action}:{sid}"
    return data[:CALLBACK_LIMIT]


def _valid_url(url: str) -> bool:
    return bool(re.fullmatch(r"https?://[^\s<>\"]{4,2000}", url or ""))


def job_keyboard(sid: str, url: str, status: str, tr: Translator, has_draft: bool = True) -> dict[str, Any]:
    """Buttons under a job card for the given status: new | applied | saved | dismissed.

    At most two buttons in a row: three long captions do not fit on a phone screen.
    """
    rows: list[list[dict[str, str]]] = []
    if _valid_url(url):
        rows.append([{"text": tr.t("btn_open"), "url": url}])
    draft_button = {"text": tr.t("btn_draft"), "callback_data": _callback("dr", sid)}
    if status == "applied":
        rows.append([{"text": tr.t("btn_applied_done"), "callback_data": _callback("un", sid)}])
    elif status == "saved":
        rows.append([
            {"text": tr.t("btn_saved_done"), "callback_data": _callback("un", sid)},
            {"text": tr.t("btn_applied"), "callback_data": _callback("ap", sid)},
        ])
    elif status == "dismissed":
        rows.append([{"text": tr.t("btn_dismissed_done"), "callback_data": _callback("un", sid)}])
        return {"inline_keyboard": rows}
    else:
        rows.append([
            {"text": tr.t("btn_applied"), "callback_data": _callback("ap", sid)},
            {"text": tr.t("btn_save"), "callback_data": _callback("sv", sid)},
        ])
        last = [{"text": tr.t("btn_dismiss"), "callback_data": _callback("no", sid)}]
        if has_draft:
            last.append(draft_button)
        rows.append(last)
        return {"inline_keyboard": rows}
    if has_draft:
        rows.append([draft_button])
    return {"inline_keyboard": rows}


def progress_bar(share: float, width: int = 12) -> str:
    share = max(0.0, min(1.0, share))
    filled = int(round(share * width))
    if share > 0 and filled == 0:
        filled = 1
    return "▰" * filled + "▱" * (width - filled)
