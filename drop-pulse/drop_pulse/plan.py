"""Подбор для одного сайта: какой кейс открыть и какой скин кинуть в апгрейд.

Это только расчёт: программа ничего не открывает и не ставит.

Кейсы ранжируются по накопленной ленте этого сайта (только кейсы с полной лентой и данными).
Шанс апгрейда по ленте не посчитать: в ней только выигрыши. Поэтому комиссия сайта в апгрейде
берётся из проверок пользователя: «ставлю X, предмет за Y, сайт показывает Z%».
Инвентарь пользователь вписывает сам; цены скинов подсказывает лента этого же сайта.
"""
from __future__ import annotations

import json
import math
import os
import statistics
from collections import defaultdict
from pathlib import Path

from .caseinfo import norm

PLAN_FILE = Path("data") / "plan.json"
MULTS = (1.5, 2.0, 3.0, 5.0, 10.0)   # обычные множители апгрейда на сайтах
APPROX_KEEP = 0.85   # приблизительный шанс без проверок: сайт оставляет себе от 0 до 15% честного шанса
MAX_SKINS = 200
MAX_CHECKS = 30
MAX_PRICE = 10_000_000


class PlanError(ValueError):
    pass


# ---------- кейсы ----------

def two_prop_p(k1: int, n1: int, k2: int, n2: int) -> float:
    """Двусторонний z-тест для двух долей: насколько отрыв первого места не случаен."""
    if not n1 or not n2:
        return 1.0
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (k1 / n1 - k2 / n2) / se
    return math.erfc(abs(z) / math.sqrt(2))


def rank_cases(cases: list[dict], budget: float | None = None) -> dict:
    """cases — из to_payload (одного сайта). Ранжирует по шансу окупить открытие."""
    usable = [c for c in cases if c.get("filtered") is False and c.get("enough") and c.get("price")
              and c.get("np") and c.get("profit") is not None]
    over = 0
    if budget:
        over = sum(1 for c in usable if c["price"] > budget)
        usable = [c for c in usable if c["price"] <= budget]
    usable.sort(key=lambda c: (-c["profit"], -(c.get("rtp") or 0), c["name"]))
    rows = [{"name": c["name"], "price": c["price"], "n": c["n"], "profit": c["profit"],
             "lo": c.get("profit_lo"), "hi": c.get("profit_hi"), "rtp": c.get("rtp"),
             "per_open": (c["avg"] - c["price"]) if c.get("avg") is not None else None} for c in usable]
    out = {"rows": rows, "best": rows[0]["name"] if rows else None, "best_rtp": None, "sure": None,
           "p_value": None, "over_budget": over,
           "showcase": sum(1 for c in cases if c.get("enough") and c.get("filtered")),
           "little": sum(1 for c in cases if not c.get("enough")),
           "no_price": sum(1 for c in cases if c.get("enough") and c.get("filtered") is None),
           "total": len(cases)}
    if rows:
        top_rtp = max(usable, key=lambda c: (c.get("rtp") or 0))
        out["best_rtp"] = top_rtp["name"]
    if len(usable) >= 2:
        a, b = usable[0], usable[1]
        p = two_prop_p(a["kp"], a["np"], b["kp"], b["np"])
        out["p_value"], out["sure"] = round(p, 4), p < 0.05
    return out


# ---------- комиссия апгрейда ----------

def check_point(c: dict) -> tuple[float, float]:
    """Проверка → (множитель, доля честного шанса, которую сайт оставляет игроку)."""
    m = c["target"] / c["stake"]
    fair = min(1.0, c["stake"] / c["target"])
    return m, (c["chance"] / 100) / fair


