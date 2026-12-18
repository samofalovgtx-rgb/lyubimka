import json

from drop_pulse.model import Drop
from drop_pulse.scrub import Scrubber
from drop_pulse.store import Store


def test_scrub_socketio_frame(example_cfg):
    s = Scrubber(example_cfg)
    raw = '42["live-drop",' + json.dumps({
        "id": 5,
        "user": {"name": "Vasya", "avatar": "https://avatars.steamstatic.com/a.jpg"},
        "userId": 123, "steamid": "76561198000000001", "nickname": "Vasya",
        "item": {"name": "AWP | Asiimov", "price": 5000, "owner_steam": "76561198000000002"},
        "note": "profile https://steamcommunity.com/profiles/76561198000000003",
    }, ensure_ascii=False) + "]"
    out = s.scrub_text(raw)
    assert out.startswith('42["live-drop",')
    assert "Vasya" not in out and "7656119" not in out and "steamcommunity" not in out
    assert "AWP | Asiimov" in out and '"price":5000' in out and '"id":5' in out
    assert "userId" not in out


def test_scrub_keep_keys(make_cfg):
    s = Scrubber(make_cfg({"keep_keys": ["user_count"]}))
    assert json.loads(s.scrub_text('{"user_count": 10, "user": "x"}')) == {"user_count": 10}


def test_scrub_non_json_untouched(example_cfg):
    assert Scrubber(example_cfg).scrub_text("2") == "2"


def test_store_dedup_by_uid():
    st = Store()
    a = Drop(1.0, "s", "case", "C", "I", 1.0, None, "u1")
    b = Drop(2.0, "s", "case", "C", "I", 1.0, None, None)
    assert st.add_drops([a, b]) == [a, b]
    assert st.add_drops([a, b]) == [b]  # без uid — не дедуплицируется
    assert st.count("s") == 3
    assert [d.ts for d in st.drops("s", since=1.5)] == [2.0, 2.0]
