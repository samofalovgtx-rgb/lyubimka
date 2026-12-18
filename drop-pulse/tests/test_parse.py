import json

from drop_pulse.parse import Parser, get_path, to_float, to_ts, unwrap_centrifugo, unwrap_socketio


def test_get_path():
    obj = {"a": {"b": [{"c": 1}, {"c": 2}]}}
    assert get_path(obj, "a.b.1.c") == 2
    assert get_path(obj, "a.b.-1.c") == 2
    assert get_path(obj, "a.x.c") is None
    assert get_path(obj, "") is obj


def test_to_float():
    assert to_float("1 234,50 ₽") == 1234.5
    assert to_float("$1,234.50") == 1234.5
    assert to_float(12) == 12.0
    assert to_float(None) is None
    assert to_float("—") is None


def test_to_ts():
    assert to_ts(1700000000) == 1700000000
    assert to_ts(1700000000123) == 1700000000.123
    assert to_ts("2023-11-14T22:13:20Z") == 1700000000
    assert to_ts("2023-11-14 22:13:20") == 1700000000  # без зоны → UTC
    assert to_ts("2023-11-15 01:13:20", tz="Europe/Moscow") == 1700000000
    assert to_ts("not a date") is None


def test_unwrap_socketio():
    [e] = unwrap_socketio('42["live-drop",{"id":1}]')
    assert e.event == "live-drop" and e.payload == {"id": 1}
    [e] = unwrap_socketio('42/feed,["x",[1,2]]')
    assert e.event == "x" and e.payload == [1, 2]
    [e] = unwrap_socketio('421["ack-ev",{"a":1}]')
    assert e.event == "ack-ev"
    assert unwrap_socketio("2") == []
    assert unwrap_socketio('0{"sid":"x"}') == []


def test_unwrap_centrifugo():
    text = json.dumps({"push": {"channel": "live", "pub": {"data": {"x": 1}}}}) + "\n" + json.dumps({})
    [e] = unwrap_centrifugo(text)
    assert e.event == "live" and e.payload == {"x": 1}
    [e] = unwrap_centrifugo(json.dumps({"result": {"channel": "drops", "data": {"data": {"y": 2}}}}))
    assert e.event == "drops" and e.payload == {"y": 2}


def test_example_rules(example_cfg):
    p = Parser(example_cfg)
    msg = '42["live-drop",' + json.dumps({
        "id": 77, "type": "upgrade", "created_at": "2023-11-14T22:13:20Z",
        "case": {"name": "Revolution"}, "item": {"name": "AK-47 | Redline", "exterior": "(FT)", "price": "1 250,5", "rarity": "classified"},
        "user": {"name": "SomeNick", "steamid": "76561198000000000"},
    }) + "]"
    [d] = p.parse(msg, recv_t=1.0)
    assert d.kind == "upgrade"
    assert d.case == "Revolution"
    assert d.item == "AK-47 | Redline (FT)"
    assert d.price == 1250.5
    assert d.rarity == "classified"
    assert d.ts == 1700000000
    assert d.uid and "77" not in d.uid  # хэш, не сырой id
    assert "SomeNick" not in repr(d)


def test_default_kind_and_recv_time(example_cfg):
    p = Parser(example_cfg)
    [d] = p.parse('42["live-drop",{"case":{"title":"Chroma"},"item":{"name":"Glock"}}]', recv_t=123.0)
    assert d.kind == "case" and d.case == "Chroma" and d.ts == 123.0 and d.uid is None and d.price is None


def test_unknown_kind_becomes_other(example_cfg):
    p = Parser(example_cfg)
    [d] = p.parse('42["live-drop",{"type":"wheel","item":{"name":"X"}}]', recv_t=1.0)
    assert d.kind == "wheel" or d.kind == "other"
    assert d.kind == "other"


