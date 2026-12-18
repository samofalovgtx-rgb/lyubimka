"""Этап 4: шансы по ленте, проверка «витрины», сверка с заявленными шансами, цены кейсов."""
import json
import math

import httpx

from drop_pulse.caseinfo import case_prices, norm, parse_case_prices, save_dom_prices
from drop_pulse.model import Drop
from drop_pulse.odds import (binom_two_sided, case_stats, opens_needed, overall_filter, site_odds, site_overall,
                             to_payload, upgrade_math, wilson)
from drop_pulse.store import Store


def _drops(case: str, items: list[tuple[str, float, int]], src: str = "t") -> list[Drop]:
    out, k = [], 0
    for item, price, count in items:
        for _ in range(count):
            out.append(Drop(1_700_000_000 + k, src, "case", case, item, price, uid=f"{case}-{k}"))
            k += 1
    return out


def test_wilson_known_values():
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and math.isclose(hi, 0.2775, abs_tol=1e-3)
    lo, hi = wilson(5, 10)
    assert math.isclose(lo, 0.2366, abs_tol=1e-3) and math.isclose(hi, 0.7634, abs_tol=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)


def test_opens_needed():
    assert opens_needed(0.1, 0.5) == 7      # 1 - 0.9^7 = 0.52
    assert opens_needed(0.1, 0.9) == 22     # 1 - 0.9^22 = 0.90
    assert opens_needed(0.01, 0.5) == 69
    assert opens_needed(0, 0.5) is None and opens_needed(1, 0.9) == 1


def test_binom_two_sided():
    assert math.isclose(binom_two_sided(5, 10, 0.5), 1.0)
    assert math.isclose(binom_two_sided(0, 10, 0.5), 2 * 0.5 ** 10)
    assert binom_two_sided(0, 1000, 0.05) < 1e-10
    assert binom_two_sided(50, 1000, 0.05) > 0.9


def test_showcase_feed_is_not_called_odds():
    # кейс за 100: в ленте почти только дорогое — так сайт работал бы в убыток
    drops = _drops("Showcase", [("Knife", 900, 20), ("AK", 150, 70), ("P250", 10, 10)])
    [s] = case_stats(drops, prices={"Showcase": 100})
    assert s.filtered is True and s.enough
    assert any("дешевле цены кейса только 10%" in r for r in s.reasons)
    assert any("в убыток" in r for r in s.reasons)
    assert all(i.n50 is None for i in s.items)  # «открытий для 50%» не считаем — это не шансы


def test_full_feed_gives_estimates():
    drops = _drops("Full", [("Knife", 2000, 2), ("AK", 120, 18), ("P250", 20, 80)])
    [s] = case_stats(drops, prices={"Full": 100})
    assert s.filtered is False and math.isclose(s.cheap_share, 0.8)
    knife = next(i for i in s.items if i.item == "Knife")
    assert math.isclose(knife.share, 0.02) and knife.n50 == opens_needed(0.02, 0.5) == 35
    assert knife.lo < 0.02 < knife.hi
    assert overall_filter([s]) == (0, 1)


def test_unknown_price_and_little_data():
    [s] = case_stats(_drops("NoPrice", [("AK", 50, 40)]))
    assert s.filtered is None and "цена кейса неизвестна" in s.reasons[0]
    [s] = case_stats(_drops("Few", [("AK", 50, 5)]), prices={"Few": 100})
    assert s.enough is False and s.filtered is None
    assert overall_filter([s]) == (0, 0)


def test_price_matched_by_normalized_name():
    [s] = case_stats(_drops("Revolution Case", [("AK", 50, 40)]), prices={"revolution-case": 100})
    assert s.price == 100
    assert norm("Revolution Case") == norm("REVOLUTION-CASE") == "revolutioncase"
    assert norm("Кейс «Чаки»") == "кейсчаки"


def test_declared_odds_check_with_bonferroni():
    # заявлено: нож 10%, AK 90%. В ленте нож 1 из 200 — явно реже заявленного.
    drops = _drops("Declared", [("Knife", 1000, 1), ("AK", 50, 199)])
    cfg = {"Declared": {"price": 100, "odds": {"Knife": 10, "AK": {"chance": 90, "price": 50}}}}
    [s] = case_stats(drops, cfg)
    knife = next(i for i in s.items if i.item == "Knife")
    ak = next(i for i in s.items if i.item == "AK")
    assert knife.declared == 0.10 and knife.verdict == "реже заявленного" and knife.p_value < 0.025
    assert ak.verdict == "чаще заявленного"
    assert math.isclose(s.declared_rtp, (0.1 * 1000 + 0.9 * 50) / 100)


def test_declared_item_never_seen_and_little_data():
    drops = _drops("D2", [("AK", 50, 40)])
    [s] = case_stats(drops, {"D2": {"price": 60, "odds": {"Dragon Lore": 0.5, "AK": 99.5}}})
    dl = next(i for i in s.items if i.item == "Dragon Lore")
    assert dl.count == 0 and dl.verdict == "мало данных"  # 40 открытий × 0.5% — мало для вывода


def test_parse_case_prices_takes_current_price():
    html = ("<a data-title='MOLODOY' class='x' href='/case/molodoy'><s><span class='__currency'>799</span></s>"
            "<span class='__currency'> 599 </span></a>"
            "<a data-title='Free &amp; Easy' href='/case/free'><b>бесплатно</b></a>"
            "<a data-title='Big' href='/case/big'><span class='__currency'>1 499.50</span></a>")
    got = parse_case_prices(html, r"<a data-title='(?P<title>[^']*)'[^>]*href='/case/[^']+'(?P<body>.*?)</a>",
                            r"<span class='__currency'>\s*(?P<price>[\d\s.,]+)\s*</span>")
    assert got == {"MOLODOY": 599.0, "Big": 1499.5}


