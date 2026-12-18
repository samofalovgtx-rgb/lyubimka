"""Лента из данных сайта (netfeed.py): распознавание дропов, отличие от каталога, история, приватность."""
import asyncio
import json

import pytest

from drop_pulse.config import site_from_dict
from drop_pulse.netfeed import NetWatcher, channel_key, envelopes, find_records, shape, userish
from drop_pulse.parse import Parser

WS = "wss://ws.site.example/socket.io/?EIO=4&transport=websocket&token=abcdef"
USER = {"id": 76561198000000001, "name": "SecretNick", "avatar": "https://avatars.steamstatic.com/x.jpg"}


def drop(i, item="AK-47 | Redline (Field-Tested)", price=12.5, case="Revolution Case", case_price=3.2, **extra):
    d = {"id": 1000 + i, "user": USER, "item": {"id": 7, "market_hash_name": item, "price": price, "rarity": "classified"},
         "case": {"id": 3, "name": case, "price": case_price}}
    d.update(extra)
    return d


def sio(event, payload):
    return "42" + json.dumps([event, payload], ensure_ascii=False)


def test_single_event_is_a_drop_with_item_price_case():
    w = NetWatcher("s")
    drops, cases = w.feed("ws", WS, sio("live_drop", drop(1)), now=1000.0)
    assert len(drops) == 1
    d = drops[0]
    assert (d["item"], d["price"], d["case"], d["kind"], d["rarity"]) == \
        ("AK-47 | Redline (Field-Tested)", 12.5, "Revolution Case", "case", "classified")
    assert cases == {"Revolution Case": 3.2}
    assert "SecretNick" not in json.dumps(drops) and "7656119" not in json.dumps(drops)
    again, _ = w.feed("ws", WS, sio("live_drop", drop(1)), now=1001.0)
    assert again == []                      # тот же ID — повтор


def test_kind_from_event_name_and_fields():
    w = NetWatcher("s")
    up = {"id": 5, "user": USER, "from_item": {"name": "P250 | Sand Dune", "price": 1.0},
          "to_item": {"name": "AWP | Asiimov (Field-Tested)", "price": 80.0}, "chance": 12.5}
    drops, _ = w.feed("ws", WS, sio("upgrade_win", up), now=1.0)
    assert drops[0]["kind"] == "upgrade" and drops[0]["item"].startswith("AWP") and drops[0]["price"] == 80.0
    drops, _ = w.feed("ws", WS, sio("feed", {**drop(9), "type": "contract"}), now=2.0)
    assert drops[0]["kind"] == "contract"


def test_first_list_is_history_then_only_new():
    w = NetWatcher("s")
    first = [drop(i) for i in range(10)]
    drops, _ = w.feed("ws", WS, json.dumps({"drops": first}), now=100.0)
    assert drops == []                      # то, что было до открытия страницы, без времени события не берётся
    nxt = [drop(i) for i in range(8, 13)]   # 8 и 9 уже были
    drops, _ = w.feed("ws", WS, json.dumps({"drops": nxt}), now=103.0)
    assert [d["uid"].rsplit(":", 1)[1] for d in drops] == ["1010", "1011", "1012"]
    dbg = w.debug(104.0)["channels"][0]["events"][0]
    assert dbg["skipped"]["история до открытия страницы"] == 10 and dbg["skipped"]["повтор"] == 2


def test_history_with_time_keeps_its_own_time():
    w = NetWatcher("s")
    now = 1_800_000_000.0
    lst = [drop(i, created_at=now - 60 * i) for i in range(1, 30)]
    drops, _ = w.feed("ws", WS, json.dumps(lst), now=now)
    assert len(drops) == 15                                # старше 15 минут не берём
    assert all(d["ts"] is not None and now - d["ts"] <= 900 for d in drops)


def test_catalog_without_player_is_not_a_feed():
    w = NetWatcher("s")
    items = [{"id": i, "name": f"Glock-18 | Fade #{i}", "price": 100 + i, "chance": 0.5} for i in range(12)]
    for t in (1.0, 2.0, 3.0):   # даже если каталог приходит снова и снова
        drops, _ = w.feed("ws", WS, sio("case_items", {"case": {"name": "Chroma Case", "price": 5}, "items": items}), now=t)
        assert drops == []
    ev = w.debug(4.0)["channels"][0]["events"][0]
    assert any("каталог" in k for k in ev["skipped"])


def test_top_drops_list_is_skipped():
    w = NetWatcher("s")
    for t in (1.0, 2.0):
        drops, _ = w.feed("ws", WS, sio("topDrops", [drop(i + int(t) * 50, price=9000.0) for i in range(6)]), now=t)
        assert drops == []
    drops, _ = w.feed("ws", WS, sio("best_drop", drop(999, price=9000.0)), now=3.0)
    assert drops == []


