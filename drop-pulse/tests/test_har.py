import json

from drop_pulse.config import site_from_dict
from drop_pulse.har import load_har, summarize, to_fixture
from drop_pulse.sources.replay import read_fixture


def _har(tmp_path):
    har = {"log": {"entries": [
        {"request": {"url": "wss://ws.site.test/socket.io/?EIO=4&transport=websocket&token=SECRET", "method": "GET",
                     "headers": [{"name": "Cookie", "value": "cf_clearance=SECRET"}]},
         "response": {"status": 101, "content": {}}, "_resourceType": "websocket",
         "_webSocketMessages": [
             {"type": "send", "time": 1700000000.1, "opcode": 1, "data": '42["join","live"]'},
             {"type": "receive", "time": 1700000000.5, "opcode": 1,
              "data": '42["drop",{"item":{"name":"AK"},"price":10,"user":{"nickname":"Bob"}}]'},
             {"type": "receive", "time": 1700000001.0, "opcode": 1, "data": "2"},
         ]},
        {"request": {"url": "https://site.test/api/live?limit=20", "method": "GET"},
         "response": {"status": 200, "content": {"mimeType": "application/json", "size": 50,
                                                 "text": '[{"skin":"M4","price":5,"steamid":"76561198000000009"}]'}},
         "_resourceType": "xhr"},
    ]}}
    p = tmp_path / "s.har"
    p.write_text(json.dumps(har), encoding="utf-8")
    return p


def test_load_har(tmp_path):
    ws, xhr = load_har(_har(tmp_path))
    assert ws[0].url == "wss://ws.site.test/socket.io/?EIO=4&transport=websocket"  # без token
    assert ws[0].dropish == 1 and ws[0].sent == ['42["join","live"]']
    assert xhr[0].url.endswith("/api/live?limit=20")


def test_summarize_hides_secrets(tmp_path, capsys):
    from rich.console import Console
    summarize(_har(tmp_path), site_from_dict({"name": "s"}), Console(width=200))
    out = capsys.readouterr().out
    assert "SECRET" not in out and "Bob" not in out and "76561198000000009" not in out
    assert "ws.site.test" in out and "/api/live" in out


def test_to_fixture(tmp_path):
    out = tmp_path / "f.jsonl.gz"
    assert to_fixture(_har(tmp_path), site_from_dict({"name": "s"}), "ws.site", out) == 2
    msgs = list(read_fixture(out))
    assert msgs[0].t == 1700000000.5 and "Bob" not in msgs[0].data
