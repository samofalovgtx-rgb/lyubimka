import json
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import pytest

from fakes import FakeClients
from mposter.app import AppContext
from mposter.server import make_server


@pytest.fixture
def srv(tmp_path):
    opened = []
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=opened.append)
    server = make_server(ctx, "127.0.0.1", 0)
    t = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    t.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield ctx, base, opened
    server.shutdown()
    server.server_close()


def call(base, method, path, body=None, token=None, headers=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method=method)
    if token:
        req.add_header("X-MP-Token", token)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def test_ping(srv):
    ctx, base, _ = srv
    status, body = call(base, "GET", "/api/ping")
    assert status == 200 and json.loads(body)["app"] == "multiposter"


def test_index_has_token(srv):
    ctx, base, _ = srv
    status, body = call(base, "GET", "/")
    assert status == 200 and ctx.token in body and "{{MP_TOKEN}}" not in body


def test_post_without_token_rejected(srv):
    ctx, base, _ = srv
    status, _ = call(base, "POST", "/api/settings", {"tiktok_client_key": "x"})
    assert status == 403


def test_bad_host_rejected(srv):
    ctx, base, _ = srv
    status, _ = call(base, "GET", "/api/state", headers={"Host": "evil.example"})
    assert status == 403


def test_state_hides_tokens_and_secrets(srv):
    ctx, base, _ = srv
    ctx.store.upsert_account("tiktok", 2, external_id="o", display_name="Ник",
                             access_token="SECRET-AT", refresh_token="SECRET-RT", expires_at=1)
    call(base, "POST", "/api/settings", {"tiktok_client_key": "ck", "tiktok_client_secret": "CS!",
                                         "google_client_id": "gid",
                                         "google_client_secret": "GS!"}, token=ctx.token)
    status, body = call(base, "GET", "/api/state")
    assert status == 200
    assert "SECRET" not in body and "CS!" not in body and "GS!" not in body
    state = json.loads(body)
    assert len(state["slots"]["tiktok"]) == 5 and len(state["slots"]["youtube"]) == 5
    assert state["slots"]["tiktok"][1]["account"]["display_name"] == "Ник"
    assert state["slots"]["tiktok"][0]["account"] is None
    assert state["settings"]["tiktok_client_key"] == "ck"
    assert state["settings"]["has_tiktok_secret"] is True
    assert state["settings"]["redirect_uri"] == "http://127.0.0.1:47321/callback/"


def test_settings_blank_secret_keeps_old(srv):
    ctx, base, _ = srv
    call(base, "POST", "/api/settings", {"google_client_secret": "keep"}, token=ctx.token)
    call(base, "POST", "/api/settings", {"google_client_secret": "", "google_client_id": "id2"},
         token=ctx.token)
    assert ctx.store.get_setting("google_client_secret", secret=True) == "keep"
    assert ctx.store.get_setting("google_client_id") == "id2"


def test_media_upload_streams_to_file(srv):
    ctx, base, _ = srv
    payload = b"\x00\x01" * (3 * 1024 * 1024)
    status, body = call(base, "PUT", "/api/media", raw=payload, token=ctx.token,
                        headers={"X-Filename": quote("Моё видео.MP4")})
    assert status == 200
    info = json.loads(body)
    assert info["size"] == len(payload) and info["name"] == "Моё видео.MP4"
    assert (ctx.media_dir / info["media_id"]).read_bytes() == payload


def test_media_rejects_unknown_extension(srv):
    ctx, base, _ = srv
    status, body = call(base, "PUT", "/api/media", raw=b"x", token=ctx.token,
                        headers={"X-Filename": "virus.exe"})
    assert status == 400 and "формат" in json.loads(body)["error"]


def test_publish_validation_400(srv):
    ctx, base, _ = srv
    status, body = call(base, "POST", "/api/publish", {"account_ids": []}, token=ctx.token)
    assert status == 400
    assert "Выбери видео." in json.loads(body)["errors"]


def test_publish_rejects_path_traversal(srv):
    ctx, base, _ = srv
    status, body = call(base, "POST", "/api/publish", {"media_id": "../../db.sqlite3",
                                                       "account_ids": [1]}, token=ctx.token)
    assert status == 400 and "Выбери видео." in json.loads(body)["errors"]


def test_publish_enqueues(srv):
    ctx, base, _ = srv
    acc = ctx.store.upsert_account("youtube", 1, external_id="UC1", display_name="Канал",
                                   access_token="t", expires_at=time.time() + 3600)
    _, body = call(base, "PUT", "/api/media", raw=b"x" * 10, token=ctx.token,
                   headers={"X-Filename": "a.mp4"})
    media_id = json.loads(body)["media_id"]
    status, body = call(base, "POST", "/api/publish", {
        "media_id": media_id, "media_name": "a.mp4", "account_ids": [acc], "caption": "c",
        "hashtags": "", "yt_title": "T",
        "youtube": {"privacy": "private", "made_for_kids": False, "category": "22"}},
        token=ctx.token)
    assert status == 200, body
    [pid] = json.loads(body)["post_ids"]
    post = ctx.store.get_post(pid)
    assert post["status"] == "queued" and post["media_path"].endswith(media_id)
    status, body = call(base, "GET", "/api/posts")
    assert json.loads(body)["posts"][0]["id"] == pid


def test_connect_opens_private_window(srv):
    ctx, base, opened = srv
    status, body = call(base, "POST", "/api/connect", {"platform": "tiktok", "slot": 3},
                        token=ctx.token)
    assert status == 200
    url = json.loads(body)["auth_url"]
    assert opened == [url] and url.startswith("https://auth.example/tiktok")


