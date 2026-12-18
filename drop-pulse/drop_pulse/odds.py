"""Шансы по кейсам по ленте и сверка с заявленными (этап 4).

Главная оговорка: доля предмета в ленте равна шансу открытия, только если лента
показывает ВСЕ открытия. Многие сайты показывают витрину — в основном дорогие
дропы. Это видно по цене кейса: если дешевле цены кейса меньше 30% дропов или
средний дроп по ленте дороже самого кейса (сайт работал бы в убыток), лента
отфильтрована, и вместо «шанса» показывается «доля в ленте».
"""
from __future__ import annotations

import math
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .caseinfo import norm
from .model import Drop

MIN_OPENINGS = 30        # меньше — «мало данных»
TIERS = (2, 5, 10)       # «хороший дроп»: во сколько раз дроп дороже кейса
CHEAP_SHARE_MIN = 0.30   # SPEC: дропов дешевле цены кейса меньше 30% → лента фильтруется
ALPHA = 0.05


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def opens_needed(p: float, q: float) -> int | None:
    """Сколько открытий нужно, чтобы с вероятностью q получить предмет хотя бы раз."""
    if p <= 0:
        return None
    if p >= 1:
        return 1
    return math.ceil(math.log(1 - q) / math.log(1 - p))


def _log_pmf(k: int, n: int, p: float) -> float:
    if p <= 0:
        return 0.0 if k == 0 else -math.inf
    if p >= 1:
        return 0.0 if k == n else -math.inf
    return (math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)
            + k * math.log(p) + (n - k) * math.log1p(-p))


def binom_two_sided(k: int, n: int, p: float) -> float:
    """Точный двусторонний биномиальный тест (как scipy, метод minlike)."""
    if n == 0:
        return 1.0
    lk = _log_pmf(k, n, p)
    total = 0.0
    for i in range(n + 1):
        li = _log_pmf(i, n, p)
        if li <= lk + 1e-7:
            total += math.exp(li)
    return min(1.0, total)


@dataclass
class ItemStat:
    item: str
    count: int
    share: float
    lo: float
    hi: float
    avg_price: float | None
    n50: int | None = None
    n90: int | None = None
    declared: float | None = None   # заявленный шанс, доля 0..1
    verdict: str | None = None      # сходится / реже заявленного / чаще / мало данных
    p_value: float | None = None


@dataclass
class CaseStat:
    case: str
    n: int
    price: float | None
    avg_drop: float | None
    rtp_feed: float | None          # средний дроп по ленте / цена кейса
    cheap_share: float | None       # доля дропов дешевле цены кейса
    filtered: bool | None           # True — витрина, False — похоже на полную ленту, None — нельзя проверить
    reasons: list[str] = field(default_factory=list)
    items: list[ItemStat] = field(default_factory=list)
    declared_rtp: float | None = None
    enough: bool = True
    profit: float | None = None      # доля дропов не дешевле цены кейса = шанс окупить открытие
    profit_lo: float | None = None
    profit_hi: float | None = None
    n_priced: int = 0                # дропов с известной ценой
    k_profit: int = 0                # из них не дешевле цены кейса
    sum_priced: float = 0.0          # сумма их цен
    k_tiers: dict = field(default_factory=dict)   # {2: сколько дропов не дешевле двух цен кейса, 5: …, 10: …}


def _declared(case_cfg: dict) -> tuple[dict[str, float], dict[str, float]]:
    """odds: {"предмет": 1.5} или {"предмет": {chance: 1.5, price: 1200}} — шанс в процентах."""
    odds, prices = {}, {}
    for item, v in (case_cfg.get("odds") or {}).items():
        if isinstance(v, dict):
            if v.get("chance") is not None:
                odds[item] = float(v["chance"]) / 100
            if v.get("price") is not None:
                prices[item] = float(v["price"])
        else:
            odds[item] = float(v) / 100
    return odds, prices


