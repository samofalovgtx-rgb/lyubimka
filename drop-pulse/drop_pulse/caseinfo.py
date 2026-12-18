"""Цены кейсов: из sites/<site>.yaml или с публичной страницы сайта (один запрос, кэш на диске).

В yaml:
  case_prices:
    url: https://site/              # страница со списком кейсов
    card: "<regex с группами title и body>"
    price: "<regex с группой price внутри body>"
    cache_hours: 12

В DOM-режиме цены берутся прямо со страницы сайта в окне браузера: наблюдатель находит
карточки кейсов (ссылка /case/<slug> с ценой) и присылает их, а они сохраняются в
data/<site>.cases.dom.json.
"""
from __future__ import annotations

import html
import json
import logging
import re
import time
from pathlib import Path

import httpx

from .parse import to_float
from .sources.base import USER_AGENT

log = logging.getLogger("drop_pulse.caseinfo")


def norm(name: str | None) -> str:
    """Ключ для сравнения названий кейсов: «Revolution Case» = «revolution-case» = «REVOLUTION CASE»."""
    return re.sub(r"[\W_]+", "", (name or "").lower())


def parse_case_prices(text: str, card_re: str, price_re: str) -> dict[str, float]:
    out: dict[str, float] = {}
    pr = re.compile(price_re, re.S)
    for m in re.finditer(card_re, text, re.S):
        title = html.unescape(m.group("title")).strip()
        body = m.groupdict().get("body") or m.group(0)
        prices = [to_float(x.group("price")) for x in pr.finditer(body)]
        prices = [p for p in prices if p]
        if title and prices:
            out[title] = prices[-1]  # последняя цена в карточке — текущая (первая бывает зачёркнутой старой)
    return out


def _cache_path(cfg: dict) -> Path:
    return Path("data") / f"{cfg['name']}.cases.json"


def _dom_path(cfg: dict) -> Path:
    return Path("data") / f"{cfg['name']}.cases.dom.json"


def save_dom_prices(cfg: dict, cards: list[dict]) -> dict[str, float]:
    """Карточки кейсов со страницы ({name, slug, alt, price}) → data/<site>.cases.dom.json (дополняет)."""
    got: dict[str, float] = {}
    for c in cards or []:
        price = to_float(c.get("price"))
        if not price:
            continue
        for key in (c.get("name"), c.get("alt"), c.get("slug")):
            if key:
                got[str(key).strip()] = price
    if not got:
        return {}
    path = _dom_path(cfg)
    old: dict[str, float] = {}
    if path.exists():
        try:
            old = json.loads(path.read_text(encoding="utf-8")).get("prices", {})
        except ValueError:
            old = {}
    old.update(got)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"fetched": time.time(), "prices": old}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return got


def case_prices(cfg: dict, refresh: bool = False, client: httpx.Client | None = None) -> dict[str, float]:
    prices: dict[str, float] = {}
    dom = _dom_path(cfg)
    if dom.exists():
        try:
            prices.update(json.loads(dom.read_text(encoding="utf-8")).get("prices", {}))
        except ValueError:
            pass
    cp = cfg.get("case_prices") or {}
    if cp.get("url"):
        path = _cache_path(cfg)
        cached = None
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                cached = None
        fresh = cached and time.time() - cached.get("fetched", 0) < float(cp.get("cache_hours", 12)) * 3600
        if cached and (fresh and not refresh):
            prices.update(cached.get("prices", {}))
        else:
            try:
                if client is None:
                    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=True) as c:
                        r = c.get(cp["url"])
                else:
                    r = client.get(cp["url"])
                got = parse_case_prices(r.text, cp["card"], cp["price"]) if r.status_code == 200 else {}
                if got:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps({"fetched": time.time(), "prices": got}, ensure_ascii=False), encoding="utf-8")
                    prices.update(got)
                elif cached:
                    prices.update(cached.get("prices", {}))
            except httpx.HTTPError as e:
                log.warning("цены кейсов не получены: %r", e)
                if cached:
                    prices.update(cached.get("prices", {}))
    for name, c in (cfg.get("cases") or {}).items():  # yaml главнее
        if isinstance(c, dict) and c.get("price") is not None:
            prices[name] = float(c["price"])
    return prices
