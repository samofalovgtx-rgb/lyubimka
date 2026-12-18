"""Подпись под процентом: «не стоит открывать», «рискованно», «можно открывать», «высокий шанс».

Подпись — это короткий пересказ уже посчитанного числа, а не прогноз. Она строится по двум
вещам: как часто открытие (или апгрейд) окупается и сколько в среднем возвращается. Каждое
открытие независимо: подпись не знает «удачного момента» и не обещает выигрыш.

Границы одни и те же для кейсов и апгрейда, чтобы шкалы читались одинаково:
  меньше 25%   — не стоит;
  25–45%       — рискованно: чаще проигрыш, чем выигрыш;
  45–65%       — можно;
  от 65%       — высокий шанс.
Если в среднем возвращается мало (кейс — меньше 85% цены, апгрейд — меньше 90% ставки),
подпись опускается на ступень: частые, но мелкие выигрыши не окупают проигрыши.
"""
from __future__ import annotations

LEVELS = ("no", "risk", "ok", "high")
BOUNDS = (0.25, 0.45, 0.65)          # границы ступеней по шансу
CASE_RTP_MIN = 0.85                  # кейс в среднем возвращает меньше — ступень ниже
UPGRADE_EV_MIN = 0.90                # апгрейд в среднем возвращает меньше — ступень ниже

CASE_LABEL = {"no": "не стоит открывать", "risk": "рискованно", "ok": "можно открывать",
              "high": "высокий шанс — можно открывать"}
UPGRADE_LABEL = {"no": "не стоит кидать", "risk": "рискованно", "ok": "можно кидать",
                 "high": "высокий шанс — можно кидать"}
UNKNOWN_LABEL = "оценки нет"


def level_of(chance: float) -> str:
    for lvl, bound in zip(LEVELS, BOUNDS):
        if chance < bound:
            return lvl
    return LEVELS[-1]


def _down(level: str) -> str:
    return LEVELS[max(0, LEVELS.index(level) - 1)]


def _one_in(p: float) -> str:
    if p <= 0:
        return "почти никогда"
    if p >= 0.95:
        return "почти всегда"
    if p >= 0.3:
        n = int(p * 10 + 0.5)
        return f"{n} {'раза' if 2 <= n <= 4 else 'раз'} из 10"
    return f"1 раз из {int(1 / p + 0.5)}"


def unknown(why: str) -> dict:
    return {"level": None, "label": UNKNOWN_LABEL, "why": why, "lowered": False}


def scale() -> list[dict]:
    """Ступени шкалы для окна: от какого процента какая подпись."""
    lo = (0.0,) + BOUNDS
    hi = BOUNDS + (1.0,)
    return [{"level": lvl, "from": a, "to": b, "case": CASE_LABEL[lvl], "upgrade": UPGRADE_LABEL[lvl]}
            for lvl, a, b in zip(LEVELS, lo, hi)]


def case_verdict(profit: float | None, rtp: float | None = None) -> dict:
    """profit — доля открытий, где дроп не дешевле кейса; rtp — средний дроп / цена кейса."""
    if profit is None:
        return unknown("по ленте шанс не посчитать")
    level = level_of(profit)
    lowered = False
    if rtp is not None and rtp < CASE_RTP_MIN and level != "no":
        level, lowered = _down(level), True
    why = f"окупается {_one_in(profit)}"
    if rtp is not None:
        why += f", в среднем возвращает {rtp:.0%} цены"
    if lowered:
        why += ": мало, поэтому оценка ниже"
    return {"level": level, "label": CASE_LABEL[level], "why": why, "lowered": lowered}


def upgrade_verdict(chance: float | None, ev: float | None = None) -> dict:
    """chance — шанс выиграть апгрейд (для диапазона — нижняя граница); ev — средний возврат к ставке."""
    if chance is None:
        return unknown("шанс неизвестен")
    level = level_of(chance)
    lowered = False
    if ev is not None and ev < UPGRADE_EV_MIN and level != "no":
        level, lowered = _down(level), True
    why = f"выигрыш {_one_in(chance)}"
    if ev is not None:
        why += f", в среднем возвращается {ev:.0%} ставки"
    if lowered:
        why += ": сайт забирает много, поэтому оценка ниже"
    return {"level": level, "label": UPGRADE_LABEL[level], "why": why, "lowered": lowered}
