import json
import socket
import urllib.request

import pytest

import run
from mposter import launcher


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MPOSTER_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(run.paths, "app_dir", lambda: tmp_path)
    return tmp_path


def test_selftest_passes_and_writes_report(isolated):
    assert run.main(["selftest"]) == 0
    report = (isolated / "selftest.txt").read_text(encoding="utf-8")
    assert report.splitlines()[0].endswith("OK")
    for name in ("imports", "web", "database", "crypto", "server"):
        assert f"ok   {name}" in report


def test_selftest_reports_failure(isolated, monkeypatch):
    monkeypatch.setattr(run.paths, "web_dir", lambda: isolated / "nowhere")
    assert run.main(["selftest"]) == 1
    report = (isolated / "selftest.txt").read_text(encoding="utf-8")
    assert report.splitlines()[0].endswith("FAIL")
    assert "FAIL web" in report


def test_second_start_only_opens_window(isolated, monkeypatch):
    opened = []
    monkeypatch.setattr(launcher, "already_running", lambda port: True)
    monkeypatch.setattr(launcher, "open_app_window", opened.append)
    assert run.main([]) == 0
    assert opened == [f"http://127.0.0.1:{run.PORT}/"]


def test_run_serves_then_exits_when_window_is_gone(isolated, monkeypatch):
    port = free_port()
    seen = []

    def fake_window(url):  # окно открывается, когда сервер уже отвечает
        req = urllib.request.Request(url + "api/ping", headers={"Host": f"127.0.0.1:{port}"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            seen.append(json.loads(resp.read()))

    monkeypatch.setattr(run, "PORT", port)
    monkeypatch.setattr(run, "IDLE_LIMIT", 0.3)
    monkeypatch.setattr(run, "TICK", 0.05)
    monkeypatch.setattr(launcher, "already_running", lambda p: False)
    monkeypatch.setattr(launcher, "open_app_window", fake_window)
    assert run.main([]) == 0
    assert seen and seen[0]["app"] == "multiposter"
    assert (isolated / "data" / "multiposter.log").is_file()
    # программу можно сразу запустить снова: порт свободен, хотя соединения ещё в TIME_WAIT
    from mposter.app import AppContext
    from mposter.server import make_server
    again = AppContext(isolated / "again", open_private=lambda u: None)
    make_server(again, "127.0.0.1", port).server_close()
    again.close()


def test_busy_port_shows_message(isolated, monkeypatch):
    alerts = []
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        monkeypatch.setattr(run, "PORT", busy.getsockname()[1])
        monkeypatch.setattr(run, "alert", alerts.append)
        monkeypatch.setattr(launcher, "already_running", lambda p: False)
        monkeypatch.setattr(launcher, "open_app_window", lambda url: pytest.fail("окно не нужно"))
        assert run.main([]) == 1
    assert len(alerts) == 1 and str(run.PORT) in alerts[0]


def test_selftest_ignores_system_proxy(isolated, monkeypatch):
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    import urllib.request
    monkeypatch.setattr(urllib.request, "_opener", None)  # urlopen кэширует настройки прокси
    assert run.main(["selftest"]) == 0


def test_run_cleans_media_while_running(isolated, monkeypatch):
    from mposter.app import AppContext
    calls = []
    monkeypatch.setattr(AppContext, "clean_media", lambda self, **kw: calls.append(1) or 0)
    monkeypatch.setattr(run, "PORT", free_port())
    monkeypatch.setattr(run, "IDLE_LIMIT", 0.3)
    monkeypatch.setattr(run, "TICK", 0.05)
    monkeypatch.setattr(run, "CLEAN_EVERY", 0.1)
    monkeypatch.setattr(launcher, "already_running", lambda p: False)
    monkeypatch.setattr(launcher, "open_app_window", lambda url: None)
    assert run.main([]) == 0
    assert len(calls) >= 2  # при старте и потом по таймеру
