import datetime as dt
import time

import pytest

from fakes import FakeClients, reconnect_error
from mposter.accounts import AccountService
from mposter.analytics import Analytics
from mposter.db import Store

TODAY = dt.date(2026, 12, 19)


@pytest.fixture
def env(tmp_path):
    store = Store(tmp_path / "db.sqlite3")
    clients = FakeClients()
    svc = AccountService(store, clients)
    tt = store.upsert_account("tiktok", 1, external_id="open-1", display_name="Старый ник",
                              username="nick", access_token="AT", refresh_token="RT",
                              expires_at=time.time() + 86400)
    yt = store.upsert_account("youtube", 2, external_id="UC1", display_name="Канал",
                              access_token="YAT", refresh_token="YRT",
                              expires_at=time.time() + 3600, extra={"uploads_playlist": "UU1"})
    an = Analytics(store, svc, clients, today=lambda: TODAY)
    return store, clients, an, tt, yt


def test_refresh_tiktok_snapshot_and_videos(env):
    store, clients, an, tt, yt = env
    result = an.refresh_all()
    assert result["errors"] == [] and result["updated"] == 2
    [snap] = store.snapshots(tt, "2026-01-01")
    assert snap["day"] == "2026-12-19"
    assert (snap["followers"], snap["likes"], snap["videos"], snap["views"]) == (120, 900, 3, 150)
    top = store.top_videos(tt)
    assert [v["video_id"] for v in top] == ["1", "2"]
    assert top[1]["title"] == "Описание"
    assert store.get_account(tt)["display_name"] == "Ник"


def test_refresh_youtube_snapshot_daily_and_videos(env):
    store, clients, an, tt, yt = env
    an.refresh_all()
    [snap] = store.snapshots(yt, "2026-01-01")
    assert (snap["followers"], snap["views"], snap["videos"], snap["likes"]) == (300, 5000, 12, 4)
    assert [d["day"] for d in store.daily(yt, "2026-01-01")] == ["2026-12-15", "2026-12-18"]
    assert store.top_videos(yt)[0]["video_id"] == "v1"


def test_refresh_all_continues_after_one_error(env):
    store, clients, an, tt, yt = env
    store.update_account(tt, expires_at=time.time() - 10)
    clients.tt.refresh_error = reconnect_error()
    result = an.refresh_all()
    assert result["updated"] == 1
    assert len(result["errors"]) == 1
    assert result["errors"][0]["account_id"] == tt
    assert "Переподключи" in result["errors"][0]["error"]
    assert store.snapshots(yt, "2026-01-01")
    assert store.get_account(tt)["status"] == "needs_reconnect"


def test_refresh_if_stale(env):
    store, clients, an, tt, yt = env
    assert an.refresh_if_stale(hours=3) is True
    calls = len(clients.yt.calls)
    assert an.refresh_if_stale(hours=3) is False
    assert len(clients.yt.calls) == calls


def test_overview_delta7(env):
    store, clients, an, tt, yt = env
    store.save_snapshot(tt, "2026-12-10", followers=90, views=100, likes=800, videos=2)
    store.save_snapshot(tt, "2026-12-12", followers=100, views=120, likes=850, videos=2)
    an.refresh_all()
    ov = an.overview()
    row = next(a for a in ov["accounts"] if a["id"] == tt)
    assert row["followers"] == 120
    assert row["followers_delta7"] == 20
    assert row["views_delta7"] == 30
    assert row["delta_days"] == 7
    yrow = next(a for a in ov["accounts"] if a["id"] == yt)
    assert yrow["followers_delta7"] == 4
    assert yrow["views_delta7"] == 30
    assert ov["totals"]["followers"] == 420
    assert ov["totals"]["followers_delta7"] == 24
    assert ov["totals"]["views"] == 5150
    assert ov["updated_at"]


def test_overview_delta_uses_earliest_when_younger_than_week(env):
    store, clients, an, tt, yt = env
    store.save_snapshot(tt, "2026-12-17", followers=110, views=140, likes=880, videos=3)
    an.refresh_all()
    row = next(a for a in an.overview()["accounts"] if a["id"] == tt)
    assert row["followers_delta7"] == 10
    assert row["delta_days"] == 2


def test_overview_without_data(env):
    store, clients, an, tt, yt = env
    ov = an.overview()
    assert ov["totals"]["followers"] == 0
    assert all(a["followers"] is None for a in ov["accounts"])
    assert ov["updated_at"] is None


def test_detail(env):
    store, clients, an, tt, yt = env
    an.refresh_all()
    d = an.detail(yt)
    assert d["account"]["id"] == yt and "access_token" not in d["account"]
    assert d["series"][-1]["followers"] == 300
    assert d["daily"][0]["day"] == "2026-12-15"
    assert d["top"][0]["video_id"] == "v1"


def test_youtube_without_analytics_permission_stays_connected(env):
    from mposter.errors import ApiError
    store, clients, an, tt, yt = env

    def no_permission(*a, **k):
        raise ApiError("insufficientPermissions", "scope", "нет разрешения", reconnect=True)
    clients.yt.daily_report = no_permission
    an.refresh_account(store.get_account(yt))
    assert store.get_account(yt)["status"] == "ok"
    assert store.snapshots(yt, "2000-01-01")
