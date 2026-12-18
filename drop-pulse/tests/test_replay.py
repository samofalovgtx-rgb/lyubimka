"""Сквозной прогон: запись fixtures → парсер → SQLite, без сети."""
import json

from drop_pulse.feed import pump
from drop_pulse.main import main
from drop_pulse.parse import Parser
from drop_pulse.sources.replay import ReplaySource, read_meta
from drop_pulse.store import Store


async def test_example_fixture_replay(root, example_cfg):
    path = root / "fixtures" / "example.jsonl"
    assert read_meta(path)["scrubbed"] is True
    store = Store()
    n = await pump(ReplaySource(path, speed=0), Parser(example_cfg), store)
    drops = store.drops("example")
    assert n == len(drops) == 7  # повтор дропа id=3 после переподключения отброшен
    assert [d.kind for d in drops].count("case") == 5
    assert drops == sorted(drops, key=lambda d: d.ts)
    # В записи нет ников и steamid.
    text = path.read_text(encoding="utf-8")
    assert "7656119" not in text and "nick" not in text.lower()


def test_cli_replay(root, tmp_path, capsys):
    db = tmp_path / "r.db"
    rc = main(["replay", "--site", str(root / "sites/example.yaml"), "--file", str(root / "fixtures/example.jsonl"),
               "--speed", "0", "--db", str(db)])
    assert rc == 0
    out = " ".join(capsys.readouterr().out.split())
    assert "AK-47 | Redline" in out and "новых событий 7" in out
    rc = main(["report", "--site", str(root / "sites/example.yaml"), "--db", str(db)])
    assert rc == 0


async def test_record_writes_scrubbed(tmp_path, example_cfg):
    from drop_pulse.model import RawMessage
    from drop_pulse.record import record

    class Fake:
        async def messages(self):
            yield RawMessage(1.0, '42["live-drop",{"id":1,"user":{"name":"Nick"},"item":{"name":"A"}}]')
            yield RawMessage(2.0, '42["online",{"count":5}]')

    out = tmp_path / "f.jsonl"
    res = await record(example_cfg, Fake(), out, minutes=0.05)
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert lines[0]["meta"]["scrubbed"] is True
    assert len(lines) == 3 and "Nick" not in out.read_text(encoding="utf-8")
    assert res["drops"] == {"case": 1}


async def test_casebattle_real_fixture(root):
    """25 минут настоящей ленты case-battle (2026-12-18), без сети."""
    from collections import Counter

    from drop_pulse.config import load_site
    from drop_pulse.sources.replay import open_text

    path = root / "fixtures" / "casebattle.jsonl.gz"
    cfg = load_site(root / "sites" / "casebattle.yaml")
    parser = Parser(cfg)
    store = Store()
    n = await pump(ReplaySource(path, speed=0), parser, store)
    drops = store.drops("casebattle")
    assert n == len(drops) == 8887 and parser.bad_items == 0
    kinds = Counter(d.kind for d in drops)
    assert kinds == {"upgrade": 5008, "case": 3680, "contract": 189, "other": 10}
    assert all(d.case for d in drops if d.kind == "case") and all(d.price is not None for d in drops)
    with open_text(path) as f:
        text = f.read()
    assert '"user"' not in text and "steamID" not in text
