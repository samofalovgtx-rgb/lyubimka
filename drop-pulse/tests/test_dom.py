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
