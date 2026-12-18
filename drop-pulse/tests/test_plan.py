"""Подбор: рейтинг кейсов, комиссия апгрейда по проверкам, выбор скина, цены по ленте, хранение."""
import math

import pytest

from drop_pulse import plan
from drop_pulse.model import Drop
from drop_pulse.odds import case_stats, to_payload


def _drops(case, items):
    out, k = [], 0
    for item, price, count in items:
        for _ in range(count):
            out.append(Drop(1_700_000_000 + k, "t", "case", case, item, price, uid=f"{case}-{k}"))
            k += 1
    return out


def _cases(*groups, prices):
    drops = [d for g in groups for d in g]
    stats = case_stats(drops, prices=prices)
    return to_payload({"name": "t"}, stats, drops)["cases"]


def test_rank_cases_only_full_feed_and_budget():
    a = _drops("A", [("Knife", 150, 40), ("P250", 20, 60)])      # окупается 40%
    b = _drops("B", [("AK", 400, 25), ("Glock", 50, 75)])        # окупается 25%
    show = _drops("Show", [("Dragon", 9000, 50)])                 # витрина
    cases = _cases(a, b, show, prices={"A": 100, "B": 300, "Show": 500})
    r = plan.rank_cases(cases)
    assert [x["name"] for x in r["rows"]] == ["A", "B"] and r["best"] == "A"
    assert r["showcase"] == 1 and r["sure"] is True and r["p_value"] < 0.05
    assert math.isclose(r["rows"][0]["profit"], 0.4) and math.isclose(r["rows"][0]["per_open"], -28)
    cheap = plan.rank_cases(cases, budget=150)
    assert [x["name"] for x in cheap["rows"]] == ["A"] and cheap["over_budget"] == 1
    close = _drops("C", [("Knife", 150, 39), ("P250", 20, 61)])
    r2 = plan.rank_cases(_cases(a, close, prices={"A": 100, "C": 100}))
    assert r2["sure"] is False                                     # отрыв в пределах погрешности
    assert plan.rank_cases([])["best"] is None


def test_ratio_interpolates_between_checks():
    checks = [{"stake": 100, "target": 200, "chance": 47.5},     # x2: сайт оставляет 95% честного шанса
              {"stake": 100, "target": 1000, "chance": 9.0}]     # x10: 90%
    assert math.isclose(plan.ratio_at(checks, 2), 0.95)
    assert math.isclose(plan.ratio_at(checks, 10), 0.90)
    mid = plan.ratio_at(checks, math.sqrt(20))                   # середина по log m
    assert math.isclose(mid, 0.925, abs_tol=1e-9)
    assert math.isclose(plan.ratio_at(checks, 1.5), 0.95) and math.isclose(plan.ratio_at(checks, 50), 0.90)
    e = plan.edge_summary(checks)
    assert e["known"] and not e["flat"] and e["best_mult"] == 1.5 and math.isclose(e["min_edge"], 0.05)
    assert plan.ratio_at([], 2) is None and plan.edge_summary([])["known"] is False


def test_upgrade_plan_flat_edge_and_goal():
    checks = [{"stake": 500, "target": 1500, "chance": 31}]      # 93% честного шанса при любом множителе
    inv = [{"name": "A", "price": 1000}, {"name": "B", "price": 300}, {"name": "C", "price": 6000}, {"name": "D", "price": None}]
    up = plan.upgrade_plan(inv, checks, target=5000)
    assert up["edge"]["flat"] and math.isclose(up["edge"]["min_edge"], 0.07)
    a = next(s for s in up["skins"] if s["name"] == "A")
    assert math.isclose(a["goal"]["chance"], 0.93 * 1000 / 5000) and math.isclose(a["goal"]["loss"], 70)
    c = next(s for s in up["skins"] if s["name"] == "C")
    assert c["goal"] is None                                       # дороже цели — апгрейд не нужен
    assert up["equal"] is True and up["pick_safe"] == "A" and up["pick_cheap"] == "B"
    # без проверок — только честный шанс, без рекомендации
    bare = plan.upgrade_plan(inv, [], target=5000)
    assert bare["pick"] is None and math.isclose(bare["skins"][0]["goal"]["chance"], 0.2)


def test_upgrade_plan_prefers_cheapest_edge_band():
    checks = [{"stake": 100, "target": 200, "chance": 47.5}, {"stake": 100, "target": 1000, "chance": 9.0}]
    inv = [{"name": "Small", "price": 500}, {"name": "Big", "price": 2500}]
    up = plan.upgrade_plan(inv, checks, target=5000)
    assert up["pick"] == "Big" and up["equal"] is False            # x2 у сайта выгоднее, чем x10


