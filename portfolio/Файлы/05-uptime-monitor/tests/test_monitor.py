"""The whole loop on localhost: checks -> SQLite -> state machine -> alerts."""

import asyncio
import io
import json
from datetime import datetime, timedelta, timezone

import aiohttp
import pytest
from conftest import FakeNotifier, make_config, make_service

from uptime.config import ConfigError, load_config, parse_config
from uptime.runner import Console, Monitor
from uptime.storage import Storage


def make_monitor(tmp_path, services, clock=None):
    cfg = make_config(services)
    storage = Storage(tmp_path / "test.db")
    notifier = FakeNotifier()
    console = Console(cfg, stream=io.StringIO())
    kwargs = {"clock": clock} if clock else {}
    return Monitor(cfg, storage, notifier, console, **kwargs), storage, notifier, console


def test_down_and_recovery_alerts_and_incident(tmp_path, server):
    server.routes["/checkout"] = (200, "Оплатити", 0)
    service = make_service(url=server.url("/checkout"), keyword="Оплатити", fail_threshold=2)
    monitor, storage, notifier, console = make_monitor(tmp_path, [service])

    async def scenario():
        await monitor.run_once()                       # ok
        server.routes["/checkout"] = (503, "down", 0)
        await monitor.run_once()                       # fail 1/2, no alert yet
        assert notifier.sent == []
        await monitor.run_once()                       # fail 2/2 -> DOWN alert
        await monitor.run_once()                       # still down, no repeat
        server.routes["/checkout"] = (200, "Оплатити", 0)
        await monitor.run_once()                       # recovery alert

    asyncio.run(scenario())
    assert len(notifier.sent) == 2
    assert notifier.sent[0].startswith("🔴 НЕ ПРАЦЮЄ: Сторінка оплати\nЩо сталося: HTTP 503 (очікувався 200)")
    assert "(2 перевірки поспіль)" in notifier.sent[0]
    assert notifier.sent[1].startswith("🟢 ЗНОВУ ПРАЦЮЄ: Сторінка оплати")
    assert "Тривалість простою:" in notifier.sent[1]

    incidents = storage.incidents_since(datetime.now(timezone.utc) - timedelta(hours=1))
    assert len(incidents) == 1 and incidents[0].ended_at is not None
    rows = storage.checks_between(service.name, datetime.now(timezone.utc) - timedelta(hours=1), datetime.now(timezone.utc))
    assert [r.ok for r in rows] == [True, False, False, False, True]
    out = console.stream.getvalue()
    assert "FAIL" in out and "DOWN" in out and "[1/2]" in out


def test_checks_run_concurrently(tmp_path, server):
    for i in range(4):
        server.routes[f"/s{i}"] = (200, "ok", 0.4)
    services = [make_service(name=f"S{i}", url=server.url(f"/s{i}")) for i in range(4)]
    monitor, *_ = make_monitor(tmp_path, services)
    loop_time = asyncio.run(_timed(monitor.run_once()))
    assert loop_time < 1.2  # four 0.4 s responses in parallel, not 1.6 s in a row


async def _timed(coro):
    start = asyncio.get_running_loop().time()
    await coro
    return asyncio.get_running_loop().time() - start


def test_state_survives_between_runs(tmp_path, server):
    """--once mode (cron): the failure streak is kept in SQLite between runs."""
    server.routes["/"] = (500, "err", 0)
    service = make_service(url=server.url("/"), fail_threshold=2)
    first, storage, notifier, _ = make_monitor(tmp_path, [service])
    asyncio.run(first.run_once())
    storage.close()
    second, storage2, notifier2, _ = make_monitor(tmp_path, [service])
    asyncio.run(second.run_once())
    assert notifier.sent == []
    assert len(notifier2.sent) == 1 and "HTTP 500" in notifier2.sent[0]


def test_cert_warning_sent_once_per_day(tmp_path, tls_server):
    tls_server.routes["/api"] = (200, "ok", 0)
    service = make_service(
        name="API каталогу", url=tls_server.url("/api", host="localhost"), ca_file=tls_server.ca_file, cert_warn_days=14
    )
    monitor, storage, notifier, console = make_monitor(tmp_path, [service])

    async def scenario():
        await monitor.run_once()
        await monitor.run_once()

    asyncio.run(scenario())
    assert len(notifier.sent) == 1
    assert notifier.sent[0].startswith("🟡 СЕРТИФІКАТ: API каталогу")
    assert "через 9 дн." in notifier.sent[0]
    assert "TLS: 9 дн." in console.stream.getvalue()


