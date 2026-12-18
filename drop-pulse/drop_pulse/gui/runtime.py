"""Сайты внутри окна приложения: запуск и остановка ленты, статусы, последние дропы, шансы."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from ..config import load_site
from ..feed import pump
from ..live import drain, overlay_fn, viewer_cfg, wants_window
from .. import chance as chancemod
from .. import contents as contentsmod
from ..livechance import LiveBook
from .. import plan as planmod
from ..caseinfo import norm
from ..parse import Parser
from ..sources import ProtectionError, SourceError, make_source
from ..sources.dom import DOMSource
from ..store import Store

log = logging.getLogger("drop_pulse.gui")

TITLES = {"casebattle": "case-battle", "caser": "caser", "dinodrop": "dinodrop", "skinbro": "skinbro"}


@dataclass
class SiteRun:
    name: str
    path: Path
    cfg: dict
    state: str = "stopped"          # stopped | starting | check | running | error
    message: str = "не запущен"
    task: asyncio.Task | None = None
    source: object | None = None
    session_drops: int = 0
    last_drop_at: float | None = None
    started_at: float | None = None
    log: deque = field(default_factory=lambda: deque(maxlen=20))

    @property
    def db(self) -> str:
        return str(Path("data") / f"{self.name}.db")

    @property
    def title(self) -> str:
        return TITLES.get(self.name, self.name)

    @property
    def mode(self) -> str:
        return "окно сайта" if self.cfg["source"]["type"] == "dom" else "прямое подключение"


class Runtime:
    def __init__(self, site_paths: list[Path], license_label: str = ""):
        self.sites: dict[str, SiteRun] = {}
        for p in site_paths:
            try:
                cfg = load_site(p)
            except Exception as e:  # noqa: BLE001 — сломанный yaml не должен ронять приложение
                log.warning("не прочитан %s: %r", p, e)
                continue
            self.sites[cfg["name"]] = SiteRun(cfg["name"], Path(p), cfg)
        self.feed: deque[dict] = deque(maxlen=300)
        self.license_label = license_label
        self._odds_cache: dict[str, tuple[float, dict]] = {}
        self._count_cache: tuple[float, dict[str, int]] = (0.0, {})
        self._price_cache: dict[str, tuple[float, dict]] = {}
        self._site_price_cache: dict[str, tuple[float, dict]] = {}
        self._crawlers: dict[str, contentsmod.Crawler] = {}
        self.books: dict[str, LiveBook] = {n: LiveBook() for n in self.sites}   # живой шанс: события последних минут

    # ---------- статусы ----------

    def _note(self, sr: SiteRun, msg: str) -> None:
        sr.message = msg
        sr.log.append((time.time(), msg))
        low = msg.lower()
        if "проверку" in low and "пройдена" not in low:
            sr.state = "check"
        elif "лента найдена" in low or "проверка пройдена" in low:
            sr.state = "running"
        log.info("[%s] %s", sr.name, msg)

    def case_counts(self) -> dict[str, int]:
        t, cached = self._count_cache
        if time.time() - t < 10:
            return cached
        out = {}
        for sr in self.sites.values():
            if not Path(sr.db).exists():
                out[sr.name] = 0
                continue
            st = Store(sr.db)
            try:
                out[sr.name] = st.db.execute("SELECT COUNT(*) FROM drops WHERE source=? AND kind='case'",
                                             (sr.name,)).fetchone()[0]
            finally:
                st.close()
        self._count_cache = (time.time(), out)
        return out

    def state(self) -> dict:
        counts = self.case_counts()
        sites = []
        for sr in self.sites.values():
            if sr.state == "starting" and getattr(sr.source, "connected", False):
                sr.state = "running"
                sr.message = "подключено, жду дропы"
            sites.append({
                "name": sr.name, "title": sr.title, "url": sr.cfg.get("url"), "mode": sr.mode,
                "state": sr.state, "message": sr.message, "session_drops": sr.session_drops,
                "last_drop_at": sr.last_drop_at, "case_openings": counts.get(sr.name, 0),
                "currency": sr.cfg.get("currency", ""),
            })
        return {"sites": sites, "feed": list(self.feed)[-120:], "now": time.time()}

    # ---------- запуск ----------

    def _on_drops(self, sr: SiteRun):
        cur = sr.cfg.get("currency", "")

        book = self.books.setdefault(sr.name, LiveBook())

        def cb(new, _t):
            now = time.time()
            for d in new:
                # Время прихода: часы сайта могут врать. Но событие из истории, которую сайт прислал при
                # открытии страницы (оно старше на минуты), ложится на своё время, а не на «сейчас».
                age = now - d.ts
                if age <= book.window:
                    book.add(d.ts if age > 5 else now, d.kind, d.item, d.price, d.case)
                sr.session_drops += 1
                sr.last_drop_at = d.ts
                if sr.state in ("starting", "check"):
                    sr.state = "running"
                    sr.message = "лента идёт"
                self.feed.append({"t": d.ts, "site": sr.title, "kind": d.kind, "price": d.price, "item": d.item,
                                  "case": d.case, "rarity": d.rarity, "currency": cur})
        return cb

    async def _run(self, sr: SiteRun) -> None:
        cfg = sr.cfg
        store = Store(sr.db)
        src = make_source(cfg, lambda m: self._note(sr, m))
        sr.source = src
        overlay = overlay_fn(cfg, sr.db, self.license_label)
        if isinstance(src, DOMSource):
            src.overlay = overlay
        jobs = [self._guard_feed(sr, pump(src, Parser(cfg), store, self._on_drops(sr)))]
        if not isinstance(src, DOMSource) and wants_window(cfg):
            viewer = DOMSource(viewer_cfg(cfg), lambda m: self._note_viewer(sr, m))
            viewer.overlay = overlay
            jobs.append(self._guard_viewer(sr, drain(viewer)))
        watcher = asyncio.create_task(self._watch_cfg(sr, src)) if isinstance(src, DOMSource) else None
        try:
            await asyncio.gather(*jobs)
        finally:
            if watcher:
                watcher.cancel()
            store.close()

    async def _watch_cfg(self, sr: SiteRun, src: DOMSource, every: float = 5) -> None:
        """Поправили container / item / fields в файле сайта — применяем к открытому окну без перезапуска."""
        def stamp() -> float:
            try:
                return sr.path.stat().st_mtime
            except OSError:
                return 0.0
        seen = stamp()
        while True:
            await asyncio.sleep(every)
            now = stamp()
            if now == seen:
                continue
            seen = now
            try:
                cfg = load_site(sr.path)
            except Exception as e:  # noqa: BLE001 — файл правят прямо сейчас
                self._note(sr, f"файл сайта не прочитан: {e}")
                continue
            if cfg["source"].get("type") == "dom":
                src.reconfigure(cfg["source"])

    def _note_viewer(self, sr: SiteRun, msg: str) -> None:
        sr.log.append((time.time(), "окно: " + msg))
        if "проверку" in msg.lower() and "пройдена" not in msg.lower():
            sr.message = "окно сайта: " + msg

    async def _guard_feed(self, sr: SiteRun, coro) -> None:
        try:
            await coro
            sr.state, sr.message = "stopped", "лента закончилась"
        except ProtectionError as e:
            sr.state, sr.message = "error", f"стоп: {e}"
        except SourceError as e:
            sr.state, sr.message = "error", str(e)
        except asyncio.CancelledError:
            sr.state, sr.message = "stopped", "остановлен"
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("сайт %s", sr.name)
            sr.state, sr.message = "error", f"ошибка: {e}"

    async def _guard_viewer(self, sr: SiteRun, coro) -> None:
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — окно с панелью не главное, лента идёт дальше
            sr.log.append((time.time(), f"окно сайта: {e}"))

    async def start(self, name: str) -> None:
        names = list(self.sites) if name == "*" else [name]
        for n in names:
            sr = self.sites.get(n)
            if not sr or (sr.task and not sr.task.done()):
                continue
            sr.state, sr.message = "starting", "запускаю"
            sr.started_at = time.time()
            sr.session_drops = 0
            sr.task = asyncio.create_task(self._run(sr))

    async def stop(self, name: str) -> None:
        names = list(self.sites) if name == "*" else [name]
        tasks = []
        for n in names:
            sr = self.sites.get(n)
            if sr and sr.task and not sr.task.done():
                sr.task.cancel()
                tasks.append(sr.task)
        if name == "*":
            for c in self._crawlers.values():
                tasks.append(asyncio.create_task(c.stop()))
        if tasks:
            await asyncio.wait(tasks, timeout=15)
        for n in names:
            sr = self.sites.get(n)
            if sr and sr.state not in ("error",):
                sr.state, sr.message = "stopped", "остановлен"

    # ---------- шансы ----------

    async def odds(self, name: str, max_age: float = 15) -> dict | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        t, cached = self._odds_cache.get(name, (0.0, None))
        if cached is not None and time.time() - t < max_age:
            return cached
        payload = await asyncio.to_thread(overlay_fn(sr.cfg, sr.db, self.license_label))
        payload["title"] = sr.title
        self._odds_cache[name] = (time.time(), payload)
        return payload

    # ---------- подбор ----------

    def _feed_prices(self, sr: SiteRun) -> tuple[dict, int]:
        store = Store(sr.db)
        try:
            drops = store.drops(sr.cfg["name"])
        finally:
            store.close()
        return planmod.feed_prices(drops), sum(1 for d in drops if d.kind == "upgrade")

    async def prices(self, name: str, max_age: float = 60) -> tuple[dict, int] | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        t, cached = self._price_cache.get(name, (0.0, None))
        if cached is None or time.time() - t > max_age:
            cached = await asyncio.to_thread(self._feed_prices, sr)
            self._price_cache[name] = (time.time(), cached)
        return cached

    async def plan(self, name: str, target: float | None = None, budget: float | None = None) -> dict | None:
        odds = await self.odds(name)
        got = await self.prices(name)
        if odds is None or got is None:
            return None
        sr = self.sites[name]
        fp, upgrades = got
        saved = planmod.load(name)
        inv = []
        for it in saved["inventory"]:
            f = fp.get(norm(it["name"]))
            price = it["price"] if it["price"] is not None else (f["price"] if f else None)
            inv.append({"name": it["name"], "price": price, "own_price": it["price"] is not None,
                        "feed_price": f["price"] if f else None, "feed_n": f["n"] if f else 0})
        return {"site": name, "title": odds.get("title", name), "currency": odds.get("currency", ""),
                "min": odds.get("min"), "cases": planmod.rank_cases(odds["cases"], budget),
                "upgrade": planmod.upgrade_plan(inv, saved["checks"], target, planmod.site_model(sr.cfg)),
                "inventory": saved["inventory"], "checks": saved["checks"],
                "feed_upgrades": upgrades, "budget": budget}

    # ---------- выгода по составу ----------

    def crawler(self, name: str) -> contentsmod.Crawler | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        if name not in self._crawlers:
            self._crawlers[name] = contentsmod.Crawler(sr.cfg)
        return self._crawlers[name]

    def crawl(self, name: str, force: bool = False) -> bool:
        c = self.crawler(name)
        return bool(c and c.start(force))

    async def value(self, name: str, budget: float | None = None, sort: str = "floor") -> dict | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        odds = await self.odds(name)
        feed = {c["key"]: {"profit": c.get("profit"), "n": c.get("np") or 0, "filtered": c.get("filtered")}
                for c in (odds or {}).get("cases", []) if c.get("key")}
        table = await asyncio.to_thread(contentsmod.value_table, sr.cfg, budget, sort, feed)
        table.update({"site": name, "title": sr.title, "currency": sr.cfg.get("currency", ""), "budget": budget,
                      "crawl": self.crawler(name).state(), "window": wants_window(sr.cfg) or sr.cfg["source"]["type"] == "dom",
                      "running": sr.state in ("starting", "check", "running"), "url": sr.cfg.get("url")})
        return table

    async def value_case(self, name: str, case: str) -> dict | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        return await asyncio.to_thread(contentsmod.case_detail, sr.cfg, case)

    # ---------- шанс: вся аналитика сайта ----------

    def _kinds(self, sr: SiteRun) -> dict:
        if not Path(sr.db).exists():
            return {}
        store = Store(sr.db)
        try:
            return store.kinds(sr.cfg["name"])
        finally:
            store.close()

    async def chance(self, name: str) -> dict | None:
        sr = self.sites.get(name)
        odds = await self.odds(name)
        if not sr or odds is None:
            return None
        kinds = await asyncio.to_thread(self._kinds, sr)
        res = chancemod.site_chance(odds, planmod.load(name)["checks"], planmod.site_model(sr.cfg), kinds)
        res.update({"site": name, "title": sr.title, "state": sr.state, "message": sr.message,
                    "running": sr.state in ("starting", "check", "running")})
        return res

    # ---------- живой шанс: только лента, последние минуты ----------

    async def live(self, name: str) -> dict | None:
        """Считается каждую секунду по событиям в памяти; цены кейсов и «витрины» — из общего расчёта (раз в 20 с)."""
        sr = self.sites.get(name)
        if not sr:
            return None
        odds = await self.odds(name, max_age=20) or {}
        prices, skip = {}, set()
        for c in odds.get("cases", []):
            if c.get("key") and c.get("price"):
                prices[c["key"]] = c["price"]
            if c.get("key") and c.get("filtered"):
                skip.add(c["key"])
        for case, ccfg in (sr.cfg.get("cases") or {}).items():
            if (ccfg or {}).get("price"):
                prices.setdefault(norm(case), float(ccfg["price"]))
        prices = {**await self._site_prices(sr), **prices}   # и кейсы, которых ещё нет в базе: цена видна на сайте
        ov = odds.get("overall") or {}
        up = chancemod.upgrade_rows(planmod.load(name)["checks"], planmod.site_model(sr.cfg))
        return {"site": name, "title": sr.title, "currency": sr.cfg.get("currency", ""), "now": time.time(),
                "state": sr.state, "message": sr.message, "running": sr.state in ("starting", "check", "running"),
                "session_drops": sr.session_drops, "mode": sr.mode,
                "live": self.books.setdefault(name, LiveBook()).snapshot(prices=prices, skip=skip),
                "usual": {"profit": ov.get("profit"), "n": ov.get("n_priced") or 0, "rtp": ov.get("rtp")},
                "upgrade": {"source": up["source"], "rows": up["rows"]},
                "scale": chancemod.scale()}

    async def _site_prices(self, sr: SiteRun, max_age: float = 60) -> dict[str, float]:
        t, cached = self._site_price_cache.get(sr.name, (0.0, None))
        if cached is None or time.time() - t > max_age:
            from ..caseinfo import case_prices
            raw = await asyncio.to_thread(case_prices, sr.cfg)
            cached = {norm(k): float(v) for k, v in raw.items() if norm(k) and v}
            self._site_price_cache[sr.name] = (time.time(), cached)
        return cached

    # ---------- шанс апгрейда без шанса с сайта ----------

    def upgrade_estimate(self, name: str, stake: float, target: float) -> dict | None:
        sr = self.sites.get(name)
        if not sr:
            return None
        est = planmod.chance_estimate(stake, target, planmod.load(name)["checks"], planmod.site_model(sr.cfg))
        est["site"], est["title"] = name, sr.title
        return est