def ratio_at(checks: list[dict], m: float) -> float | None:
    """Какую долю честного шанса сайт даёт при множителе m (между проверками — по прямой в log m)."""
    by: dict[float, list[float]] = defaultdict(list)
    for c in checks:
        cm, r = check_point(c)
        by[round(math.log(cm), 6)].append(r)
    pts = sorted((x, sum(v) / len(v)) for x, v in by.items())
    if not pts:
        return None
    x = round(math.log(m), 6)
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for (x0, r0), (x1, r1) in zip(pts, pts[1:]):
        if x0 <= x <= x1:
            return r0 + (r1 - r0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def site_model(cfg: dict) -> dict | None:
    """Формула шанса из настроек сайта (блок upgrade в yaml): шанс = coef × ставка / цена, не больше max_chance %."""
    u = (cfg or {}).get("upgrade") or {}
    try:
        coef = float(u["coef"])
    except (KeyError, TypeError, ValueError):
        return None
    if not 0.5 <= coef <= 1.2:
        return None
    return {"coef": coef, "cap": min(1.0, float(u.get("max_chance", 100)) / 100), "source": str(u.get("source", ""))}


def _site_ratio(model: dict, m: float) -> float:
    fair = min(1.0, 1 / m)
    return min(model["cap"], model["coef"] * fair) / fair


def ratio_fn(checks: list[dict], model: dict | None = None):
    """Доля честного шанса при множителе m: по проверкам пользователя, иначе по формуле сайта, иначе неизвестно."""
    if checks:
        return (lambda m: ratio_at(checks, m)), "checks"
    if model:
        return (lambda m: _site_ratio(model, m)), "site"
    return None, "approx"


def edge_summary(checks: list[dict], model: dict | None = None) -> dict:
    fn, source = ratio_fn(checks, model)
    if fn is None:
        return {"known": False, "checks": 0, "source": source, "keep_lo": APPROX_KEEP}
    rows = []
    for m in MULTS:
        r = fn(m)
        rows.append({"mult": m, "chance": min(1.0, r / m), "ev": r, "edge": 1 - r})
    rs = [x["ev"] for x in rows]
    best = max(rows, key=lambda x: (round(x["ev"], 4), x["chance"]))
    out = {"known": True, "checks": len(checks), "source": source, "rows": rows, "flat": max(rs) - min(rs) < 0.005,
           "best_mult": best["mult"], "min_edge": 1 - max(rs), "max_edge": 1 - min(rs)}
    if source == "site":
        out.update(coef=model["coef"], cap=model["cap"], cap_mult=model["coef"] / model["cap"])
    return out


def chance_estimate(stake: float, target: float, checks: list[dict], model: dict | None = None) -> dict:
    """Шанс апгрейда без шанса с сайта: по проверкам, по формуле сайта или приблизительно (диапазон)."""
    fair = min(1.0, stake / target)
    fn, kind = ratio_fn(checks, model)
    if fn is None:
        return {"kind": kind, "chance": fair * (1 + APPROX_KEEP) / 2, "lo": fair * APPROX_KEEP, "hi": fair,
                "fair": fair, "capped": False}
    r = fn(target / stake)
    capped = kind == "site" and model["coef"] * fair > model["cap"]
    return {"kind": kind, "chance": min(1.0, r * fair), "lo": None, "hi": None, "fair": fair, "capped": capped,
            "cap": model["cap"] if model else None, "coef": model["coef"] if model else None}


# ---------- апгрейд инвентаря ----------

def _option(price: float, m: float, r: float | None) -> dict:
    fair = min(1.0, 1 / m)
    chance = min(1.0, (r if r is not None else 1.0) * fair)
    ev = r if r is not None else None
    return {"mult": round(m, 3), "target": round(price * m, 2), "chance": chance, "fair": fair, "ev": ev,
            "lo": None if r is not None else fair * APPROX_KEEP,
            "loss": price * (1 - r) if r is not None else None,
            "tries": (1 / chance) if chance > 0 else None}


def upgrade_plan(inventory: list[dict], checks: list[dict], target: float | None = None,
                 model: dict | None = None) -> dict:
    """Для каждого скина: лучший множитель по комиссии сайта; при цели — шанс получить предмет за target."""
    edge = edge_summary(checks, model)
    fn, _ = ratio_fn(checks, model)
    skins = []
    for s in inventory:
        price = s.get("price")
        if not price:
            skins.append({**s, "best": None, "goal": None})
            continue
        opts = [_option(price, m, fn(m) if fn else None) for m in MULTS]
        best = None
        if edge["known"]:
            best = max(opts, key=lambda o: (round(o["ev"], 4), o["chance"]))
        goal = None
        if target and target > price:
            m = target / price
            goal = _option(price, m, fn(m) if fn else None)
        skins.append({**s, "best": best, "goal": goal})
    out = {"edge": edge, "skins": skins, "target": target, "pick": None, "pick_safe": None, "pick_cheap": None,
           "equal": None}
    if target:
        cand = [s for s in skins if s.get("goal")]
        if cand:
            safe = max(cand, key=lambda s: s["goal"]["chance"])
            cheap = min(cand, key=lambda s: s["price"])
            out["pick_safe"], out["pick_cheap"] = safe["name"], cheap["name"]
            if edge["known"]:
                evs = [s["goal"]["ev"] for s in cand]
                out["equal"] = max(evs) - min(evs) < 0.005
                best = max(cand, key=lambda s: (round(s["goal"]["ev"], 4), s["goal"]["chance"]))
                out["pick"] = best["name"]
    return out


# ---------- цены скинов по ленте сайта ----------

def feed_prices(drops, recent: int = 20) -> dict[str, dict]:
    """norm(название) → {name, price (медиана последних цен), n}. Цены — оценки самого сайта."""
    by: dict[str, list] = defaultdict(list)
    names: dict[str, str] = {}
    for d in drops:
        if d.item and d.price:
            k = norm(d.item)
            if k:
                by[k].append((d.ts, d.price))
                names[k] = d.item
    out = {}
    for k, v in by.items():
        v.sort()
        last = [p for _, p in v[-recent:]]
        out[k] = {"name": names[k], "price": round(statistics.median(last), 2), "n": len(v)}
    return out


# ---------- хранение ----------

def _num(v, what: str, lo: float = 0.0, hi: float = MAX_PRICE) -> float:
    try:
        x = float(str(v).replace(" ", "").replace("\u00a0", "").replace(",", "."))
    except (TypeError, ValueError):
        raise PlanError(f"{what}: нужно число") from None
    if not (lo < x <= hi) or math.isnan(x):
        raise PlanError(f"{what}: число вне допустимых пределов")
    return x


def clean_inventory(items) -> list[dict]:
    if not isinstance(items, list):
        raise PlanError("инвентарь — список скинов")
    if len(items) > MAX_SKINS:
        raise PlanError(f"в инвентаре не больше {MAX_SKINS} скинов")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("скин — название и цена")
        name = " ".join(str(it.get("name", "")).split())[:120]
        if not name:
            raise PlanError("у скина нет названия")
        price = it.get("price")
        price = None if price in (None, "") else _num(price, f"цена «{name}»")
        out.append({"name": name, "price": price})   # без цены — возьмётся цена по ленте сайта
    return out


def clean_checks(items) -> list[dict]:
    if not isinstance(items, list):
        raise PlanError("проверки — список")
    if len(items) > MAX_CHECKS:
        raise PlanError(f"проверок не больше {MAX_CHECKS}")
    out = []
    for it in items:
        if not isinstance(it, dict):
            raise PlanError("проверка — ставка, предмет и шанс")
        stake = _num(it.get("stake"), "ставка")
        target = _num(it.get("target"), "цена предмета")
        chance = _num(it.get("chance"), "шанс", 0.0, 100.0)
        if target <= stake:
            raise PlanError("предмет должен стоить дороже ставки")
        if chance / 100 > stake / target * 1.5:
            raise PlanError("шанс сайта сильно выше честного: проверьте цифры")
        out.append({"stake": stake, "target": target, "chance": chance})
    return out


def load_all(path: Path = PLAN_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load(site: str, path: Path = PLAN_FILE) -> dict:
    d = load_all(path).get(site) or {}
    try:
        inv = clean_inventory(d.get("inventory") or [])
        chk = clean_checks(d.get("checks") or [])
    except PlanError:
        inv, chk = [], []
    return {"inventory": inv, "checks": chk}


def save(site: str, inventory=None, checks=None, path: Path = PLAN_FILE) -> dict:
    data = load_all(path)
    cur = load(site, path)
    if inventory is not None:
        cur["inventory"] = clean_inventory(inventory)
    if checks is not None:
        cur["checks"] = clean_checks(checks)
    data[site] = cur
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return cur