def case_stats(drops: list[Drop], cases_cfg: dict | None = None, prices: dict[str, float] | None = None,
               min_openings: int = MIN_OPENINGS) -> list[CaseStat]:
    cases_cfg = cases_cfg or {}
    prices = prices or {}
    nprices = {norm(k): v for k, v in prices.items() if norm(k)}
    by: dict[str, list[Drop]] = defaultdict(list)
    for d in drops:
        if d.kind == "case" and d.case:
            by[d.case].append(d)
    out: list[CaseStat] = []
    for case, ds in by.items():
        n = len(ds)
        ccfg = cases_cfg.get(case) or {}
        price = ccfg.get("price")
        if price is None:
            price = prices.get(case, nprices.get(norm(case)))
        price = float(price) if price is not None else None
        priced = [d.price for d in ds if d.price is not None]
        avg = sum(priced) / len(priced) if priced else None
        rtp = avg / price if (avg is not None and price) else None
        cheap = sum(p < price for p in priced) / len(priced) if (priced and price) else None
        st = CaseStat(case, n, price, avg, rtp, cheap, None, enough=n >= min_openings,
                      n_priced=len(priced), sum_priced=sum(priced))
        if priced and price:
            st.k_profit = sum(p >= price for p in priced)
            st.profit = st.k_profit / len(priced)
            st.profit_lo, st.profit_hi = wilson(st.k_profit, len(priced))
            st.k_tiers = {m: sum(p >= price * m for p in priced) for m in TIERS}
        if price is None:
            st.reasons.append("цена кейса неизвестна — полноту ленты проверить нельзя")
        elif st.enough:
            if cheap is not None and cheap < CHEAP_SHARE_MIN:
                st.reasons.append(f"дешевле цены кейса только {cheap:.0%} дропов (у полной ленты обычно больше {CHEAP_SHARE_MIN:.0%})")
            if rtp is not None and rtp > 1.0:
                st.reasons.append(f"средний дроп по ленте — {rtp:.0%} цены кейса: так сайт работал бы в убыток")
            st.filtered = bool(st.reasons)

        odds, dprices = _declared(ccfg)
        counts = Counter(d.item for d in ds)
        pr: dict[str, list[float]] = defaultdict(list)
        for d in ds:
            if d.price is not None:
                pr[d.item].append(d.price)
        names = set(counts) | set(odds)
        m = len([i for i in names if i in odds]) or 1
        for item in names:
            k = counts.get(item, 0)
            lo, hi = wilson(k, n)
            ip = pr.get(item)
            it = ItemStat(item, k, k / n if n else 0.0, lo, hi, sum(ip) / len(ip) if ip else dprices.get(item))
            if st.filtered is False:
                it.n50, it.n90 = opens_needed(it.share, 0.5), opens_needed(it.share, 0.9)
            if item in odds:
                p = odds[item]
                it.declared = p
                if n * p < 5 and k < 5:
                    it.verdict = "мало данных"
                else:
                    it.p_value = binom_two_sided(k, n, p)
                    if it.p_value < ALPHA / m:
                        it.verdict = "реже заявленного" if k / n < p else "чаще заявленного"
                    else:
                        it.verdict = "сходится"
            st.items.append(it)
        st.items.sort(key=lambda i: (-i.count, -(i.declared or 0), i.item))
        if odds and price:
            vals = [(p, (pr.get(i) and sum(pr[i]) / len(pr[i])) or dprices.get(i)) for i, p in odds.items()]
            if all(v is not None for _, v in vals):
                st.declared_rtp = sum(p * v for p, v in vals) / price
        out.append(st)
    out.sort(key=lambda s: -s.n)
    return out


def overall_filter(stats: list[CaseStat]) -> tuple[int, int]:
    """Сколько кейсов (с достаточными данными и ценой) похожи на витрину."""
    checked = [s for s in stats if s.filtered is not None]
    return sum(1 for s in checked if s.filtered), len(checked)


def site_overall(stats: list[CaseStat]) -> dict:
    """Общий шанс окупить открытие на одном сайте.

    Считается только по кейсам этого сайта, лента которых похожа на полную и набрала MIN_OPENINGS
    открытий: витрина завысила бы шанс. Кейсы весят столько, сколько их открывают.
    """
    used = [s for s in stats if s.filtered is False and s.enough and s.price and s.n_priced]
    out = {"cases_total": len(stats), "cases_used": len(used),
           "showcase": sum(1 for s in stats if s.enough and s.filtered),
           "little": sum(1 for s in stats if not s.enough),
           "no_price": sum(1 for s in stats if s.enough and s.filtered is None),
           "opens_total": sum(s.n for s in stats), "opens_used": sum(s.n for s in used),
           "profit": None, "profit_lo": None, "profit_hi": None, "rtp": None,
           "avg_price": None, "avg_return": None, "tiers": None, "n_priced": 0}
    n = sum(s.n_priced for s in used)
    if not n:
        return out
    out["n_priced"] = n
    out["tiers"] = {str(m): sum(s.k_tiers.get(m, 0) for s in used) / n for m in TIERS}
    k = sum(s.k_profit for s in used)
    spent = sum(s.n_priced * s.price for s in used)
    got = sum(s.sum_priced for s in used)
    out["profit"] = k / n
    out["profit_lo"], out["profit_hi"] = wilson(k, n)
    out["rtp"] = got / spent
    out["avg_price"], out["avg_return"] = spent / n, got / n
    return out


def site_odds(cfg: dict, db_path: str | Path) -> tuple[list[CaseStat], list[Drop]]:
    """Шансы по базе сайта: открытия кейсов из SQLite + цены кейсов (yaml, страница сайта)."""
    from .caseinfo import case_prices
    from .store import Store
    store = Store(db_path)
    try:
        drops = store.drops(cfg["name"], kind="case")
    finally:
        store.close()
    return case_stats(drops, cfg.get("cases"), case_prices(cfg)), drops


