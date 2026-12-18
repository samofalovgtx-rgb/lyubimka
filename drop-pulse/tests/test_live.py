"""Живой шанс: только лента, последние минуты, свежие события весят больше."""
import pytest

from drop_pulse.livechance import HALF_LIFE, WINDOW, LiveBook

PRICES = {"alpha": 100.0, "beta": 50.0}


def _book(events, now=10_000.0):
    b = LiveBook()
    for age, case, price in events:
        b.add(now - age, "case", "AK-47 | Redline", price, case)
    return b


def test_no_feed_no_number():
    snap = LiveBook().snapshot(now=1000.0, prices=PRICES)
    assert snap["chance"] is None and snap["reason"] == "нет открытий"
    assert snap["verdict"]["level"] is None and snap["verdict"]["label"] == "оценки нет"


def test_too_little_feed_gives_no_number():
    snap = _book([(5, "Alpha", 150), (9, "Alpha", 20), (14, "Alpha", 30)]).snapshot(now=10_000.0, prices=PRICES)
    assert snap["chance"] is None and snap["reason"] == "мало" and snap["opens"] == 3


def test_share_of_paid_back_openings():
    # 40 открытий подряд с шагом 2 с: каждое четвёртое окупилось
    ev = [(i * 2, "Alpha", 300 if i % 4 == 0 else 10) for i in range(40)]
    snap = _book(ev).snapshot(now=10_000.0, prices=PRICES)
    assert snap["opens"] == 40 and snap["wins"] == 10
    assert 0.2 < snap["chance"] < 0.3 and snap["lo"] < snap["chance"] < snap["hi"]
    assert snap["verdict"]["level"] in ("no", "risk") and snap["verdict"]["label"]
    assert snap["tiers"]["2"] == pytest.approx(snap["chance"], abs=1e-6)     # 300 при цене 100 — это и ×2
    assert snap["tiers"]["5"] == 0 and snap["tempo"] == 30                   # за последнюю минуту — 30 открытий


def test_fresh_drops_weigh_more():
    """Хорошие скины летят сейчас — число выше, чем когда те же дропы были десять минут назад."""
    good_now = [(i, "Alpha", 500) for i in range(12)] + [(400 + i, "Alpha", 5) for i in range(12)]
    good_before = [(i, "Alpha", 5) for i in range(12)] + [(400 + i, "Alpha", 500) for i in range(12)]
    a = _book(good_now).snapshot(now=10_000.0, prices=PRICES)
    b = _book(good_before).snapshot(now=10_000.0, prices=PRICES)
    assert a["chance"] > 0.7 > 0.3 > b["chance"]
    assert a["opens"] == b["opens"] == 24 and a["wins"] == b["wins"] == 12   # простая доля у обоих одна и та же


def test_number_moves_every_second_without_new_drops():
    ev = [(i, "Alpha", 500) for i in range(15)] + [(200 + i, "Alpha", 5) for i in range(15)]
    b = _book(ev)
    first = b.snapshot(now=10_000.0, prices=PRICES)["chance"]
    later = b.snapshot(now=10_001.0, prices=PRICES)["chance"]
    assert first == pytest.approx(later, abs=1e-9)          # все веса убывают одинаково: доля та же…
    b.add(10_001.0, "case", "P250 | Sand Dune", 1.0, "Alpha")
    assert b.snapshot(now=10_001.5, prices=PRICES)["chance"] < first   # …а новый дроп сразу её двигает


def test_trend_compares_with_half_a_minute_ago():
    ev = [(i, "Alpha", 500) for i in range(20)] + [(60 + i * 3, "Alpha", 5) for i in range(40)]
    snap = _book(ev).snapshot(now=10_000.0, prices=PRICES)
    assert snap["trend"] is not None and snap["trend"] > 0.1     # полминуты назад хороших дропов ещё не было


def test_unpriced_and_showcase_are_left_out():
    ev = [(i, "Gamma", 500) for i in range(20)] + [(i, "Beta", 500) for i in range(20)]
    b = _book(ev)
    snap = b.snapshot(now=10_000.0, prices=PRICES, skip={"beta"})
    assert snap["chance"] is None and snap["reason"] == "витрина" and snap["unpriced"] == 20 and snap["showcase"] == 20
    assert b.snapshot(now=10_000.0, prices={})["reason"] == "нет цен"


def test_old_events_leave_the_window_and_upgrades_are_counted():
    b = _book([(WINDOW + 5, "Alpha", 500), (3, "Alpha", 500)])
    b.add(10_000.0 - 20, "upgrade", "AWP | Asiimov", 900.0, None)
    b.add(10_000.0 - 200, "upgrade", "AWP | Asiimov", 900.0, None)
    snap = b.snapshot(now=10_000.0, prices=PRICES)
    assert len(b.opens) == 1 and snap["ups_1m"] == 1 and snap["ups_5m"] == 2
    assert snap["best"] and snap["best"][0]["mult"] == 5 and snap["half_life_s"] == HALF_LIFE


async def test_api_live(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    from drop_pulse.gui.runtime import Runtime
    from drop_pulse.gui.server import ST, make_app

    monkeypatch.chdir(tmp_path)
    (tmp_path / "sites").mkdir()
    site = tmp_path / "sites" / "demo.yaml"
    site.write_text("name: demo\nurl: https://example.com\ncurrency: ₽\ncases:\n  Alpha: {price: 100}\n"
                    "source: {type: ws, url: 'wss://example.com/ws'}\n", encoding="utf-8")
    rt = Runtime([site])
    app = make_app(rt, "tok")
    app[ST].license = object()          # ключ введён
    import time
    now = time.time()
    for i in range(30):
        rt.books["demo"].add(now - i, "case", "AK-47 | Redline", 300.0 if i % 3 == 0 else 10.0, "Alpha")
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/live?site=demo")
        assert r.status == 401
        r = await c.get("/api/live?site=demo", headers={"X-HLD-Token": "tok"})
        d = await r.json()
        assert r.status == 200 and d["title"] == "demo" and d["live"]["opens"] == 30
        assert 0.25 < d["live"]["chance"] < 0.45 and d["live"]["verdict"]["label"]
        assert d["upgrade"]["rows"] and d["scale"] and d["usual"]["profit"] is None
        r = await c.get("/api/live?site=nope", headers={"X-HLD-Token": "tok"})
        assert r.status == 404
        r = await c.get("/live")
        assert r.status == 200 and "HeadLessDROP" in await r.text()