def test_status_page_written(tmp_path, server):
    server.routes["/"] = (200, "ok", 0)
    service = make_service(name="Сайт магазину", url=server.url("/"))
    monitor, storage, *_ = make_monitor(tmp_path, [service])
    monitor.status_page = tmp_path / "status.html"
    asyncio.run(monitor.run_once())
    html = monitor.status_page.read_text(encoding="utf-8")
    assert "Усі сервіси працюють" in html
    assert "Сайт магазину" in html
    assert html.count('class="d d-') == 90


def test_load_config_examples():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for name in ("sites.json", "demo/sites.demo.json"):
        cfg = load_config(root / name)
        assert len(cfg.services) == 5
    demo = load_config(root / "demo/sites.demo.json")
    api = next(s for s in demo.services if s.is_https)
    assert api.ca_file and api.ca_file.endswith("demo-ca.pem")


@pytest.mark.parametrize(
    "services, message",
    [
        ([], "жодного сервісу"),
        ([{"name": "A", "url": "ftp://x"}], "http://"),
        ([{"name": "A", "url": "http://x"}, {"name": "A", "url": "http://y"}], "назви мають бути різні"),
        ([{"name": "A", "url": "http://x", "timeout": 0}], "timeout"),
        ([{"name": "A", "url": "http://x", "expected_status": "abc"}], "expected_status"),
        ([{"name": "A", "url": "http://"}], "немає адреси сайту"),
        ([{"name": "A", "url": "http://x", "interval": "nan"}], "interval"),
        ([{"name": "A", "url": "http://x", "fail_threshold": 0.5}], "fail_threshold має бути цілим"),
        ([{"name": "A", "url": "http://x", "cert_warn_days": "скоро"}], "cert_warn_days має бути цілим"),
    ],
)
def test_config_errors(services, message, tmp_path):
    with pytest.raises(ConfigError, match=message):
        parse_config({"services": services}, tmp_path)


@pytest.mark.parametrize(
    "extra, message",
    [
        ({"defaults": "60"}, "defaults"),
        ({"page": "Обжар"}, "page"),
        ({"lang": "de"}, "lang"),
        ({"timezone": "Europe/Kiyv"}, "невідомий часовий пояс"),
    ],
)
def test_config_errors_outside_services(extra, message, tmp_path):
    with pytest.raises(ConfigError, match=message):
        parse_config({"services": [{"name": "A", "url": "http://x"}], **extra}, tmp_path)


def test_config_file_with_bom_or_wrong_encoding(tmp_path):
    """Notepad on Windows can save UTF-8 with a BOM, or the old ANSI code page."""
    text = json.dumps({"services": [{"name": "Сайт", "url": "https://shop.example.com/"}]}, ensure_ascii=False)
    with_bom = tmp_path / "bom.json"
    with_bom.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    assert load_config(with_bom).services[0].name == "Сайт"
    ansi = tmp_path / "ansi.json"
    ansi.write_bytes(text.encode("cp1251"))
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(ansi)


def test_page_write_error_does_not_stop_the_monitor(tmp_path, server):
    server.routes["/"] = (200, "ok", 0)
    monitor, storage, _, console = make_monitor(tmp_path, [make_service(url=server.url("/"))])
    monitor.status_page = tmp_path / "status.html"
    monitor.status_page.mkdir()  # a folder in place of the file: the write fails
    results = asyncio.run(monitor.run_once())
    assert results[0].ok and monitor.page_written is False
    assert "Не вдалося записати сторінку статусу" in console.stream.getvalue()


def test_yaml_config(tmp_path):
    pytest.importorskip("yaml")
    path = tmp_path / "sites.yaml"
    path.write_text("services:\n  - name: Сайт\n    url: https://shop.example.com/\n    keyword: Кава\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.services[0].keyword == "Кава"
    assert cfg.services[0].fail_threshold == 3


def test_monitor_cli_once_with_mocked_telegram(tmp_path, server, monkeypatch, capsys):
    """monitor.py --once with a token set: Telegram goes through the replaceable post function."""
    import monitor as cli
    import uptime.alerts as alerts

    sent = []

    async def fake_post(url, payload, timeout):
        sent.append(payload["text"])
        return 200, "{}"

    monkeypatch.setattr(alerts, "aiohttp_post", fake_post)
    server.routes["/"] = (503, "down", 0)
    cfg_path = tmp_path / "sites.json"
    cfg_path.write_text(json.dumps({"services": [{"name": "Сайт", "url": server.url("/"), "fail_threshold": 1}]}), encoding="utf-8")
    env = tmp_path / "missing.env"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:TEST")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    code = cli.main(["--config", str(cfg_path), "--db", str(tmp_path / "m.db"), "--env", str(env), "--once", "--color", "never"])
    out = capsys.readouterr().out
    assert code == 1
    assert "Telegram: увімкнено (чат 42)" in out
    assert len(sent) == 1 and sent[0].startswith("🔴 НЕ ПРАЦЮЄ: Сайт")