def test_case_prices_cache_dom_and_yaml(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, text="<div data-t='A'><i>100</i></div><div data-t='B'><i>200</i></div>")

    cfg = {"name": "pr", "case_prices": {"url": "https://example.test/", "card": r"<div data-t='(?P<title>\w+)'>(?P<body>.*?)</div>",
                                         "price": r"<i>(?P<price>\d+)</i>"},
           "cases": {"B": {"price": 250}}}
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert case_prices(cfg, client=client) == {"A": 100.0, "B": 250.0}  # yaml главнее страницы
    assert case_prices(cfg, client=client) == {"A": 100.0, "B": 250.0}
    assert len(calls) == 1  # второй раз — из кэша data/pr.cases.json
    saved = save_dom_prices(cfg, [{"name": "Chroma Case", "slug": "chroma", "alt": None, "price": "99,90 ₽"},
                                  {"name": "Free", "slug": "free", "price": None}])
    assert saved == {"Chroma Case": 99.9, "chroma": 99.9}
    assert case_prices(cfg, client=client)["Chroma Case"] == 99.9


def test_site_odds_and_payload(tmp_path):
    db = tmp_path / "s.db"
    st = Store(db)
    st.add_drops(_drops("Showcase", [("Knife", 900, 20), ("AK", 150, 70), ("P250", 10, 10)], src="site"))
    st.add_drops([Drop(1, "site", "upgrade", None, "AWP", 10, uid="u1")])  # не кейс — не считается
    st.close()
    cfg = {"name": "site", "currency": "₽", "cases": {"Showcase": {"price": 100}}}
    stats, drops = site_odds(cfg, db)
    assert len(drops) == 100 and stats[0].filtered is True
    payload = to_payload(cfg, stats, drops)
    json.dumps(payload)  # уходит в страницу как JSON
    c = payload["cases"][0]
    assert payload["bad"] == 1 and payload["checked"] == 1 and payload["total"] == 100
    assert c["key"] == "showcase" and c["filtered"] is True and c["items"][0]["item"] == "AK"


def test_console_views_say_share_not_odds_for_showcase():
    from rich.console import Console

    from drop_pulse.odds_view import render_case, render_summary
    show = case_stats(_drops("Showcase", [("Knife", 900, 20), ("AK", 150, 70), ("P250", 10, 10)]),
                      prices={"Showcase": 100})
    full = case_stats(_drops("Full", [("Knife", 2000, 2), ("AK", 120, 18), ("P250", 20, 80)]), prices={"Full": 100})
    con = Console(record=True, width=160)
    render_summary(con, "t", show + full, "₽")
    render_case(con, show[0], "₽")
    render_case(con, full[0], "₽")
    out = con.export_text()
    assert "витрина" in out and "похожа на полную" in out and "1 из 2 проверенных" in out
    assert "Это не шансы" in out and "доля в ленте" in out
    assert "шанс (оценка)" in out and "открытий для 50%" in out


def test_profit_share_is_drops_not_cheaper_than_case():
    drops = _drops("Full", [("Knife", 2000, 2), ("AK", 120, 18), ("P250", 20, 80)])
    [s] = case_stats(drops, prices={"Full": 100})
    assert math.isclose(s.profit, 0.2)            # Knife + AK дороже 100 ₽
    assert s.profit_lo < 0.2 < s.profit_hi
    [u] = case_stats(drops, prices={})
    assert u.profit is None                       # без цены кейса шанс окупить не считается


def test_upgrade_math():
    u = upgrade_math(500, 1500, 31)
    assert math.isclose(u["fair"], 1 / 3) and math.isclose(u["chance"], 0.31)
    assert math.isclose(u["ev"], 0.93) and math.isclose(u["loss"], 35)
    assert math.isclose(u["edge"], 0.07) and u["n50"] == opens_needed(0.31, 0.5) == 2
    assert math.isclose(u["tries_per_win"], 1 / 0.31)
    bare = upgrade_math(100, 50)                  # предмет дешевле ставки: честный шанс 100%
    assert bare["fair"] == 1 and bare["ev"] is None
    for bad in ((0, 10), (10, 0), (-1, 5)):
        try:
            upgrade_math(*bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_site_overall_uses_only_full_feed_cases_of_one_site():
    full = _drops("Full", [("Knife", 2000, 2), ("AK", 120, 18), ("P250", 20, 80)])      # окупается 20%
    full2 = _drops("Second", [("M4", 400, 30), ("Glock", 50, 70)])                      # окупается 30%
    show = _drops("Show", [("Dragon", 9000, 40)])                                       # витрина: одни выигрыши
    small = _drops("Small", [("Deagle", 500, 5)])                                       # мало данных
    stats = case_stats(full + full2 + show + small, prices={"Full": 100, "Second": 200, "Show": 500, "Small": 100})
    ov = site_overall(stats)
    assert ov["cases_total"] == 4 and ov["cases_used"] == 2
    assert ov["showcase"] == 1 and ov["little"] == 1 and ov["no_price"] == 0
    assert math.isclose(ov["profit"], (20 + 30) / 200)               # витрина и «мало данных» не входят
    assert ov["profit_lo"] < ov["profit"] < ov["profit_hi"]
    spent = 100 * 100 + 100 * 200
    got = 2 * 2000 + 18 * 120 + 80 * 20 + 30 * 400 + 70 * 50
    assert math.isclose(ov["rtp"], got / spent) and math.isclose(ov["avg_price"], spent / 200)
    assert ov["opens_used"] == 200 and ov["opens_total"] == 245
    only_show = site_overall(case_stats(show, prices={"Show": 500}))
    assert only_show["profit"] is None and only_show["showcase"] == 1
    assert site_overall([])["profit"] is None
