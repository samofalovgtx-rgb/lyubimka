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
                   "headless": True, "profile_dir": str(tmp_path / "profile"), "status_ms": 1000,
                   "debug_path": str(tmp_path / "dom-debug.json"), **src},
        "parse": {"frame": "json", "event_path": "event", "payload_path": "data",
                  "rules": [{"event": "dom", "fields": {"item": "item", "price": "price", "case": "case",
                                                        "rarity": "rarity", "kind": "kind", "uid": "uid"}}]},
    })


async def _collect(src: DOMSource, seconds: float, settle: float | None = None):
    """Собирает сообщения seconds секунд. С settle — заканчивает раньше, когда дропы перестали
    приходить на settle секунд: так тест не зависит от того, как быстро машина запускает браузер."""
    out = []
    agen = src.messages()

    async def go():
        last = None
        loop = asyncio.get_running_loop()
        async for m in agen:
            out.append(m)
            if '"dom-status"' not in m.data:
                last = loop.time()
            elif settle and last is not None and loop.time() - last >= settle:
                return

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
    msgs = await _collect(src, 40, settle=2.0)   # страница выдаёт дропы 4 секунды; ждём, пока она закончит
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


async def test_foreign_page_is_left_alone(root, tmp_path):
    """Вход через Steam: человек уходит на чужой адрес. Программа там не читает, не рисует панель
    и не уводит обратно на сайт; когда человек возвращается сам, лента читается дальше."""
    from aiohttp import web
    app = web.Application()
    app.router.add_static("/", root / "tests" / "pages")
    runner = web.AppRunner(app)
    await runner.setup()
    srv = web.TCPSite(runner, "127.0.0.1", 0)
    await srv.start()
    port = srv._server.sockets[0].getsockname()[1]  # noqa: SLF001
    site_url = f"http://127.0.0.1:{port}/feed.html?mode=append"
    steam_url = f"http://localhost:{port}/login.html"          # другой адрес = чужой сайт
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", url=site_url, search_timeout=2, overlay_every=1)
    notes: list[str] = []
    src = DOMSource(cfg, notify=notes.append)
    src.overlay = _payload
    msgs: list = []
    agen = src.messages()

    async def pump():
        async for m in agen:
            msgs.append(m)

    task = asyncio.ensure_future(pump())
    try:
        for _ in range(100):
            if any('"locked"' in m.data for m in msgs):
                break
            await asyncio.sleep(0.1)
        assert any('"locked"' in m.data for m in msgs), notes
        page = src.page
        await page.goto(steam_url)
        seen = len(msgs)
        await asyncio.sleep(10)        # раньше через ~7 с программа возвращала окно на сайт
        assert page.url == steam_url, f"программа увела со страницы входа: {page.url}, {notes}"
        assert await page.evaluate("() => !window.__dpInstalled && !window.__dpOverlayInstalled "
                                   "&& !document.getElementById('__dp_overlay')")
        assert not any("Чужая страница" in m.data for m in msgs)
        assert not any('"dom"' in m.data.replace(" ", "") for m in msgs[seen:])
        assert any("localhost" in n and "ничего не читает" in n for n in notes), notes
        assert not any("не найден" in n for n in notes), notes
        await page.goto(site_url)      # человек вошёл, и сайт вернул его к себе
        for _ in range(120):
            if any("снова на сайте" in n for n in notes) and any('"locked"' in m.data for m in msgs[seen:]):
                break
            await asyncio.sleep(0.1)
        assert any("снова на сайте" in n for n in notes), notes
        assert any('"locked"' in m.data for m in msgs[seen:]), notes
        assert page.url == site_url
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        await agen.aclose()
        await runner.cleanup()


