"""Generic RSS 2.0 / Atom source for sites that publish a public feed of projects.

Used for Freelance.ua (``https://freelance.ua/orders/rss``); any other feed can be added in
``settings.toml`` as a new ``[sources.<name>]`` section with ``type = "rss"``.

Feeds are untrusted input: documents with a DTD or entity declarations are refused (they are
not needed in a feed and are the usual vehicle for "XML bomb" attacks), and the HTTP client
caps the size of the answer.
"""

from __future__ import annotations

import email.utils
import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any

from ..net import HttpError
from ..models import Job, ensure_utc, to_float
from ..textutil import detect_language, one_line, strip_tags
from .base import FetchResult, Source, SourceError, SourceFormatError

_DOCTYPE_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_NS_RE = re.compile(r"^\{[^}]*\}")

_CURRENCY_WORDS = {
    "грн": "UAH", "грн.": "UAH", "гривен": "UAH", "гривень": "UAH", "uah": "UAH", "₴": "UAH",
    "$": "USD", "usd": "USD", "дол": "USD", "долл": "USD", "долларов": "USD", "доларів": "USD",
    "€": "EUR", "eur": "EUR", "евро": "EUR", "євро": "EUR",
    "zł": "PLN", "pln": "PLN",
}
_NUM = r"\d[\d\s\u00a0\u202f.,]*\d|\d"
_CUR = r"грн\.?|гривен\w*|гривень|uah|₴|\$|usd|долл?\w*|доларів|€|eur|евро|євро|zł|pln"
_BUDGET_RE = re.compile(
    rf"(?:бюджет|budget|цена|ціна|оплата|стоимость|вартість|price)\D{{0,25}}?"
    rf"(?:(?P<pre>{_CUR})\s*)?(?P<a>{_NUM})(?:\s*[-–—]\s*(?P<b>{_NUM}))?\s*(?P<post>{_CUR})?",
    re.IGNORECASE,
)


def _local(tag: Any) -> str:
    return _NS_RE.sub("", tag).lower() if isinstance(tag, str) else ""


def _child_text(element: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in element:
        if _local(child.tag) in wanted and (child.text or "").strip():
            return child.text.strip()
    return ""


def _number(raw: str) -> float | None:
    cleaned = re.sub(r"[\s\u00a0\u202f]", "", raw)
    # "1.500,50" / "1,500.50" / "1500,5" -> keep it simple: drop thousand separators
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", cleaned):
        cleaned = re.sub(r"[.,]", "", cleaned)
    else:
        cleaned = cleaned.replace(",", ".")
        if cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
    return to_float(cleaned)


def extract_budget(text: str) -> tuple[float | None, float | None, str | None]:
    """Find an explicitly stated budget such as "Бюджет: 1 500 грн" or "Budget: $50-100".

    Deliberately conservative: a number counts only after a budget word and next to a
    currency, so phone numbers and quantities are not mistaken for money.
    """
    match = _BUDGET_RE.search(text or "")
    if not match:
        return None, None, None
    cur_raw = (match.group("post") or match.group("pre") or "").lower().strip()
    currency = None
    for key, code in _CURRENCY_WORDS.items():
        if cur_raw == key or (len(key) > 2 and cur_raw.startswith(key)):
            currency = code
            break
    if currency is None:
        return None, None, None
    low = _number(match.group("a"))
    high = _number(match.group("b")) if match.group("b") else None
    if not low or low <= 0:
        return None, None, None
    if high is not None and high < low:
        low, high = high, low
    return low, high or low, currency


def _parse_date(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return ensure_utc(email.utils.parsedate_to_datetime(value))
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return ensure_utc(datetime.fromisoformat(value.strip().replace("Z", "+00:00")))
    except ValueError:
        return None


def parse_feed(content: bytes) -> tuple[list[ET.Element], str]:
    """Return feed entries and the feed kind (``rss`` or ``atom``)."""
    if not content or not content.strip():
        raise SourceFormatError("the feed is empty")
    if _DOCTYPE_RE.search(content[:20000]):
        raise SourceFormatError("the feed contains a DTD or entities and was refused")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        head = one_line(content[:60].decode("utf-8", errors="replace"))
        raise SourceFormatError(f"not valid XML ({exc.msg if hasattr(exc, 'msg') else 'parse error'}); starts with: {head!r}") from None
    root_name = _local(root.tag)
    if root_name in ("rss", "rdf"):
        items = [el for el in root.iter() if _local(el.tag) == "item"]
        return items, "rss"
    if root_name == "feed":
        items = [el for el in root if _local(el.tag) == "entry"]
        return items, "atom"
    raise SourceFormatError(f"unknown feed root <{root_name}>")


def parse_item(item: ET.Element, kind: str, source: str, label: str, default_language: str, site_url: str = "") -> Job:
    title = one_line(strip_tags(_child_text(item, "title")))
    if not title:
        raise ValueError("title is empty")

    link = ""
    if kind == "atom":
        for child in item:
            if _local(child.tag) == "link" and child.get("href"):
                if child.get("rel") in (None, "alternate"):
                    link = child.get("href", "").strip()
                    break
    link = link or _child_text(item, "link")
    guid = _child_text(item, "guid", "id")
    if not link and guid.startswith("http"):
        link = guid
    if link.startswith("/") and site_url:
        link = site_url.rstrip("/") + link
    if not link.startswith(("http://", "https://")):
        raise ValueError("link is missing")

    raw_description = (
        _child_text(item, "description", "summary") or _child_text(item, "encoded", "content")
    )
    description = strip_tags(raw_description)
    categories = []
    for child in item:
        if _local(child.tag) == "category":
            value = one_line(strip_tags(child.text or child.get("term") or ""))
            if value and value not in categories:
                categories.append(value)

    posted = _parse_date(_child_text(item, "pubdate", "published", "updated", "date"))
    budget_min, budget_max, currency = extract_budget(f"{title}\n{description}")
    identity = guid or link
    source_id = identity if len(identity) <= 48 and re.fullmatch(r"[\w.\-]+", identity) else hashlib.sha1(
        identity.encode("utf-8")
    ).hexdigest()[:16]

    return Job(
        source=source,
        source_id=source_id,
        title=title,
        description=description,
        url=link,
        budget_min=budget_min,
        budget_max=budget_max,
        currency=currency,
        job_type="fixed" if budget_min else "unknown",
        skills=categories[:8],
        bids=None,
        posted_at=posted,
        language=detect_language(f"{title}\n{description}", default=default_language),
        source_label=label,
    )


class RssSource(Source):
    type_name = "rss"

    def fetch(self, now: datetime) -> FetchResult:
        url = str(self.cfg.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise SourceError("the feed address is not set")
        result = FetchResult(requests=1)
        try:
            response = self.http.get(
                url, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
            )
        except HttpError as exc:
            raise SourceError(str(exc)) from None
        items, kind = parse_feed(response.content)
        default_language = str(self.cfg.get("default_language") or "uk")
        site_url = str(self.cfg.get("site_url") or "")
        seen: set[str] = set()
        for item in items:
            try:
                job = parse_item(item, kind, self.name, self.label, default_language, site_url)
            except (KeyError, TypeError, ValueError, AttributeError):
                result.skipped += 1
                continue
            if job.source_id not in seen:
                seen.add(job.source_id)
                result.jobs.append(job)
        return result
