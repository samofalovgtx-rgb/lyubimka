"""Вкладка «Шанс»: вся аналитика одного сайта в одном месте.

Собирает то, что программа уже посчитала по этому сайту:
- общий шанс окупить открытие кейса и шанс «хорошего дропа» (в 2, 5, 10 раз дороже кейса);
- все кейсы сайта с шансом и подписью («не стоит открывать», «можно открывать» …);
- шанс апгрейда по множителям: по проверкам пользователя, по формуле сайта или приблизительно.

Сайты не смешиваются. Это расчёт по накопленной ленте: программа ничего не открывает и не ставит.
"""
from __future__ import annotations

from . import plan as planmod
from .odds import TIERS
from .verdict import scale, upgrade_verdict


def case_rows(cases: list[dict]) -> list[dict]:
    """Кейсы сайта: сначала оценённые (по шансу окупить), потом остальные (по числу открытий)."""
    rows = []
    for c in cases:
        rated = c.get("status") == "rated"
        rows.append({
            "name": c["name"], "price": c.get("price"), "n": c.get("n", 0), "status": c.get("status"),
            "profit": c.get("profit") if rated else None, "lo": c.get("profit_lo") if rated else None,
            "hi": c.get("profit_hi") if rated else None,
            "feed_share": c.get("profit"),            # доля в ленте: для витрины это не шанс
            "rtp": c.get("rtp"), "tiers": c.get("tiers") if rated else None,
            "per_open": (c["avg"] - c["price"]) if rated and c.get("avg") is not None and c.get("price") else None,
            "verdict": c.get("verdict"),
        })
    rows.sort(key=lambda r: (r["status"] != "rated", -(r["profit"] or 0), -r["n"], r["name"]))
    return rows


def upgrade_rows(checks: list[dict], model: dict | None) -> dict:
    """Шанс апгрейда на этом сайте при обычных множителях."""
    fn, source = planmod.ratio_fn(checks, model)
    rows = []
    for m in planmod.MULTS:
        fair = min(1.0, 1 / m)
        if fn is None:
            lo, hi = fair * planmod.APPROX_KEEP, fair
            row = {"mult": m, "fair": fair, "chance": (lo + hi) / 2, "lo": lo, "hi": hi, "ev": None, "edge": None,
                   "tries": 2 / (lo + hi), "verdict": upgrade_verdict(lo)}     # подпись — по нижней границе
        else:
            r = fn(m)
            chance = min(1.0, r * fair)
            row = {"mult": m, "fair": fair, "chance": chance, "lo": None, "hi": None, "ev": r, "edge": 1 - r,
                   "tries": (1 / chance) if chance > 0 else None, "verdict": upgrade_verdict(chance, r)}
        rows.append(row)
    out = {"source": source, "rows": rows, "checks": len(checks), "keep_lo": planmod.APPROX_KEEP}
    if source == "site":
        out.update(coef=model["coef"], cap=model["cap"], cap_mult=model["coef"] / model["cap"])
    return out


def site_chance(odds: dict, checks: list[dict], model: dict | None, kinds: dict | None = None) -> dict:
    """odds — to_payload одного сайта; kinds — Store.kinds: сколько каких событий накоплено."""
    kinds = kinds or {}
    rows = case_rows(odds.get("cases", []))
    rated = [r for r in rows if r["status"] == "rated"]
    stamps = [v[k] for v in kinds.values() for k in ("first", "last") if v.get(k)]
    return {
        "currency": odds.get("currency", ""), "min": odds.get("min"), "tiers": [str(m) for m in TIERS],
        "scale": scale(),
        "data": {"cases": (kinds.get("case") or {}).get("n", 0), "upgrades": (kinds.get("upgrade") or {}).get("n", 0),
                 "total": sum(v.get("n", 0) for v in kinds.values()),
                 "first": min(stamps) if stamps else None, "last": max(stamps) if stamps else None},
        "cases": {"overall": odds.get("overall") or {}, "rows": rows, "rated": len(rated),
                  "best": rated[0]["name"] if rated else None},
        "upgrade": upgrade_rows(checks, model),
    }