def test_http_counts_only_when_the_same_address_is_polled():
    w = NetWatcher("s")
    url = "https://api.site.example/api/live-drops?limit=20"
    got = []
    for n in range(5):
        body = json.dumps({"data": [drop(i) for i in range(n, n + 6)]})
        got.append(len(w.feed("http", url, body, now=10.0 + n)[0]))
    assert got == [0, 0, 1, 1, 1]           # первые два ответа — история, дальше только новые
    one_off, _ = w.feed("http", "https://api.site.example/api/cases/revolution",
                        json.dumps({"items": [drop(i + 500) for i in range(6)]}), now=20.0)
    assert one_off == []


def test_private_sections_are_not_read():
    w = NetWatcher("s")
    url = "https://site.example/api/users/SecretNick/inventory"
    for t in range(4):
        drops, _ = w.feed("http", url, json.dumps({"items": [drop(i + t) for i in range(5)]}), now=float(t))
        assert drops == []
    dbg = json.dumps(w.debug(9.0), ensure_ascii=False)
    assert "SecretNick" not in dbg and "личный раздел" in dbg


def test_shape_hides_text_and_players():
    msg = {"event": "live_drop", "data": {**drop(1), "comment": "привет всем", "status": "ok",
                                         "SecretNick": 1, "stats": {"76561198000000001": 5, "76561198000000002": 6,
                                                                    "76561198000000003": 7}}}
    text = json.dumps(shape(msg), ensure_ascii=False)
    for secret in ("SecretNick", "7656119", "привет", "avatars", "Redline", "Revolution"):
        assert secret not in text
    assert '"status": "ok"' in text and "‹игрок: не читаю›" in text and "«|»" in text
    assert "token" not in channel_key("ws", WS) and "abcdef" not in channel_key("ws", WS)
    assert channel_key("http", "https://s.example/api/profile/SecretNick/42") == "http s.example/api/profile/…"
    assert userish("userName") and userish("steam_id") and userish("winner") and not userish("user_item")


def test_envelopes_know_common_wrappers():
    kind, envs = envelopes(sio("live_drop", {"a": 1}))
    assert kind == "socketio" and envs[0].event == "live_drop"
    kind, envs = envelopes(json.dumps({"push": {"channel": "feed", "pub": {"data": {"a": 1}}}}))
    assert kind == "centrifugo" and envs[0].event == "feed"
    pusher = json.dumps({"event": "drop", "channel": "live", "data": json.dumps(drop(1))})
    _, envs = envelopes(pusher)
    assert envs[0].event == "drop" and find_records(envs[0].payload, "drop", 0.0)[0]["price"] == 12.5
    signalr = json.dumps({"type": 1, "target": "ReceiveDrop", "arguments": [drop(2)]}) + "\x1e"
    _, envs = envelopes(signalr)
    assert envs[0].event == "ReceiveDrop" and len(find_records(envs[0].payload, "ReceiveDrop", 0.0)) == 1


def test_split_name_weapon_and_skin():
    rec = {"id": 1, "user": USER, "weapon": "AK-47", "skin": "Redline", "price": "12,50", "case_name": "Revolution Case"}
    w = NetWatcher("s")
    drops, _ = w.feed("ws", WS, sio("drop", rec), now=1.0)
    assert (drops[0]["item"], drops[0]["price"], drops[0]["case"]) == ("AK-47 | Redline", 12.5, "Revolution Case")


def test_rules_from_site_file():
    rules = [{"url": "ws.site", "event": "ld", "items": "list", "fields": {
        "uid": "i", "item": {"join": ["w", "s"], "sep": " | "}, "price": {"path": "p", "scale": 0.01},
        "case": "c.t", "kind": {"path": "src", "map": {"1": "case", "2": "upgrade"}, "map_default": "other"}}}]
    w = NetWatcher("s", {"rules": rules})
    assert w.mode == "rules"
    msg = sio("ld", {"list": [{"i": 1, "w": "AK-47", "s": "Redline", "p": 1250, "c": {"t": "Revolution"}, "src": 1},
                              {"i": 2, "w": "AWP", "s": "Asiimov", "p": 8000, "c": None, "src": 2}]})
    drops, _ = w.feed("ws", WS, msg, now=5.0)
    assert [(d["item"], d["price"], d["case"], d["kind"]) for d in drops] == \
        [("AK-47 | Redline", 12.5, "Revolution", "case"), ("AWP | Asiimov", 80.0, None, "upgrade")]
    assert w.feed("ws", WS, msg, now=6.0)[0] == []          # повтор по ID
    assert w.configure({"rules": rules}) is False and w.configure("off") is True and not w.on


def test_net_drops_pass_the_site_parser():
    cfg = site_from_dict({"name": "s", "source": {"type": "dom", "url": "https://site.example/"}})
    w = NetWatcher("s")
    drops, _ = w.feed("ws", WS, sio("live_drop", drop(1)), now=50.0)
    out = Parser(cfg).parse(json.dumps({"event": "net", "data": drops[0]}), 50.0)
    assert out[0].item.startswith("AK-47") and out[0].price == 12.5 and out[0].case == "Revolution Case" \
        and out[0].kind == "case" and out[0].ts == 50.0 and out[0].uid


