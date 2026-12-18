"""Живой шанс: что лента показывает прямо сейчас.

Считается только по событиям ленты за последние минуты:
- какая доля открытий кейсов окупилась (дроп не дешевле кейса);
- как часто выпадало в 2, 5 и 10 раз дороже кейса;
- сколько удачных апгрейдов прошло в ленте.

Свежие события весят больше: вес события уменьшается вдвое каждые HALF_LIFE секунд. Поэтому число
меняется каждую секунду — и когда приходит новый дроп, и когда старые уходят в прошлое.

Это не прогноз. Лента показывает, что уже выпало другим; исход следующего открытия от неё не зависит.
Неудачные апгрейды в ленту не попадают, поэтому шанс апгрейда по ленте измерить нельзя: по ней видно
только, сколько апгрейдов зашло.
"""
from __future__ import annotations

import time
from collections import deque

from .caseinfo import norm
from .odds import TIERS, wilson
from .verdict import case_verdict, unknown

WINDOW = 900.0       # столько секунд событие остаётся в расчёте
HALF_LIFE = 180.0    # вес события уменьшается вдвое каждые 3 минуты
MIN_EFF = 10.0       # «весомых» открытий меньше — оценки нет: слишком мало ленты
TREND_BACK = 30.0    # с чем сравнивается «сейчас»: расчёт полминуты назад
BEST_AGE = 180.0     # «что сейчас летит»: лучшие дропы за последние 3 минуты


class LiveBook:
    """Последние события ленты одного сайта (в памяти программы, в файл не пишется)."""

    def __init__(self, window: float = WINDOW, half_life: float = HALF_LIFE):
        self.window = window
        self.half_life = half_life
        self.opens: deque[tuple[float, str, str, str | None, float | None]] = deque()  # ts, ключ кейса, предмет, кейс, цена
        self.ups: deque[float] = deque()
        self.seen = 0

    def add(self, ts: float, kind: str, item: str, price: float | None, case: str | None) -> None:
        self.seen += 1
        if kind == "case":
            self.opens.append((ts, norm(case), item, case, price))
        elif kind == "upgrade":
            self.ups.append(ts)

    def _prune(self, now: float) -> None:
        edge = now - self.window
        while self.opens and self.opens[0][0] < edge:
            self.opens.popleft()
        while self.ups and self.ups[0] < edge:
            self.ups.popleft()

    def _weigh(self, at: float, prices: dict[str, float], skip: frozenset[str] | set[str]) -> dict:
        w_sum = w_sq = hit = got = 0.0
        tiers = {m: 0.0 for m in TIERS}
        n = k = unpriced = showcase = 0
        for ts, key, _item, _case, price in self.opens:
            if ts > at:
                continue
            cp = prices.get(key)
            if price is None or not cp:
                unpriced += 1
                continue
            if key in skip:
                showcase += 1
                continue
            mult = price / cp
            w = 0.5 ** ((at - ts) / self.half_life)
            w_sum += w
            w_sq += w * w
            got += w * mult
            n += 1
            if mult >= 1:
                hit += w
                k += 1
            for m in TIERS:
                if mult >= m:
                    tiers[m] += w
        eff = (w_sum * w_sum / w_sq) if w_sq else 0.0
        return {"w": w_sum, "eff": eff, "hit": hit, "got": got, "tiers": tiers, "n": n, "k": k,
                "unpriced": unpriced, "showcase": showcase}

    def snapshot(self, now: float | None = None, prices: dict[str, float] | None = None,
                 skip: frozenset[str] | set[str] = frozenset(), min_eff: float = MIN_EFF) -> dict:
        """prices — цена кейса по ключу norm(название); skip — кейсы, лента которых похожа на витрину."""
        now = time.time() if now is None else now
        prices = prices or {}
        self._prune(now)
        cur = self._weigh(now, prices, skip)
        out = {
            "chance": None, "lo": None, "hi": None, "eff": round(cur["eff"], 1),
            "opens": cur["n"], "wins": cur["k"], "unpriced": cur["unpriced"], "showcase": cur["showcase"],
            "tiers": None, "rtp": None, "trend": None,
            "tempo": sum(1 for o in self.opens if o[0] > now - 60),
            "ups_1m": sum(1 for t in self.ups if t > now - 60),
            "ups_5m": sum(1 for t in self.ups if t > now - 300),
            "last_age": None, "best": [], "window_s": self.window, "half_life_s": self.half_life,
            "min_eff": min_eff, "reason": None,
        }
        stamps = [self.opens[-1][0]] if self.opens else []
        if self.ups:
            stamps.append(self.ups[-1])
        if stamps:
            out["last_age"] = round(max(0.0, now - max(stamps)), 1)
        best = []
        for ts, key, item, case, price in self.opens:
            cp = prices.get(key)
            if ts >= now - BEST_AGE and price is not None and cp and key not in skip and price / cp >= 2:
                best.append({"item": item, "case": case, "price": price, "mult": round(price / cp, 2),
                             "age": round(now - ts)})
        out["best"] = sorted(best, key=lambda b: -b["mult"])[:3]
        if cur["eff"] >= min_eff and cur["w"] > 0:
            p = cur["hit"] / cur["w"]
            n_eff = max(1, round(cur["eff"]))
            lo, hi = wilson(min(n_eff, round(p * n_eff)), n_eff)
            out.update(chance=round(p, 5), lo=round(lo, 5), hi=round(hi, 5), rtp=round(cur["got"] / cur["w"], 4),
                       tiers={str(m): round(v / cur["w"], 5) for m, v in cur["tiers"].items()})
            was = self._weigh(now - TREND_BACK, prices, skip)
            if was["eff"] >= min_eff and was["w"] > 0:
                out["trend"] = round(p - was["hit"] / was["w"], 5)
            out["verdict"] = case_verdict(p)
            return out
        if not self.opens:
            out["reason"] = "нет открытий"
            why = "в ленте сейчас нет открытий кейсов"
        elif not cur["n"] and cur["showcase"]:
            out["reason"] = "витрина"
            why = "лента этих кейсов похожа на витрину: в ней почти одни удачные дропы"
        elif not cur["n"]:
            out["reason"] = "нет цен"
            why = "программа ещё не знает цены кейсов этого сайта"
        else:
            out["reason"] = "мало"
            why = f"мало открытий в ленте за последние минуты: {cur['n']}"
        out["verdict"] = unknown(why)
        return out
