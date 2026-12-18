"""Составы кейсов: разбор страниц, обход с паузой и кэшем, рейтинг «Выгода»."""
import asyncio
import json
import time

import httpx
import pytest

from drop_pulse import contents as C
from drop_pulse.config import site_from_dict

UNIT = r'<div class="unit (?P<rarity>[\w-]+)"\s+data-price="(?P<price>[\d.]+)"[^>]*>.*?alt="(?P<name>[^"]*)"'
LINK = r"<a data-title='(?P<title>[^']*)'[^>]*href='(?P<href>/case/[^']+)'"


def _page(items):
    units = "".join(f'<div class="unit {r}" data-price="{p}" data-order="0"> <img src="x.png" alt="{n}"> '
                    f'<span class="__currency">{p}</span></div>' for n, p, r in items)
    # последние выигрыши с никами на странице есть, но в состав не попадают
    return f'<h1 class="page-title">&laquo;Кейс&raquo;</h1>{units}<div class="live"><a href="/user/1">Nick</a></div>'


HOME = ("<a data-title='Дешёвый' class='c' href='/case/cheap'>x</a>"
        "<a data-title='Ровный' class='c' href='/case/flat'>x</a>"
        "<a data-title='Сломанный' class='c' href='/case/broken'>x</a>"
        "<a data-title='Ровный' class='c' href='/case/flat'>дубль</a>")
PAGES = {
    "/case/cheap": _page([("AWP | Dragon Lore", "90000", "covert"), ("P250 | Sand Dune", "3.5", "consumer"),
                          ("AK-47 | Redline", "800", "classified")]),
    "/case/flat": _page([("M4A4 | Howl", "700", "covert"), ("USP-S | Cortex", "450", "restricted"),
                         ("Glock-18 | Fade", "520", "classified")]),
}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "cb.cases.json").write_text(json.dumps(
        {"fetched": time.time(), "prices": {"Дешёвый": 500, "Ровный": 500}}), encoding="utf-8")
    return site_from_dict({
        "name": "cb", "source": {"type": "ws", "url": "wss://example.invalid/"},
        "parse": {"frame": "json", "rules": []},
        "case_prices": {"url": "https://cb.example/", "card": "x(?P<title>y)(?P<body>z)", "price": "(?P<price>1)"},
        "case_contents": {"list_url": "https://cb.example/", "link": LINK, "unit": UNIT, "delay_s": 0, "cache_hours": 12},
    })


def test_parse_page():
    items = C.parse_units(PAGES["/case/cheap"], UNIT)
    assert [i["name"] for i in items] == ["AWP | Dragon Lore", "P250 | Sand Dune", "AK-47 | Redline"]
    assert items[1] == {"name": "P250 | Sand Dune", "price": 3.5, "rarity": "consumer", "chance": None}
    links = C.parse_links(HOME, LINK, "https://cb.example/")
    assert links == [("Дешёвый", "https://cb.example/case/cheap"), ("Ровный", "https://cb.example/case/flat"),
                     ("Сломанный", "https://cb.example/case/broken")]


def test_case_value_without_and_with_chances():
    items = C.clean_items([{"name": "a", "price": 50}, {"name": "b", "price": 100}, {"name": "c", "price": 400}])
    v = C.case_value(items, 100)
    assert v["floor"] == 0.5 and v["top_x"] == 4 and v["above"] == 2 and not v["chances"] and v["ev"] is None
    with_ch = [{**it, "chance": ch} for it, ch in zip(items, (0.9, 0.09, 0.01))]
    v = C.case_value(with_ch, 100)
    assert v["chances"] and v["ev"] == pytest.approx((45 + 9 + 4) / 100) and v["profit"] == pytest.approx(0.10)
    # шансы, которые не сходятся в 100%, — не шансы
    assert not C.case_value([{**it, "chance": 0.1} for it in items], 100)["chances"]
    assert C.case_value(items, None)["floor"] is None


def test_clean_and_save(cfg):
    assert not C.save_case(cfg, "Один", [{"name": "x", "price": 1}])           # из одного предмета — не состав
    assert C.save_case(cfg, "«Кейс»", [{"name": " AK &amp; co ", "price": "1 200,50"}, {"name": "", "price": 5},
                                      {"name": "B", "price": "-3"}, {"name": "C", "price": "10", "chance": "2,5%"}])
    got = C.load(cfg)["cases"]["Кейс"]["items"]
    assert got == [{"name": "AK & co", "price": 1200.5, "rarity": None, "chance": None},
                   {"name": "C", "price": 10.0, "rarity": None, "chance": 0.025}]


