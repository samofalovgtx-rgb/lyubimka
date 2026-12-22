"""Draft replies built from templates (``config/drafts.toml``).

The draft is written in the language of the job, mentions the closest demo from the
portfolio, proposes concrete steps, asks one clarifying question and gives a realistic
timeline. Nothing here invents experience, clients or numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .models import Job
from .textutil import compile_keyword, normalize_for_match, truncate

DRAFT_LANGS = ("en", "ru", "uk")


@dataclass
class Demo:
    id: str
    title: str
    url: str


@dataclass
class Draft:
    text: str
    lang: str
    subtype: str = "default"
    demo: Demo | None = None
    by_ai: bool = False


def draft_language(job: Job) -> str:
    return job.language if job.language in DRAFT_LANGS else "en"


def _count_hits(keywords: Any, text: str, title: str) -> float:
    hits = 0.0
    for keyword in keywords or []:
        pattern = compile_keyword(str(keyword))
        if pattern is None:
            continue
        if pattern.search(title):
            hits += 2.0
        elif pattern.search(text):
            hits += 1.0
    return hits


def pick_demo(job: Job, category: str | None, portfolio: Mapping[str, Any], lang: str) -> Demo | None:
    """The portfolio demo closest to the job: most keyword hits, then the category default."""
    demos = [d for d in portfolio.get("demos") or [] if isinstance(d, dict) and d.get("id")]
    if not demos:
        return None
    title = normalize_for_match(job.title)
    text = normalize_for_match(f"{job.title}\n{' , '.join(job.skills)}\n{job.description}")
    best, best_hits = None, 0.0
    for demo in demos:
        in_category = category in (demo.get("categories") or [])
        hits = _count_hits(demo.get("keywords"), text, title)
        if hits and in_category:
            hits += 1.5        # prefer a demo of the same kind of work
        if hits > best_hits:
            best, best_hits = demo, hits
    if best is None:
        best = next((d for d in demos if category in (d.get("categories") or [])), None)
    if best is None:
        return None
    base_url = str(portfolio.get("base_url") or "").strip().rstrip("/")
    path = str(best.get("path") or "").strip().strip("/")
    url = f"{base_url}/{path}" if base_url and path else base_url
    title_text = str(best.get(f"title_{lang}") or best.get("title_en") or best["id"])
    return Demo(id=str(best["id"]), title=title_text, url=url)


def detect_subtype(job: Job, category: str | None, drafts_cfg: Mapping[str, Any]) -> str:
    table = (drafts_cfg.get("subtypes") or {}).get(category or "") or {}
    title = normalize_for_match(job.title)
    text = normalize_for_match(f"{job.title}\n{' , '.join(job.skills)}\n{job.description}")
    best, best_hits = "default", 0.0
    for name, keywords in table.items():
        hits = _count_hits(keywords, text, title)
        if hits > best_hits:
            best, best_hits = str(name), hits
    return best


class _Keep(dict):
    def __missing__(self, key: str) -> str:
        return ""


def _fmt(template: Any, **params: Any) -> str:
    try:
        return str(template or "").format_map(_Keep(params)).strip()
    except (ValueError, IndexError):
        return str(template or "").strip()


def build_draft(job: Job, category: str | None, config: Any) -> Draft:
    """Assemble a template draft for a job. Always returns something usable."""
    lang = draft_language(job)
    drafts_cfg = config.drafts or {}
    table = drafts_cfg.get(lang) or drafts_cfg.get("en") or {}
    subtype = detect_subtype(job, category, drafts_cfg)
    by_category = table.get(category or "") or {}
    block = by_category.get(subtype) or by_category.get("default") or {}
    demo = pick_demo(job, category, config.portfolio or {}, lang)

    title = truncate(job.title, 70)
    # Greeting and the first sentence share a paragraph: Telegram shows only the first lines of
    # a collapsed quote, and they should already say something.
    opening = " ".join(p for p in (_fmt(table.get("greeting")), _fmt(table.get("intro"), title=title)) if p)
    parts: list[str] = [opening]

    steps = [str(s).strip() for s in block.get("steps") or [] if str(s).strip()][:3]
    if steps:
        lines = [_fmt(table.get("steps_header"))] + [f"{i}. {step}" for i, step in enumerate(steps, 1)]
        parts.append("\n".join(line for line in lines if line))

    if demo is not None:
        demo_lines = [_fmt(table.get("demo"), demo_title=demo.title, demo_url=demo.url)]
        if demo.url:
            demo_lines.append(_fmt(table.get("demo_link"), demo_url=demo.url, demo_title=demo.title))
        parts.append("\n".join(line for line in demo_lines if line))

    question = str(block.get("question") or "").strip()
    if question:
        parts.append(_fmt(table.get("question"), question=question))

    tail = []
    timeline = str(block.get("timeline") or "").strip()
    if timeline:
        tail.append(_fmt(table.get("timeline"), timeline=timeline))
    tail.append(_fmt(table.get("honest")))
    parts.append(" ".join(t for t in tail if t))

    closing = _fmt(table.get("closing"))
    signature = str((config.portfolio or {}).get("signature") or "").strip()
    if closing and signature:
        closing = f"{closing},\n{signature}"
    parts.append(closing)

    text = "\n\n".join(part for part in parts if part)
    return Draft(text=text, lang=lang, subtype=subtype, demo=demo)