def test_store_opens_from_many_threads(tmp_path):
    """Окно приложения читает базу из нескольких потоков, пока лента пишет: новая база не должна «запираться»."""
    import threading
    from drop_pulse.store import Store
    errors: list[str] = []
    for i in range(25):
        path = tmp_path / f"s{i}.db"

        def work(p=path):
            try:
                s = Store(p)
                s.count("x")
                s.close()
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))

        ts = [threading.Thread(target=work) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    assert not errors, errors[:3]


# ---------- страницу не перезагружаем без нужды; снимок строения; настройки на лету ----------

async def _run_for(src: DOMSource, seconds: float, each=None):
    """Крутит источник seconds секунд; each(page) вызывается раз в полсекунды (например, двигать мышь)."""
    msgs: list = []
    agen = src.messages()

    async def pump():
        async for m in agen:
            msgs.append(m)

    task = asyncio.ensure_future(pump())
    try:
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while loop.time() < end:
            if each and src.page is not None:
                await each(src.page)
            await asyncio.sleep(0.5)
    finally:
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        await agen.aclose()
    return msgs


async def test_feed_not_found_does_not_reload_page(root, tmp_path):
    """Раньше программа перезагружала страницу по кругу, если не находила ленту: человеку в окне это мешало."""
    dbg = tmp_path / "debug.json"
    cfg = _cfg(root, tmp_path, "nofeed.html", search_timeout=2, debug_first_ms=1500, debug_path=str(dbg))
    notes: list[str] = []
    src = DOMSource(cfg, notify=notes.append)
    await _run_for(src, 11)
    assert src.reconnects == 0, notes
    told = [n for n in notes if "не найдена" in n]
    assert len(told) == 1 and "не перезагружаю" in told[0], notes
    assert not any("перезагружаю" in n and "не перезагружаю" not in n for n in notes), notes
    data = json.loads(dbg.read_text(encoding="utf-8"))
    assert data["site"] == "domtest" and data["state"] == "searching" and data["locked"] is None


async def test_debug_snapshot_has_structure_but_no_nicks(root, tmp_path):
    dbg = tmp_path / "debug.json"
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", debug_first_ms=2500, debug_path=str(dbg))
    src = DOMSource(cfg, notify=lambda m: None)
    msgs = await _run_for(src, 8)
    assert not any('"dom-debug"' in m.data for m in msgs)      # снимок не уходит в разбор ленты и в записи
    text = dbg.read_text(encoding="utf-8")
    # приватность: ни ников, ни steamid, ни названий (текст заменён длиной)
    assert "Nick" not in text and "7656119" not in text and "Redline" not in text
    data = json.loads(text)
    assert data["state"] == "locked" and data["locked"] == "div#feed"
    top = next(p for p in data["parents"] if p["path"] == "div#feed")
    assert top["adds"] >= 3 and top["good"] >= 3
    sample = "\n".join(top["sample"])
    assert "drop-card__price" in sample and "[игрок: внутрь не смотрю]" in sample
    assert top["parsed"]["price"] and top["parsed"]["item"].startswith("‹")


async def test_page_is_not_reloaded_while_user_is_in_the_window(root, tmp_path):
    """Лента затихла — страницу пора обновить, но человек двигает мышью: программа ждёт."""
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", page_idle_timeout=3, respect_user=True, user_quiet=4)
    notes: list[str] = []
    src = DOMSource(cfg, notify=notes.append)
    pos = [0]

    async def wiggle(page):
        pos[0] += 7
        await page.mouse.move(100 + pos[0] % 200, 120)

    await _run_for(src, 14, each=wiggle)      # дропы идут 4 с, тишина дольше 3 с наступает к 8-й секунде
    assert src.reconnects == 0, notes
    assert any("подожду" in n for n in notes), notes


def test_user_busy_rules(root, tmp_path):
    import time as _t
    cfg = _cfg(root, tmp_path, "feed.html", respect_user=True, user_quiet=120)
    src = DOMSource(cfg, notify=lambda m: None)
    now = _t.monotonic()
    src.status_at = now
    src.status = {"state": "watching", "input_s": 5, "focused": False}
    assert src._user_busy(now)                       # только что двигал мышью
    src.status = {"state": "watching", "input_s": 300, "focused": False}
    assert not src._user_busy(now)                   # окно не на переднем плане и давно не трогали
    src.status = {"state": "watching", "input_s": 300, "focused": True}
    assert src._user_busy(now)                       # окно на переднем плане: человек может смотреть
    src.status = {"state": "watching", "input_s": 700, "focused": True}
    assert not src._user_busy(now)
    src.status = {"state": "watching", "input_s": 5, "focused": True}
    src.status_at = now - 200
    assert not src._user_busy(now)                   # страница давно молчит — перезагрузка нужна
    headless = DOMSource(_cfg(root, tmp_path, "feed.html"), notify=lambda m: None)
    headless.status, headless.status_at = {"input_s": 1, "focused": True}, now
    assert not headless._user_busy(now)              # в скрытом окне человека нет


async def test_selectors_from_site_file_apply_without_reload(root, tmp_path):
    cfg = _cfg(root, tmp_path, "feed.html?mode=append", container="#no-such-block", search_timeout=60)
    notes: list[str] = []
    src = DOMSource(cfg, notify=notes.append)
    state = {"done": False}

    async def fix(page):
        if not state["done"] and src.connected:
            state["done"] = True
            assert src.reconfigure({"container": "#feed"})
            assert not src.reconfigure({"container": "#feed"})     # те же настройки второй раз не применяются

    msgs = await _run_for(src, 9, each=fix)
    locked = [json.loads(m.data)["data"] for m in msgs if '"locked"' in m.data]
    assert locked and locked[0]["why"] == "selector" and locked[0]["selector"] == "div#feed", notes
    assert src.reconnects == 0 and any("из файла сайта" in n for n in notes), notes


async def test_runtime_picks_up_edited_site_file(tmp_path):
    import os

    from drop_pulse.gui.runtime import Runtime, SiteRun

    path = tmp_path / "x.yaml"
    path.write_text("name: x\nurl: https://example.com\nsource:\n  type: dom\n", encoding="utf-8")
    from drop_pulse.config import load_site
    sr = SiteRun("x", path, load_site(path))
    got: list[dict] = []

    class Fake:
        def reconfigure(self, s):
            got.append(s)
            return True

    task = asyncio.ensure_future(Runtime([])._watch_cfg(sr, Fake(), every=0.05))
    try:
        await asyncio.sleep(0.15)
        assert not got
        path.write_text("name: x\nurl: https://example.com\nsource:\n  type: dom\n  container: '.live'\n",
                        encoding="utf-8")
        os.utime(path, (path.stat().st_atime, path.stat().st_mtime + 5))
        for _ in range(40):
            if got:
                break
            await asyncio.sleep(0.05)
        assert got and got[0]["container"] == ".live"
    finally:
        task.cancel()