def test_history_without_ts_is_skipped(example_cfg):
    p = Parser(example_cfg)
    msg = '42["live-history",{"drops":[{"id":1,"item":{"name":"A"}},{"id":2,"created_at":1700000000,"item":{"name":"B"}}]}]'
    drops = p.parse(msg, recv_t=1.0)
    assert [d.item for d in drops] == ["B"]


def test_skip_and_unknown_events(example_cfg):
    p = Parser(example_cfg)
    assert p.parse('42["online",{"count":100}]', 1.0) == []
    assert p.parse('42["chat",{"text":"hi"}]', 1.0) == []
    assert p.events_seen["chat"] == 1 and p.events_matched["chat"] == 0


def test_json_frame_with_where_and_scale(make_cfg):
    cfg = make_cfg({
        "name": "t",
        "parse": {
            "frame": "json", "event_path": "type", "payload_path": "data",
            "rules": [{"event": "drop", "where": {"mode": "case"}, "fields": {
                "item": "item", "price": {"path": "cents", "scale": 0.01}, "case": "$root.box", "kind": {"const": "case"}}}],
        },
    })
    p = Parser(cfg)
    [d] = p.parse(json.dumps({"type": "drop", "data": {"mode": "case", "item": "M4", "cents": 12345, "box": "B"}}), 5.0)
    assert d.price == 123.45 and d.case == "B"
    assert p.parse(json.dumps({"type": "drop", "data": {"mode": "upgrade", "item": "M4"}}), 5.0) == []


def test_items_list(make_cfg):
    cfg = make_cfg({"name": "t", "parse": {"frame": "json", "rules": [{"items": "list", "fields": {"item": "n", "ts": "t"}}]}})
    drops = Parser(cfg).parse(json.dumps({"list": [{"n": "a", "t": 1700000000}, {"n": "b", "t": 1700000001}, {"x": 1}]}), 0)
    assert [d.item for d in drops] == ["a", "b"]


def test_site_configs_load(root):
    from urllib.parse import urlsplit

    from drop_pulse.config import load_site
    manual = (root / "ИНСТРУКЦИЯ.txt").read_text(encoding="utf-8")
    assert load_site(root / "sites" / "caser.yaml")["url"] == "https://caser.new/ru"
    for name in ("casebattle", "caser", "dinodrop", "skinbro"):
        cfg = load_site(root / "sites" / f"{name}.yaml")
        assert cfg["name"] == name and cfg["parse"]["rules"]
        host = urlsplit(cfg["url"]).hostname.removeprefix("www.")
        assert cfg["url"].startswith("https://") and host in manual   # адрес сайта в инструкции — тот же, что в настройках
        if cfg["source"]["type"] == "dom":
            assert cfg["source"]["url"] == cfg["url"] and cfg["source"]["headless"] is False
            [d] = Parser(cfg).parse('{"event":"dom","data":{"item":"AK-47 | Redline","price":"1 250 ₽","case":"C","kind":"case"}}', 1.0)
            assert d.price == 1250 and d.kind == "case"


def test_casebattle_rules(root):
    from drop_pulse.config import load_site
    p = Parser(load_site(root / "sites" / "casebattle.yaml"))
    msg = json.dumps({"ol": 5000, "ld": [
        {"id": 1, "source": 1, "price": 1129.51, "asset": {"name": "StatTrak™ P250 | Красный камень", "rarity": 40, "type": 30},
         "case": {"title": "Алмазный", "slug": "diamond", "threshold": 1725}},
        {"id": 2, "source": 2, "price": 3430, "asset": {"name": "★ Перчатки | Жёлтые полосы", "rarity": 85, "type": 90}},
        {"id": 3, "source": 9, "price": 10, "asset": {"name": "Gift", "rarity": 0}},
    ]}, ensure_ascii=False)
    a, b, c = p.parse(msg, 100.0)
    assert (a.kind, a.case, a.rarity, a.price, a.ts) == ("case", "Алмазный", "restricted", 1129.51, 100.0)
    assert (b.kind, b.case, b.rarity) == ("upgrade", None, "extraordinary")
    assert c.kind == "other"
