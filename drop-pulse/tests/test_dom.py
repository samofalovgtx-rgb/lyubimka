"""DOM-режим на локальных страницах (tests/pages): автопоиск ленты, поля, приватность, проверки."""
import asyncio
import json

import pytest

pytest.importorskip("playwright")

from drop_pulse.config import site_from_dict  # noqa: E402
from drop_pulse.parse import Parser  # noqa: E402
from drop_pulse.sources.base import ProtectionError  # noqa: E402
from drop_pulse.sources.dom import DOMSource, page_state  # noqa: E402

ITEMS = [
    ("AK-47 | Redline", 1250.0, "covert", "Revolution Case", "case"),
    ("P250 | Sand Dune", 5.5, "consumer", "Revolution Case", "case"),
    ("AWP | Asiimov", 5000.0, "covert", None, "upgrade"),
    ("Glock-18 | Fade", 900.0, "restricted", "Chroma Case", "case"),
    ("P250 | Sand Dune", 5.5, "consumer", "Revolution Case", "case"),
]
TOTAL = 40


def _cfg(root, tmp_path, page, **src):
    return site_from_dict({
        "name": "domtest",
        "source": {"type": "dom", "url": (root / "tests" / "pages" / page).as_uri() if "?" not in page else
                   (root / "tests" / "pages" / page.split("?")[0]).as_uri() + "?" + page.split("?")[1],
                   "headless": True, "profile_dir": str(tmp_path / "profile"), "status_ms": 1000, **src},
        "parse": {"frame": "json", "event_path": "event", "payload_path": "data",
                  "rules": [{"event": "dom", "fields": {"item": "item", "price": "price", "case": "case",
                                                        "rarity": "rarity", "kind": "kind", "uid": "uid"}}]},
    })


async def _collect(src: DOMSource, seconds: float):
    out = []
    agen = src.messages()

    async def go():
        async for m in agen:
            out.append(m)

    try:
        await asyncio.wait_for(go(), timeout=seconds)
    except asyncio.TimeoutError:
        pass
    finally:
        await agen.aclose()
    return out


@pytest.mark.parametrize("mode", ["append", "rerender"])
async def test_dom_auto_detect(root, tmp_path, mode):
    cfg = _cfg(root, tmp_path, f"feed.html?mode={mode}")
    notes = []
    src = DOMSource(cfg, notify=notes.append)
    msgs = await _collect(src, 9)
    raw = "\n".join(m.data for m in msgs)
    # приватность: ни ников, ни steamid, ни аватарок
    assert "Nick" not in raw and "7656119" not in raw and "avatar" not in raw
    status = [json.loads(m.data)["data"] for m in msgs if '"dom-status"' in m.data]
    locked = [s for s in status if s.get("state") == "locked"]
    assert locked and locked[0]["selector"] == "div#feed"
    drops = [d for m in msgs for d in Parser(cfg).parse(m.data, m.t)]
    assert len(drops) >= 25
    start = TOTAL - len(drops)
    expect = [ITEMS[k % len(ITEMS)] for k in range(start, TOTAL)]
    got = [(d.item, d.price, d.rarity, d.case, d.kind) for d in drops]
    assert got == expect  # без пропусков и повторов, в порядке появления
    if mode == "append":
        assert len({d.uid for d in drops}) == len(drops)


async def test_dom_selectors_mode(root, tmp_path):
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", container="#feed", item=".drop-card",
               fields={"item": ".drop-card__img@alt", "price": ".drop-card__price", "case": ".drop-card__case img@alt"})
    msgs = await _collect(DOMSource(cfg), 8)
    drops = [d for m in msgs for d in Parser(cfg).parse(m.data, m.t)]
    assert len(drops) >= 25 and drops[-1].item == "P250 | Sand Dune" and drops[-1].price == 5.5


async def test_dom_check_page_headless_stops(root, tmp_path):
    with pytest.raises(ProtectionError, match="headless"):
        await _collect(DOMSource(_cfg(root, tmp_path, "check.html")), 30)


async def test_dom_forbidden_stops(root, tmp_path):
    with pytest.raises(ProtectionError, match="Forbidden"):
        await _collect(DOMSource(_cfg(root, tmp_path, "forbidden.html")), 30)


def test_page_state():
    assert page_state("Just a moment...", "<html>", "Checking") == "check"
    assert page_state("", '<script src="https://servicepipe.tech/x.js"></script><js-challenge-loader>', "") == "check"
    assert page_state("", "", "Forbidden\nIP: 1.2.3.4\nIf you are not a bot, please copy") == "blocked"
    assert page_state("Case site", "<div>" + "x" * 5000, "Кейсы " * 600) == "ok"


OVERLAY_TEXT = "() => { const h = document.getElementById('__dp_overlay'); return h && h.shadowRoot ? h.shadowRoot.textContent : null; }"