def _r(x: float | None, nd: int = 5) -> float | None:
    return None if x is None else round(x, nd)


def case_status(s: CaseStat) -> str:
    """rated — шанс посчитан; little — мало открытий; showcase — лента-витрина; noprice — нет цены кейса."""
    if not s.enough:
        return "little"
    if s.filtered is None:
        return "noprice"
    if s.filtered or s.profit is None:
        return "showcase" if s.filtered else "noprice"
    return "rated"


def _case_verdict(s: CaseStat, min_openings: int = MIN_OPENINGS) -> dict:
    from .verdict import case_verdict, unknown
    status = case_status(s)
    if status == "rated":
        return case_verdict(s.profit, s.rtp_feed)
    if status == "little":
        return unknown(f"мало данных: {s.n} из {min_openings} открытий")
    if status == "showcase":
        return unknown("лента этого кейса — витрина: настоящий шанс ниже, по ленте его не узнать")
    return unknown("цена кейса неизвестна")


def _overall_verdict(ov: dict) -> dict:
    from .verdict import case_verdict, unknown
    if ov["profit"] is not None:
        return case_verdict(ov["profit"], ov["rtp"])
    if not ov["cases_total"]:
        return unknown("пока нет открытий кейсов")
    if ov["showcase"] and not ov["little"] and not ov["no_price"]:
        return unknown("все кейсы с данными похожи на витрину")
    if ov["no_price"] and not ov["little"]:
        return unknown("цены кейсов неизвестны")
    return unknown("мало данных")


def to_payload(cfg: dict, stats: list[CaseStat], drops: list[Drop], max_cases: int = 80,
               max_items: int = 15, license_label: str = "") -> dict:
    """Данные для панели шансов в окне сайта (overlay.js) и для окна приложения."""
    bad, checked = overall_filter(stats)
    ov = site_overall(stats)
    ov["verdict"] = _overall_verdict(ov)
    for key in ("profit", "profit_lo", "profit_hi", "rtp"):
        ov[key] = _r(ov[key])
    for key in ("avg_price", "avg_return"):
        ov[key] = _r(ov[key], 2)
    if ov["tiers"]:
        ov["tiers"] = {k: _r(v) for k, v in ov["tiers"].items()}
    return {
        "site": cfg["name"], "currency": cfg.get("currency", ""), "updated": time.strftime("%H:%M"),
        "license": license_label,
        "min": MIN_OPENINGS, "total": len(drops), "bad": bad, "checked": checked,
        "since": min((d.ts for d in drops), default=None),
        "overall": ov,
        "cases": [{
            "name": s.case, "key": norm(s.case), "n": s.n, "price": s.price, "avg": _r(s.avg_drop, 2),
            "rtp": _r(s.rtp_feed, 3), "cheap": _r(s.cheap_share, 3), "filtered": s.filtered, "enough": s.enough,
            "reasons": s.reasons, "declared_rtp": _r(s.declared_rtp, 3),
            "profit": _r(s.profit), "profit_lo": _r(s.profit_lo), "profit_hi": _r(s.profit_hi),
            "kp": s.k_profit, "np": s.n_priced, "status": case_status(s), "verdict": _case_verdict(s),
            "tiers": {str(m): _r(k / s.n_priced) for m, k in s.k_tiers.items()} if s.n_priced and s.k_tiers else None,
            "items": [{"item": i.item, "count": i.count, "share": _r(i.share), "lo": _r(i.lo), "hi": _r(i.hi),
                       "avg": _r(i.avg_price, 2), "n50": i.n50, "n90": i.n90, "declared": i.declared,
                       "verdict": i.verdict} for i in s.items[:max_items]],
        } for s in stats[:max_cases]],
    }


def upgrade_math(stake: float, target: float, chance_pct: float | None = None) -> dict:
    """Апгрейд: ставка stake, предмет за target, шанс с сайта (в процентах, если известен).

    Без комиссии честный шанс = stake / target (тогда в среднем ноль). Сайт показывает
    шанс ниже — разница и есть его доля. Ожидаемый возврат = шанс × target / stake.
    """
    if not stake or not target or not (math.isfinite(stake) and math.isfinite(target)) or stake <= 0 or target <= 0:
        raise ValueError("ставка и цена предмета должны быть больше нуля")
    if chance_pct is not None and not math.isfinite(chance_pct):
        raise ValueError("шанс должен быть числом")
    fair = min(1.0, stake / target)
    out: dict = {"stake": stake, "target": target, "fair": fair, "chance": None, "ev": None, "loss": None,
                 "edge": None, "n50": None, "tries_per_win": None}
    if chance_pct is not None:
        p = max(0.0, min(1.0, float(chance_pct) / 100))
        ev = p * target / stake
        out.update(chance=p, ev=ev, loss=stake * (1 - ev), edge=(1 - p / fair) if fair else None,
                   n50=opens_needed(p, 0.5), tries_per_win=(1 / p) if p > 0 else None)
    return out
