"""Составы кейсов: какие предметы лежат в кейсе, сколько стоят, какой редкости (и шанс, если сайт его показывает).

Откуда берутся:
- case-battle: публичные страницы кейсов, по одной раз в 3 секунды (как человек листает сайт), кэш 12 часов.
  В yaml:
    case_contents:
      list_url: https://site/                       # страница со ссылками на кейсы
      link: "<regex с группами title и href>"       # ссылка на страницу кейса
      unit: "<regex с группами name, price, rarity, chance>"  # предмет на странице кейса
      delay_s: 3
      cache_hours: 12
- сайты с проверкой: наблюдатель в окне сайта собирает состав, когда вы открываете страницу кейса.

Это не аналитика ленты: здесь только то, что сайт сам показывает в кейсе. Без шансов предметов
настоящую выгоду не посчитать (дорогие выпадают реже), поэтому считается то, что гарантировано:
худший дроп, лучший дроп и сколько предметов дороже кейса. Если сайт показывает шансы — и ожидаемый возврат.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin

import httpx

from .caseinfo import case_prices, norm
from .parse import to_float
from .sources.base import USER_AGENT

log = logging.getLogger("drop_pulse.contents")
MIN_DELAY = 2.0   # не чаще одной страницы в 2 секунды, даже если в yaml меньше


def _path(cfg: dict) -> Path:
    return Path("data") / f"{cfg['name']}.contents.json"


def _chance(v) -> float | None:
    """'0,25%' / '0.25' → 0.0025."""
    if v in (None, ""):
        return None
    x = to_float(str(v).replace("%", ""))
    return x / 100 if x is not None and 0 < x <= 100 else None


def clean_items(items) -> list[dict]:
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        name = " ".join(html.unescape(str(it.get("name") or "")).split())[:160]
        price = to_float(it.get("price"))
        if not name or not price or price <= 0:
            continue
        rarity = str(it.get("rarity") or "").lower()[:24] or None
        out.append({"name": name, "price": round(price, 2), "rarity": rarity, "chance": _chance(it.get("chance"))})
    return out


# ---------- разбор страниц (HTTP) ----------

def parse_links(text: str, link_re: str, base: str) -> list[tuple[str, str]]:
    seen, out = set(), []
    for m in re.finditer(link_re, text, re.S):
        title = " ".join(html.unescape(m.group("title")).split())
        url = urljoin(base, html.unescape(m.group("href")))
        if title and url not in seen:
            seen.add(url)
            out.append((title, url))
    return out


def parse_units(text: str, unit_re: str) -> list[dict]:
    items = []
    for m in re.finditer(unit_re, text, re.S):
        g = m.groupdict()
        items.append({"name": g.get("name"), "price": g.get("price"), "rarity": g.get("rarity"), "chance": g.get("chance")})
    return clean_items(items)


# ---------- хранение ----------

def load(cfg: dict) -> dict:
    try:
        data = json.loads(_path(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cases": {}}
    if not isinstance(data, dict) or not isinstance(data.get("cases"), dict):
        return {"cases": {}}
    return data


def _write(cfg: dict, data: dict) -> None:
    path = _path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def save_case(cfg: dict, title: str, items: list[dict], url: str = "", slug: str = "", source: str = "page",
              price=None) -> bool:
    items = clean_items(items)
    price = to_float(price)
    title = " ".join(str(title or "").replace("«", "").replace("»", "").split())[:120]
    if not title or len(items) < 2:
        return False
    data = load(cfg)
    data["cases"][title] = {"url": url, "slug": slug, "fetched": time.time(), "source": source, "items": items,
                            "price": price if price and price > 0 else None}
    _write(cfg, data)
    return True


def save_dom_contents(cfg: dict, payload: dict) -> bool:
    """Событие dom-contents из окна сайта: {title, slug, path, items:[{name, price, rarity, chance}]}."""
    if not isinstance(payload, dict):
        return False
    return save_case(cfg, payload.get("title") or payload.get("slug") or "", payload.get("items") or [],
                     url=str(payload.get("path") or ""), slug=str(payload.get("slug") or ""), source="window",
                     price=payload.get("price"))


# ---------- обход страниц кейсов (только сайты с case_contents в yaml) ----------

class Crawler:
    """Читает страницы кейсов по одной, не чаще раза в delay_s. Свежие (моложе cache_hours) пропускает."""

    def __init__(self, cfg: dict, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self.transport = transport
        self.cc = cfg.get("case_contents") or {}
        self.total = 0
        self.done = 0
        self.failed = 0
        self.running = False
        self.message = ""
        self.finished_at: float | None = None
        self._task: asyncio.Task | None = None

    @property
    def available(self) -> bool:
        return bool(self.cc.get("list_url") and self.cc.get("link") and self.cc.get("unit"))

    def state(self) -> dict:
        return {"available": self.available, "running": self.running, "total": self.total, "done": self.done,
                "failed": self.failed, "message": self.message, "finished_at": self.finished_at}

    def start(self, force: bool = False) -> bool:
        if not self.available or self.running:
            return False
        self.running = True
        self._task = asyncio.create_task(self._run(force))
        return True

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def _run(self, force: bool) -> None:
        delay = max(MIN_DELAY, float(self.cc.get("delay_s", 3)))
        max_age = float(self.cc.get("cache_hours", 12)) * 3600
        self.total = self.done = self.failed = 0
        self.message = "читаю список кейсов"
        try:
            async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=True,
                                         transport=self.transport) as c:
                r = await c.get(self.cc["list_url"])
                if r.status_code != 200:
                    self.message = f"сайт ответил {r.status_code}: список кейсов не прочитан"
                    return
                links = parse_links(r.text, self.cc["link"], self.cc["list_url"])
                if not links:
                    self.message = "на странице не нашлось ссылок на кейсы: сайт мог поменять вёрстку"
                    return
                have = load(self.cfg)["cases"]
                todo = [(t, u) for t, u in links
                        if force or time.time() - (have.get(t) or {}).get("fetched", 0) > max_age]
                self.total, self.done = len(links), len(links) - len(todo)
                for title, url in todo:
                    await asyncio.sleep(delay)
                    self.message = f"читаю «{title}»"
                    try:
                        page = await c.get(url)
                        items = parse_units(page.text, self.cc["unit"]) if page.status_code == 200 else []
                        if page.status_code in (403, 429, 503):
                            self.message = f"сайт ответил {page.status_code}: остановлено, попробуйте позже"
                            return
                        if not save_case(self.cfg, title, items, url=url, source="page"):
                            self.failed += 1
                    except httpx.HTTPError as e:
                        log.warning("страница кейса %s: %r", url, e)
                        self.failed += 1
                    self.done += 1
                self.message = "составы прочитаны"
        except httpx.HTTPError as e:
            self.message = f"нет связи с сайтом: {e.__class__.__name__}"
        except asyncio.CancelledError:
            self.message = "остановлено"
            raise
        finally:
            self.running = False
            self.finished_at = time.time()


# ---------- выгода по составу ----------

def case_value(items: list[dict], price: float | None) -> dict:
    prices = sorted(it["price"] for it in items)
    out = {"n": len(prices), "min": prices[0] if prices else None, "max": prices[-1] if prices else None,
           "median": prices[len(prices) // 2] if prices else None,
           "floor": None, "top_x": None, "above": None, "above_share": None,
           "chances": False, "ev": None, "profit": None, "chance_sum": None}
    if not prices or not price:
        return out
    out["floor"] = prices[0] / price                 # гарантированно вернётся хотя бы столько
    out["top_x"] = prices[-1] / price
    out["above"] = sum(p >= price for p in prices)
    out["above_share"] = out["above"] / len(prices)  # доля ПРЕДМЕТОВ, а не шанс
    ch = [it.get("chance") for it in items]
    if all(c is not None for c in ch):
        s = sum(ch)
        if 0.9 <= s <= 1.1:                          # шансы с сайта сходятся в 100%
            out["chances"] = True
            out["chance_sum"] = s
            out["ev"] = sum(c / s * it["price"] for c, it in zip(ch, items)) / price
            out["profit"] = sum(c / s for c, it in zip(ch, items) if it["price"] >= price)
    return out


def _declared_chances(cfg: dict, title: str) -> dict[str, float]:
    for name, c in (cfg.get("cases") or {}).items():
        if norm(name) == norm(title) and isinstance(c, dict):
            odds = c.get("odds") or {}
            return {norm(k): (float(v["chance"]) if isinstance(v, dict) else float(v)) / 100
                    for k, v in odds.items() if (v.get("chance") if isinstance(v, dict) else v) is not None}
    return {}


SORTS = {
    "floor": lambda r: (-(r["floor"] or 0), -(r["above_share"] or 0)),       # надёжнее: худший дроп дороже
    "above": lambda r: (-(r["above_share"] or 0), -(r["floor"] or 0)),       # больше предметов дороже кейса
    "top": lambda r: (-(r["top_x"] or 0), -(r["floor"] or 0)),               # самый дорогой предмет
    "ev": lambda r: (-(r["ev"] if r["ev"] is not None else -1), -(r["floor"] or 0)),  # по шансам сайта
}


def _rows(cfg: dict) -> list[dict]:
    data = load(cfg)
    prices = case_prices(cfg)
    nprices = {norm(k): v for k, v in prices.items()}
    rows = []
    for title, c in data["cases"].items():
        items = c.get("items") or []
        declared = _declared_chances(cfg, title)
        if declared:
            items = [{**it, "chance": declared.get(norm(it["name"]), it.get("chance"))} for it in items]
        # цена с карточки кейса; если карточки не было — с кнопки «Открыть за …» на странице кейса
        price = prices.get(title) or nprices.get(norm(title)) or nprices.get(norm(c.get("slug"))) or c.get("price")
        items = sorted(items, key=lambda it: -it["price"])
        rows.append({"name": title, "price": price, "fetched": c.get("fetched"), "source": c.get("source"),
                     "url": c.get("url"), **case_value(items, price),
                     "top_item": items[0]["name"] if items else None,
                     "min_item": items[-1]["name"] if items else None, "_items": items})
    return rows


def value_table(cfg: dict, budget: float | None = None, sort: str = "floor", feed: dict | None = None) -> dict:
    """Рейтинг кейсов по составу. feed — {norm(кейс): {profit, n}} из ленты, только для сравнения."""
    rows = _rows(cfg)
    no_price = [r["name"] for r in rows if not r["price"]]
    priced = [r for r in rows if r["price"]]
    over = 0
    if budget:
        over = sum(1 for r in priced if r["price"] > budget)
        priced = [r for r in priced if r["price"] <= budget]
    sort = sort if sort in SORTS else "floor"
    if sort == "ev" and not any(r["chances"] for r in priced):
        sort = "floor"
    priced.sort(key=lambda r: (*SORTS[sort](r), r["name"]))
    for r in priced:
        r.pop("_items", None)
        f = (feed or {}).get(norm(r["name"]))
        r["feed"] = f
    with_odds = [r for r in priced if r["chances"]]
    return {"rows": priced, "sort": sort, "no_price": no_price, "over_budget": over, "total": len(rows),
            "with_odds": len(with_odds),
            "best": priced[0]["name"] if priced else None,
            "best_ev": max(with_odds, key=lambda r: r["ev"])["name"] if with_odds else None,
            "updated": max((r["fetched"] or 0 for r in rows), default=0) or None}


def case_detail(cfg: dict, name: str) -> dict | None:
    for r in _rows(cfg):
        if r["name"] == name or norm(r["name"]) == norm(name):
            items = r.pop("_items")
            price = r["price"]
            r["items"] = [{**it, "x": (it["price"] / price) if price else None} for it in items]
            return r
    return None