# ---------------------------------------------------------------- настоящее окно браузера

pytest.importorskip("playwright")


async def _run(src, seconds, enough):
    out = []
    agen = src.messages()

    async def go():
        async for m in agen:
            out.append(m)
            if enough(out):
                return

    try:
        await asyncio.wait_for(go(), timeout=seconds)
    except asyncio.TimeoutError:
        pass
    finally:
        await agen.aclose()
    return out


def _cfg(root, tmp_path, query, **src):
    return site_from_dict({"name": "nettest", "source": {
        "type": "dom", "url": (root / "tests" / "pages" / "netfeed.html").as_uri() + "?" + query, "headless": True,
        "profile_dir": str(tmp_path / "profile"), "status_ms": 1000, "debug_path": str(tmp_path / "dom-debug.json"),
        "net_debug_path": str(tmp_path / "net-debug.json"), **src}})


async def test_window_reads_drops_from_site_websocket(root, tmp_path):
    from websockets.asyncio.server import serve

    from drop_pulse.sources.dom import DOMSource

    async def handler(ws):
        await ws.send("0" + json.dumps({"sid": "x", "pingInterval": 25000}))
        await ws.send(sio("init", {"online": 1234, "last": [drop(i) for i in range(10)]}))
        for i in range(10, 40):
            await ws.send(sio("live_drop", drop(i, price=float(i))))
            await ws.send(sio("chat_message", {"user": USER, "text": "привет"}))
            await asyncio.sleep(0.05)
        await asyncio.sleep(30)

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        cfg = _cfg(root, tmp_path, f"mode=ws&port={port}")
        notes = []
        src = DOMSource(cfg, notify=notes.append)
        got_cases = []
        src.on_cases = got_cases.extend
        msgs = await _run(src, 40, lambda out: sum('"net"' in m.data for m in out) >= 30)
    raw = "\n".join(m.data for m in msgs)
    assert "SecretNick" not in raw and "7656119" not in raw and "avatars" not in raw and "привет" not in raw
    drops = [d for m in msgs for d in Parser(cfg).parse(m.data, m.t)]
    assert [d.price for d in drops] == [float(i) for i in range(10, 40)]     # история не взята, дальше без пропусков
    assert all(d.case == "Revolution Case" and d.kind == "case" for d in drops)
    assert src.net_active and any("из данных сайта" in n for n in notes)
    assert {"name": "Revolution Case", "price": 3.2} in got_cases
    dbg = (tmp_path / "net-debug.json").read_text(encoding="utf-8")
    assert "SecretNick" not in dbg and "7656119" not in dbg and "SECRET-TOKEN" not in dbg and "привет" not in dbg
    info = json.loads(dbg)
    ev = {e["event"]: e for e in info["channels"][0]["events"]}
    assert ev["live_drop"]["drops"] == 30 and ev["live_drop"]["fields"]["item"] == "item.market_hash_name"
    assert ev["init"]["skipped"]["история до открытия страницы"] == 10 and "chat_message" in ev


async def test_window_reads_drops_from_polled_address(root, tmp_path):
    from aiohttp import web

    from drop_pulse.sources.dom import DOMSource

    state = {"n": 0}
    cors = {"Access-Control-Allow-Origin": "*"}

    async def live(_req):
        state["n"] += 1
        return web.json_response({"data": [drop(i) for i in range(state["n"], state["n"] + 8)]}, headers=cors)

    async def catalog(_req):
        return web.json_response({"items": [drop(i + 900, price=777.0) for i in range(8)]}, headers=cors)

    app = web.Application()
    app.router.add_get("/api/live-drops", live)
    app.router.add_get("/api/cases/revolution", catalog)
    app.router.add_get("/api/users/SecretNick/inventory", catalog)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        cfg = _cfg(root, tmp_path, f"mode=http&port={port}")
        src = DOMSource(cfg, notify=lambda _m: None)
        src.on_cases = lambda _c: None
        msgs = await _run(src, 40, lambda out: sum('"net"' in m.data for m in out) >= 5)
    finally:
        await runner.cleanup()
    drops = [d for m in msgs for d in Parser(cfg).parse(m.data, m.t)]
    assert len(drops) >= 5 and len({d.uid for d in drops}) == len(drops)
    assert not any(d.price == 777.0 for d in drops)        # каталог и личный раздел в ленту не попали
    dbg = json.loads((tmp_path / "net-debug.json").read_text(encoding="utf-8")) if (tmp_path / "net-debug.json").exists() else None
    if dbg:
        assert "SecretNick" not in json.dumps(dbg, ensure_ascii=False)
