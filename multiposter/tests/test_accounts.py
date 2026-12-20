import time

import pytest

from fakes import FakeClients, reconnect_error
from mposter.accounts import AccountService, Clients
from mposter.db import Store
from mposter.errors import ApiError
from mposter.youtube import SCOPES as GOOGLE_SCOPES


@pytest.fixture
def env(tmp_path):
    store = Store(tmp_path / "db.sqlite3")
    clients = FakeClients()
    return store, clients, AccountService(store, clients)


def tokens(expires_in=86400):
    return {"access_token": "AT", "refresh_token": "RT", "expires_at": time.time() + expires_in,
            "refresh_expires_at": None, "scope": GOOGLE_SCOPES, "open_id": "open-1"}


def test_complete_connect_tiktok_saves_profile(env):
    store, clients, svc = env
    acc_id = svc.complete_connect("tiktok", 2, tokens())
    acc = store.get_account(acc_id)
    assert acc["slot"] == 2 and acc["external_id"] == "open-1"
    assert acc["display_name"] == "Ник" and acc["username"] == "nick"
    assert acc["access_token"] == "AT" and acc["status"] == "ok"


def test_complete_connect_youtube_saves_channel(env):
    store, clients, svc = env
    acc_id = svc.complete_connect("youtube", 1, tokens(3600))
    acc = store.get_account(acc_id)
    assert acc["external_id"] == "UC1" and acc["display_name"] == "Канал"
    assert acc["extra"]["uploads_playlist"] == "UU1"
    assert acc["profile_url"] == "https://www.youtube.com/channel/UC1"


def test_duplicate_account_rejected(env):
    store, clients, svc = env
    svc.complete_connect("tiktok", 1, tokens())
    with pytest.raises(ApiError) as exc:
        svc.complete_connect("tiktok", 2, tokens())
    assert exc.value.code == "duplicate"
    assert "слот 1" in exc.value.friendly.lower() or "слоте 1" in exc.value.friendly
    assert store.find_account_by_external("tiktok", "open-1")["slot"] == 1


def test_reconnect_same_slot_allowed(env):
    store, clients, svc = env
    first = svc.complete_connect("tiktok", 1, tokens())
    again = svc.complete_connect("tiktok", 1, tokens())
    assert first == again


def test_valid_token_returns_current_when_fresh(env):
    store, clients, svc = env
    acc_id = svc.complete_connect("tiktok", 1, tokens())
    assert svc.valid_token(acc_id) == "AT"
    assert ("refresh", "RT") not in clients.tt.calls


def test_valid_token_refreshes_when_expiring(env):
    store, clients, svc = env
    acc_id = svc.complete_connect("tiktok", 1, tokens(expires_in=60))
    assert svc.valid_token(acc_id) == "AT-new"
    acc = store.get_account(acc_id)
    assert acc["access_token"] == "AT-new" and acc["refresh_token"] == "RT-new"
    assert acc["expires_at"] > time.time() + 3600


def test_refresh_failure_marks_needs_reconnect(env):
    store, clients, svc = env
    acc_id = svc.complete_connect("tiktok", 1, tokens(expires_in=10))
    clients.tt.refresh_error = reconnect_error()
    with pytest.raises(ApiError) as exc:
        svc.valid_token(acc_id)
    assert exc.value.reconnect
    assert store.get_account(acc_id)["status"] == "needs_reconnect"
    with pytest.raises(ApiError):
        svc.valid_token(acc_id)


def test_clients_without_keys_raise_friendly(tmp_path):
    store = Store(tmp_path / "db.sqlite3")
    with pytest.raises(ApiError) as exc:
        Clients(store).tiktok()
    assert exc.value.code == "no_keys" and "Настройки" in exc.value.friendly
    store.set_setting("google_client_id", "id")
    store.set_setting("google_client_secret", "sec", secret=True)
    assert Clients(store).youtube().client_secret == "sec"


def test_reconnect_slot_with_other_account_refused(env):
    store, clients, svc = env
    first = svc.complete_connect("tiktok", 1, tokens())
    clients.tt.user = {**clients.tt.user, "open_id": "open-2", "display_name": "Другой"}
    with pytest.raises(ApiError) as exc:
        svc.complete_connect("tiktok", 1, {**tokens(), "open_id": "open-2"})
    assert exc.value.code == "slot_taken"
    assert "Ник" in exc.value.friendly and "Отключи" in exc.value.friendly
    acc = store.get_account(first)
    assert acc["external_id"] == "open-1" and acc["display_name"] == "Ник"


def test_youtube_connect_without_all_permissions_refused(env):
    store, clients, svc = env
    partial = " ".join(s for s in GOOGLE_SCOPES.split() if "analytics" not in s)
    with pytest.raises(ApiError) as exc:
        svc.complete_connect("youtube", 1, {**tokens(), "scope": partial})
    assert exc.value.code == "scope_missing"
    assert "галочк" in exc.value.friendly
    assert store.list_accounts() == []
    assert ("channel", "AT") not in clients.yt.calls