def _payload(filtered=True):
    return {"site": "domtest", "currency": "₽", "updated": "12:00", "min": 30, "total": 120, "bad": 1, "checked": 1,
            "since": 1_700_000_000,
            "cases": [{"name": "Revolution Case", "key": "revolutioncase", "n": 120, "price": 250, "avg": 400,
                       "rtp": 1.6, "cheap": 0.1, "filtered": filtered, "enough": True,
                       "reasons": ["дешевле цены кейса только 10% дропов"], "declared_rtp": None,
                       "items": [{"item": "AK-47 | Redline", "count": 60, "share": 0.5, "lo": 0.41, "hi": 0.59,
                                  "avg": 1250, "n50": 1, "n90": 4, "declared": None, "verdict": None}]}]}


async def test_dom_case_prices_and_overlay_summary(root, tmp_path):
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", overlay_every=1)
    src = DOMSource(cfg)
    cards: list = []
    src.on_cases = cards.extend
    src.overlay = _payload
    texts = []
    agen = src.messages()

    async def go():
        async for m in agen:
            if src.page is not None:
                t = await src.page.evaluate(OVERLAY_TEXT)
                if t:
                    texts.append(t)

    try:
        await asyncio.wait_for(go(), timeout=8)
    except asyncio.TimeoutError:
        pass
    finally:
        await agen.aclose()
    by_slug = {c["slug"]: c for c in cards}
    assert by_slug["revolution"]["name"] == "Revolution Case" and by_slug["revolution"]["price"] == "250 ₽"
    assert by_slug["chroma"]["name"] == "Chroma Case" and by_slug["chroma"]["price"] == "99,90 ₽"
    assert "free" not in by_slug  # без цены — не карточка кейса
    assert src.overlay_pushes >= 1 and texts
    last = texts[-1]
    assert "HeadLessDROP" in last and "Revolution Case" in last and "похожи на витрину" in last


async def test_overlay_on_case_page_viewer_mode(root, tmp_path):
    # watch_feed: false — окно только для панели (как у case-battle, где лента идёт из WS)
    cfg = _cfg(root, tmp_path, "case/revolution.html", watch_feed=False, overlay_every=1)
    src = DOMSource(cfg)
    src.overlay = _payload
    texts = []
    agen = src.messages()

    async def go():
        async for m in agen:
            assert '"event": "dom"' not in m.data and '"event":"dom",' not in m.data
            if src.page is not None:
                t = await src.page.evaluate(OVERLAY_TEXT)
                if t:
                    texts.append(t)

    try:
        await asyncio.wait_for(go(), timeout=6)
    except asyncio.TimeoutError:
        pass
    finally:
        await agen.aclose()
    assert texts, "панель не появилась"
    last = texts[-1]
    # на странице кейса — его предметы и предупреждение, что лента — витрина
    assert "AK-47 | Redline" in last and "Это не шансы" in last and "открытий в ленте: 120" in last
    # панель не попадает в DOM страницы сайта (Shadow DOM)
    assert src.page is None  # после закрытия источника


async def test_window_closed_stops_site(root, tmp_path):
    from drop_pulse.sources.dom import WindowClosed
    cfg = _cfg(root, tmp_path, "feed.html?mode=append")
    src = DOMSource(cfg)
    agen = src.messages()
    with pytest.raises(WindowClosed):
        async for m in agen:
            if src.page is not None and '"locked"' in m.data:
                await src.page.close()
    await agen.aclose()


async def test_case_contents_from_window(root, tmp_path, monkeypatch):
    # Страница кейса: состав с ценами и шансами читается, «другие кейсы» и победители — нет.
    from drop_pulse import contents
    monkeypatch.chdir(tmp_path)
    cfg = _cfg(root, tmp_path, "case/chroma.html", watch_feed=False)
    notes = []
    src = DOMSource(cfg, notify=notes.append)
    await _collect(src, 7)
    saved = contents.load(cfg)["cases"]
    assert list(saved) == ["Chroma Case"], saved
    items = {it["name"]: it for it in saved["Chroma Case"]["items"]}
    assert set(items) == {"AK-47 | Redline", "AWP | Asiimov", "Glock-18 | Fade", "P250 | Sand Dune",
                          "MP9 | Storm", "USP-S | Cortex"}
    assert items["AK-47 | Redline"]["price"] == 1250 and items["P250 | Sand Dune"]["price"] == 5.5
    assert items["AWP | Asiimov"]["chance"] == pytest.approx(0.005)
    assert items["Glock-18 | Fade"]["rarity"] == "restricted"
    assert saved["Chroma Case"]["source"] == "window" and saved["Chroma Case"]["price"] == 250  # с кнопки, не x5
    assert any("состав кейса прочитан" in n for n in notes)
    raw = json.dumps(saved, ensure_ascii=False)
    assert "Player" not in raw and "Nick" not in raw and "Revolution" not in raw
    row = contents.value_table(cfg)["rows"][0]                      # карточки кейса не было — цена с кнопки
    assert row["name"] == "Chroma Case" and row["price"] == 250
    v = contents.case_value(saved["Chroma Case"]["items"], 250)
    assert v["chances"] and v["profit"] == pytest.approx(0.10)       # 2% + 0,5% + 7,5%
    assert v["ev"] == pytest.approx((25 + 25 + 67.5 + 2.75 + 3.6 + 18) / 250)