def test_value_table_sorts_budget_and_feed(cfg):
    C.save_case(cfg, "Дешёвый", C.parse_units(PAGES["/case/cheap"], UNIT))
    C.save_case(cfg, "Ровный", C.parse_units(PAGES["/case/flat"], UNIT))
    C.save_case(cfg, "Без цены", [{"name": "a", "price": 1}, {"name": "b", "price": 2}])
    t = C.value_table(cfg, feed={"ровный": {"profit": 0.4, "n": 80, "filtered": False}})
    assert [r["name"] for r in t["rows"]] == ["Ровный", "Дешёвый"]          # худший дроп 450 против 3,5
    assert t["best"] == "Ровный" and t["no_price"] == ["Без цены"] and t["total"] == 3
    top = t["rows"][0]
    assert top["floor"] == pytest.approx(0.9) and top["above"] == 2 and top["top_item"] == "M4A4 | Howl"
    assert top["feed"] == {"profit": 0.4, "n": 80, "filtered": False} and "_items" not in top
    assert [r["name"] for r in C.value_table(cfg, sort="top")["rows"]] == ["Дешёвый", "Ровный"]
    assert C.value_table(cfg, sort="ev")["sort"] == "floor"                 # шансов нет — сортировка по худшему дропу
    t = C.value_table(cfg, budget=100)
    assert t["rows"] == [] and t["over_budget"] == 2
    d = C.case_detail(cfg, "дешёвый")
    assert d["name"] == "Дешёвый" and d["items"][0]["name"] == "AWP | Dragon Lore" and d["items"][0]["x"] == 180
    assert C.case_detail(cfg, "нет такого") is None


def test_declared_chances_from_yaml(cfg):
    cfg["cases"] = {"Ровный": {"odds": {"M4A4 | Howl": 10, "USP-S | Cortex": 60, "Glock-18 | Fade": 30}}}
    C.save_case(cfg, "Ровный", C.parse_units(PAGES["/case/flat"], UNIT))
    r = C.value_table(cfg, sort="ev")
    assert r["sort"] == "ev" and r["with_odds"] == 1 and r["best_ev"] == "Ровный"
    assert r["rows"][0]["ev"] == pytest.approx((70 + 270 + 156) / 500) and r["rows"][0]["profit"] == pytest.approx(0.4)


def _transport(calls, status=None):
    def handler(req: httpx.Request):
        calls.append(req.url.path)
        if req.url.path == "/":
            return httpx.Response(200, text=HOME)
        if status and req.url.path == "/case/flat":
            return httpx.Response(status, text="slow down")
        if req.url.path in PAGES:
            return httpx.Response(200, text=PAGES[req.url.path])
        return httpx.Response(404, text="нет")
    return httpx.MockTransport(handler)


def test_crawler_reads_pages_once_and_skips_fresh(cfg, monkeypatch):
    monkeypatch.setattr(C, "MIN_DELAY", 0)

    async def go(calls, force=False):
        cr = C.Crawler(cfg, transport=_transport(calls))
        assert cr.available and cr.start(force) and not cr.start(force)    # второй обход поверх первого не запускается
        await cr._task
        return cr

    calls = []
    cr = asyncio.run(go(calls))
    assert calls == ["/", "/case/cheap", "/case/flat", "/case/broken"]   # дубль ссылки не читается
    assert cr.state()["done"] == 3 and cr.state()["failed"] == 1 and not cr.running
    saved = C.load(cfg)["cases"]
    assert set(saved) == {"Дешёвый", "Ровный"} and saved["Ровный"]["source"] == "page"
    assert "Nick" not in json.dumps(saved, ensure_ascii=False)
    calls = []
    asyncio.run(go(calls))
    assert calls == ["/", "/case/broken"]                                 # свежие составы не перечитываются
    calls = []
    asyncio.run(go(calls, force=True))
    assert len(calls) == 4


def test_crawler_stops_on_rate_limit(cfg, monkeypatch):
    monkeypatch.setattr(C, "MIN_DELAY", 0)
    calls = []

    async def go():
        cr = C.Crawler(cfg, transport=_transport(calls, status=429))
        cr.start()
        await cr._task
        return cr

    cr = asyncio.run(go())
    assert calls == ["/", "/case/cheap", "/case/flat"] and "429" in cr.message and not cr.running


def test_min_delay_is_enforced(cfg):
    assert C.MIN_DELAY >= 2 and cfg["case_contents"]["delay_s"] == 0      # 0 в yaml не ускоряет обход