def test_feed_prices_median_of_recent():
    ds = [Drop(i, "t", "case", "A", "AK-47 | Redline", p, uid=str(i)) for i, p in enumerate([100, 900, 110, 120])]
    fp = plan.feed_prices(ds, recent=3)
    assert fp["ak47redline"]["price"] == 120 and fp["ak47redline"]["n"] == 4


def test_clean_and_store(tmp_path):
    f = tmp_path / "plan.json"
    with pytest.raises(plan.PlanError):
        plan.clean_checks([{"stake": 100, "target": 50, "chance": 50}])
    with pytest.raises(plan.PlanError):
        plan.clean_checks([{"stake": 100, "target": 200, "chance": 90}])   # выше честного — опечатка
    with pytest.raises(plan.PlanError):
        plan.clean_inventory([{"name": "", "price": 1}])
    with pytest.raises(plan.PlanError):
        plan.clean_inventory([{"name": "x", "price": "abc"}])
    saved = plan.save("casebattle", inventory=[{"name": "  AK  |  Redline ", "price": "1 250,5"}],
                      checks=[{"stake": "500", "target": 1500, "chance": "31"}], path=f)
    assert saved["inventory"][0] == {"name": "AK | Redline", "price": 1250.5}
    plan.save("caser", inventory=[{"name": "M4", "price": 10}], path=f)
    assert plan.load("casebattle", f)["checks"][0]["chance"] == 31
    assert plan.load("caser", f)["inventory"][0]["name"] == "M4" and plan.load("caser", f)["checks"] == []
    assert plan.load("nope", f) == {"inventory": [], "checks": []}


def test_site_formula_case_battle():
    # case-battle: шанс = 1,03 × ставка / цена, не больше 75% (из кода страницы апгрейда)
    model = plan.site_model({"upgrade": {"coef": 1.03, "max_chance": 75}})
    assert model["coef"] == 1.03 and model["cap"] == 0.75
    assert plan.site_model({}) is None and plan.site_model({"upgrade": {"coef": 7}}) is None
    e = plan.chance_estimate(500, 1500, [], model)
    assert e["kind"] == "site" and math.isclose(e["chance"], 1.03 / 3) and not e["capped"]
    e = plan.chance_estimate(1000, 1200, [], model)                 # x1,2: по формуле 85,8%, сайт даёт 75%
    assert e["capped"] and math.isclose(e["chance"], 0.75)
    edge = plan.edge_summary([], model)
    assert edge["known"] and edge["source"] == "site" and edge["flat"] and math.isclose(edge["min_edge"], -0.03)
    assert math.isclose(edge["cap_mult"], 1.03 / 0.75)
    # проверки пользователя главнее формулы
    e = plan.chance_estimate(500, 1500, [{"stake": 500, "target": 1500, "chance": 30}], model)
    assert e["kind"] == "checks" and math.isclose(e["chance"], 0.30)


def test_approx_chance_without_checks():
    e = plan.chance_estimate(500, 1000, [], None)
    assert e["kind"] == "approx" and math.isclose(e["hi"], 0.5) and math.isclose(e["lo"], 0.5 * plan.APPROX_KEEP)
    assert e["lo"] < e["chance"] < e["hi"]
    up = plan.upgrade_plan([{"name": "A", "price": 1000}], [], target=4000)
    g = up["skins"][0]["goal"]
    assert math.isclose(g["chance"], 0.25) and math.isclose(g["lo"], 0.25 * plan.APPROX_KEEP) and g["ev"] is None


def test_upgrade_plan_with_site_formula_avoids_cap():
    model = plan.site_model({"upgrade": {"coef": 1.03, "max_chance": 75}})
    inv = [{"name": "Близко", "price": 4500}, {"name": "Средний", "price": 2000}, {"name": "Дешёвый", "price": 500}]
    up = plan.upgrade_plan(inv, [], target=5000, model=model)
    close = next(s for s in up["skins"] if s["name"] == "Близко")
    assert math.isclose(close["goal"]["chance"], 0.75)               # упирается в предел
    assert up["pick_safe"] == "Близко" and up["pick"] == "Средний"   # самый высокий шанс без потерь на пределе
    mid = next(s for s in up["skins"] if s["name"] == "Средний")
    assert math.isclose(mid["goal"]["chance"], 1.03 * 2000 / 5000) and math.isclose(mid["goal"]["ev"], 1.03)
