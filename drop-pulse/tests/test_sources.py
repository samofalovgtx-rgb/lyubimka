"""Адаптеры на локальных подставных серверах: без внешней сети."""
import asyncio
import json
import os

import httpx
import pytest
from websockets.asyncio.server import serve

from drop_pulse.sources.base import ProtectionError
from drop_pulse.sources.poll import PollSource
from drop_pulse.sources.ws import WSSource

for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)  # локальный сервер — мимо прокси


async def _take(agen, n, timeout=10):
    out = []

    async def go():
        async for m in agen:
            out.append(m)
            if len(out) >= n:
                return

    await asyncio.wait_for(go(), timeout)
    return out


async def test_ws_socketio_handshake_ping_and_reconnect(make_cfg):
    sessions = []

    async def handler(ws):
        sessions.append(ws)
        log = []
        await ws.send('0{"sid":"abc","pingInterval":25000,"pingTimeout":20000}')
        assert await ws.recv() == "40"
        await ws.send('40{"sid":"n1"}')
        log.append(await ws.recv())  # подписка из on_open
        await ws.send("2")
        assert await ws.recv() == "3"  # pong
        await ws.send('42["live-drop",{"n":%d}]' % len(sessions))
        if len(sessions) == 1:
            await ws.close()  # обрыв → клиент должен переподключиться
            return
        assert log == ['42["subscribe","live-drops"]']
        await asyncio.sleep(5)

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        cfg = make_cfg({
            "name": "t", "url": "http://127.0.0.1",
            "source": {"type": "ws", "url": f"ws://127.0.0.1:{port}/socket.io/?EIO=4&transport=websocket",
                       "protocol": "socketio", "on_open": ['42["subscribe","live-drops"]']},
        })
        src = WSSource(cfg)
        msgs = await _take(src.messages(), 2, timeout=15)
    assert [m.data for m in msgs] == ['42["live-drop",{"n":1}]', '42["live-drop",{"n":2}]']
    assert src.connects == 2 and src.reconnects == 1


async def test_ws_raw_auto_reply_and_idle_reconnect(make_cfg):
    got = []

    async def handler(ws):
        got.append(await ws.recv())  # on_open
        await ws.send("{}")  # ping centrifugo
        got.append(await ws.recv())  # ответ {}
        await ws.send(json.dumps({"push": {"channel": "live", "pub": {"data": {"x": 1}}}}))
        await asyncio.sleep(10)  # тишина → idle_timeout

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        cfg = make_cfg({"name": "t", "source": {
            "type": "ws", "url": f"ws://127.0.0.1:{port}/", "protocol": "raw", "idle_timeout": 0.5,
            "on_open": [{"connect": {}, "id": 1}], "auto_reply": {"{}": {}}}})
        src = WSSource(cfg)
        msgs = await _take(src.messages(), 2, timeout=15)
    assert got[:2] == ['{"connect":{},"id":1}', "{}"]
    assert all("push" in m.data for m in msgs)
    assert src.reconnects >= 1


async def test_poll_interval_floor_and_payload(make_cfg):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=[{"id": len(calls)}])

    cfg = make_cfg({"name": "t", "source": {"type": "poll", "url": "https://x.test/api", "interval": 0.1}})
    src = PollSource(cfg, transport=httpx.MockTransport(handler))
    assert src.interval == 2.0  # не чаще раза в 2 секунды, даже если в конфиге меньше
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    src._sleep = fake_sleep
    msgs = await _take(src.messages(), 3)
    assert [json.loads(m.data)[0]["id"] for m in msgs] == [1, 2, 3]
    assert all(s >= 1.9 for s in sleeps)


async def test_poll_stops_on_cloudflare_challenge(make_cfg):
    def handler(request):
        return httpx.Response(403, headers={"server": "cloudflare", "cf-mitigated": "challenge"},
                              text="<title>Just a moment...</title>")

    cfg = make_cfg({"name": "t", "source": {"type": "poll", "url": "https://x.test/api"}})
    src = PollSource(cfg, transport=httpx.MockTransport(handler))
    with pytest.raises(ProtectionError):
        await _take(src.messages(), 1)
