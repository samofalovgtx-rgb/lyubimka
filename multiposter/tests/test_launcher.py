from mposter import launcher


def test_open_private_uses_edge_inprivate(monkeypatch):
    started = []
    monkeypatch.setattr(launcher, "find_browser", lambda: ("edge", "C:/Edge/msedge.exe"))
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, **kw: started.append(args))
    launcher.open_private("https://auth/x")
    assert started == [["C:/Edge/msedge.exe", "--inprivate", "--new-window", "https://auth/x"]]


def test_open_private_chrome_incognito(monkeypatch):
    started = []
    monkeypatch.setattr(launcher, "find_browser", lambda: ("chrome", "/c/chrome"))
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, **kw: started.append(args))
    launcher.open_private("https://auth/x")
    assert started == [["/c/chrome", "--incognito", "--new-window", "https://auth/x"]]


def test_open_app_window_falls_back_to_default_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(launcher, "find_browser", lambda: (None, None))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url))
    launcher.open_app_window("http://127.0.0.1:47321/")
    assert opened == ["http://127.0.0.1:47321/"]


def test_open_app_window_edge_app_mode(monkeypatch):
    started = []
    monkeypatch.setattr(launcher, "find_browser", lambda: ("edge", "msedge"))
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, **kw: started.append(args))
    launcher.open_app_window("http://127.0.0.1:47321/")
    assert started[0][0] == "msedge"
    assert "--app=http://127.0.0.1:47321/" in started[0]


def test_already_running_false_when_nothing_listens():
    assert launcher.already_running(1) is False


def test_already_running_ignores_system_proxy(monkeypatch, tmp_path):
    """VPN/прокси в системе не должны мешать говорить со своим же сервером на 127.0.0.1."""
    import threading
    from fakes import FakeClients
    from mposter.app import AppContext
    from mposter.server import make_server
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    import urllib.request
    monkeypatch.setattr(urllib.request, "_opener", None)  # urlopen кэширует настройки прокси
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=lambda u: None)
    srv = make_server(ctx, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        assert launcher.already_running(srv.server_address[1]) is True
    finally:
        srv.shutdown()
        srv.server_close()
        ctx.close()