def test_connect_rejects_bad_slot(srv):
    ctx, base, _ = srv
    status, _ = call(base, "POST", "/api/connect", {"platform": "tiktok", "slot": 6},
                     token=ctx.token)
    assert status == 400


def test_callback_unknown_state_shows_error(srv):
    ctx, base, _ = srv
    status, body = call(base, "GET", "/callback/?code=abc&state=nope")
    assert status == 400 and "устарела" in body


def test_callback_provider_error_shows_message(srv):
    ctx, base, _ = srv
    state, _ = ctx.pending.start("tiktok", 1)
    status, body = call(base, "GET", f"/callback/?error=access_denied&state={state}")
    assert status == 400 and "отменён" in body


def test_callback_completes_connect(srv):
    ctx, base, _ = srv
    state, verifier = ctx.pending.start("tiktok", 4)
    status, body = call(base, "GET", f"/callback/?code=CODE1&state={state}&scopes=x")
    assert status == 200 and "подключён" in body
    assert "Закрой это окно" in body  # окна InPrivate делят вход: открытое окно подставит этот аккаунт
    acc = ctx.store.find_account_by_external("tiktok", "open-1")
    assert acc["slot"] == 4 and acc["access_token"] == "AT-CODE1"
    ex = next(c for c in ctx.clients.tt.calls if c[0] == "exchange_code")
    assert ex[2] == "http://127.0.0.1:47321/callback/" and ex[3] == verifier


def test_disconnect(srv):
    ctx, base, _ = srv
    acc = ctx.store.upsert_account("tiktok", 1, external_id="o", display_name="N")
    status, _ = call(base, "POST", f"/api/accounts/{acc}/disconnect", {}, token=ctx.token)
    assert status == 200 and ctx.store.get_account(acc) is None


def test_heartbeat_resets_idle(srv):
    ctx, base, _ = srv
    ctx.last_beat -= 100
    assert ctx.idle_seconds() > 90
    call(base, "POST", "/api/heartbeat", {}, token=ctx.token)
    assert ctx.idle_seconds() < 5


def test_should_exit_waits_for_active_posts(tmp_path):
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=lambda u: None)
    ctx.last_beat -= 1000
    assert ctx.should_exit(idle_limit=60) is True
    ctx.store.create_post(account_id=1, platform="tiktok", media_path="x", status="uploading")
    assert ctx.should_exit(idle_limit=60) is False


def test_context_close_releases_database(tmp_path):
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=lambda u: None)
    ctx.close()
    (tmp_path / "multiposter.sqlite3").unlink()  # на Windows открытую базу не удалить


def test_clean_media_removes_finished_and_abandoned_files(tmp_path):
    import os
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=lambda u: None)
    now = time.time()
    names = {"done": "a" * 32 + ".mp4", "busy": "b" * 32 + ".mp4", "fresh": "c" * 32 + ".mp4",
             "retry": "d" * 32 + ".mp4", "stale": "e" * 32 + ".mp4"}
    for key, name in names.items():
        (ctx.media_dir / name).write_bytes(b"x")
        os.utime(ctx.media_dir / name, (now - 7 * 3600, now - 7 * 3600))
    os.utime(ctx.media_dir / names["fresh"], (now, now))  # только что загружен, ещё не опубликован
    store = ctx.store
    store.create_post(account_id=1, platform="tiktok", media_path=str(ctx.media_dir / names["done"]), status="published")
    store.create_post(account_id=1, platform="youtube", media_path=str(ctx.media_dir / names["busy"]), status="uploading")
    store.create_post(account_id=1, platform="tiktok", media_path=str(ctx.media_dir / names["retry"]), status="failed")
    stale = store.create_post(account_id=1, platform="tiktok", media_path=str(ctx.media_dir / names["stale"]), status="failed")
    store._exec("update posts set updated_at=? where id=?", (now - 8 * 86400, stale))
    assert ctx.clean_media(now=now) == 2  # «done» и «stale»
    left = sorted(p.name for p in ctx.media_dir.iterdir())
    assert left == sorted([names["busy"], names["fresh"], names["retry"]])
    ctx.close()


def test_server_restarts_on_same_port_right_after_shutdown(tmp_path):
    """Закрыли программу и сразу открыли снова — порт не должен считаться занятым."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ctx = AppContext(tmp_path, clients=FakeClients(), open_private=lambda u: None)
    srv = make_server(ctx, "127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    for _ in range(5):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/ping",
                                     headers={"Host": f"127.0.0.1:{port}"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            resp.read()
    srv.shutdown()
    srv.server_close()
    again = make_server(ctx, "127.0.0.1", port)
    again.server_close()
    ctx.close()


def test_static_types_do_not_depend_on_windows_registry(srv, monkeypatch):
    """В реестре Windows .js бывает записан как text/plain — тогда Edge не запустит скрипт."""
    import mimetypes
    monkeypatch.setattr(mimetypes, "guess_type", lambda *a, **k: ("text/plain", None))
    base = srv[1]
    for path, ctype in (("/app.js", "text/javascript; charset=utf-8"),
                        ("/style.css", "text/css; charset=utf-8"),
                        ("/", "text/html; charset=utf-8"),
                        ("/fonts/golos-latin.woff2", "font/woff2")):
        with urllib.request.urlopen(urllib.request.Request(base + path), timeout=5) as resp:
            assert resp.headers["Content-Type"] == ctype, path


def test_pages_cannot_be_framed_by_other_sites(srv):
    with urllib.request.urlopen(srv[1] + "/", timeout=5) as resp:
        assert resp.headers["X-Frame-Options"] == "DENY"
