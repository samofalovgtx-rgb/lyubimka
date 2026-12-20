import sqlite3

from mposter.db import Store


def make(tmp_path):
    return Store(tmp_path / "mp.sqlite3")


def test_account_tokens_encrypted_at_rest(tmp_path):
    s = make(tmp_path)
    acc_id = s.upsert_account("tiktok", 1, external_id="open1", display_name="Ник",
                              access_token="AT-secret", refresh_token="RT-secret",
                              expires_at=100.0)
    raw = sqlite3.connect(tmp_path / "mp.sqlite3").execute(
        "select access_token, refresh_token from accounts where id=?", (acc_id,)).fetchone()
    assert all(v.split(":", 1)[0] in ("plain", "dpapi") for v in raw)
    assert "AT-secret" not in raw[0]
    acc = s.get_account(acc_id)
    assert acc["access_token"] == "AT-secret"
    assert acc["refresh_token"] == "RT-secret"
    assert acc["display_name"] == "Ник"
    assert acc["platform"] == "tiktok" and acc["slot"] == 1


def test_upsert_same_slot_replaces(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("youtube", 2, external_id="UC1", display_name="A")
    b = s.upsert_account("youtube", 2, external_id="UC2", display_name="B")
    assert a == b
    assert s.get_account(a)["external_id"] == "UC2"
    assert s.find_account_by_external("youtube", "UC2")["slot"] == 2
    assert s.find_account_by_external("youtube", "UC1") is None


def test_update_account_encrypts_new_token(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 3, external_id="x", access_token="old")
    s.update_account(a, access_token="new", status="ok")
    assert s.get_account(a)["access_token"] == "new"
    assert s.get_account(a)["status"] == "ok"


def test_mark_interrupted_fails_active_posts(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 1, external_id="x")
    p1 = s.create_post(account_id=a, platform="tiktok", media_path="v.mp4", status="uploading")
    p2 = s.create_post(account_id=a, platform="tiktok", media_path="v.mp4", status="processing")
    p3 = s.create_post(account_id=a, platform="tiktok", media_path="v.mp4", status="published")
    assert s.mark_interrupted() == 2
    assert s.get_post(p1)["status"] == "failed"
    assert s.get_post(p1)["error"] == "Прервано: программа была закрыта"
    assert s.get_post(p2)["status"] == "failed"
    assert s.get_post(p3)["status"] == "published"


def test_next_queued_post_by_platform_oldest_first(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 1, external_id="x")
    y = s.upsert_account("youtube", 1, external_id="y")
    s.create_post(account_id=y, platform="youtube", media_path="v", status="queued")
    p1 = s.create_post(account_id=a, platform="tiktok", media_path="v", status="queued")
    s.create_post(account_id=a, platform="tiktok", media_path="v", status="queued")
    assert s.next_queued_post("tiktok")["id"] == p1
    assert s.next_queued_post("youtube")["platform"] == "youtube"


def test_post_options_json_roundtrip(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 1, external_id="x")
    p = s.create_post(account_id=a, platform="tiktok", media_path="v", status="queued",
                      options={"privacy_level": "SELF_ONLY", "duet": False})
    assert s.get_post(p)["options"] == {"privacy_level": "SELF_ONLY", "duet": False}
    assert s.list_posts()[0]["id"] == p


def test_snapshot_upsert_same_day(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 1, external_id="x")
    s.save_snapshot(a, "2026-12-18", followers=10, views=100, likes=5, videos=2)
    s.save_snapshot(a, "2026-12-19", followers=12, views=150, likes=6, videos=3)
    s.save_snapshot(a, "2026-12-19", followers=13, views=160, likes=7, videos=3)
    snaps = s.snapshots(a, "2026-12-01")
    assert [x["day"] for x in snaps] == ["2026-12-18", "2026-12-19"]
    assert snaps[-1]["followers"] == 13
    assert s.snapshots(a, "2026-12-19")[0]["views"] == 160


def test_replace_videos_and_top(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("youtube", 1, external_id="x")
    s.replace_videos(a, [{"video_id": "v1", "title": "a", "views": 5},
                         {"video_id": "v2", "title": "b", "views": 50}])
    s.replace_videos(a, [{"video_id": "v3", "title": "c", "views": 7, "likes": 1},
                         {"video_id": "v2", "title": "b", "views": 60}])
    top = s.top_videos(a, n=10)
    assert [v["video_id"] for v in top] == ["v2", "v3"]
    assert top[0]["views"] == 60


def test_delete_account_keeps_posts_history(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("tiktok", 1, external_id="x", display_name="N")
    p = s.create_post(account_id=a, platform="tiktok", media_path="v", status="published")
    s.delete_account(a)
    assert s.get_account(a) is None
    assert s.get_post(p)["status"] == "published"


def test_settings(tmp_path):
    s = make(tmp_path)
    assert s.get_setting("k", "d") == "d"
    s.set_setting("k", "v")
    assert s.get_setting("k") == "v"


def test_secret_setting_encrypted(tmp_path):
    s = make(tmp_path)
    s.set_setting("tiktok_client_secret", "S3cr3t", secret=True)
    raw = sqlite3.connect(tmp_path / "mp.sqlite3").execute(
        "select value from settings where key='tiktok_client_secret'").fetchone()[0]
    assert "S3cr3t" not in raw
    assert s.get_setting("tiktok_client_secret", secret=True) == "S3cr3t"


def test_daily_rows_upsert(tmp_path):
    s = make(tmp_path)
    a = s.upsert_account("youtube", 1, external_id="x")
    s.save_daily(a, [{"day": "2026-12-01", "views": 5, "minutes": 2.5, "subs_gained": 1,
                      "subs_lost": 0, "likes": 1}])
    s.save_daily(a, [{"day": "2026-12-01", "views": 6, "minutes": 3, "subs_gained": 1,
                      "subs_lost": 0, "likes": 1},
                     {"day": "2026-12-02", "views": 9, "minutes": 4, "subs_gained": 2,
                      "subs_lost": 1, "likes": 2}])
    rows = s.daily(a, "2026-11-01")
    assert [r["day"] for r in rows] == ["2026-12-01", "2026-12-02"]
    assert rows[0]["views"] == 6


def test_close_releases_database_file(tmp_path):
    store = Store(tmp_path / "x.sqlite3")
    store.set_setting("a", "1")
    store.close()
    (tmp_path / "x.sqlite3").unlink()  # на Windows открытый файл удалить нельзя
    assert not (tmp_path / "x.sqlite3").exists()
    store.close()  # повторный вызов не падает


def test_media_in_use_keeps_active_and_recent_failed(tmp_path):
    s = make(tmp_path)
    for path, status in (("q", "queued"), ("u", "uploading"), ("p", "processing"),
                         ("f", "failed"), ("old", "failed"), ("done", "published"), ("i", "inbox")):
        s.create_post(account_id=1, platform="tiktok", media_path=path, status=status)
    s._exec("update posts set updated_at=0 where media_path='old'")
    assert s.media_in_use(failed_since=1000) == {"q", "u", "p", "f"}


def _undecryptable(monkeypatch):
    """Папку перенесли на другой ПК: DPAPI не может расшифровать старые ключи."""
    from mposter import crypto
    real = crypto.unprotect

    def unprotect(blob):
        if blob and blob.startswith("dpapi:"):
            raise OSError("CryptUnprotectData failed")
        return real(blob)
    monkeypatch.setattr(crypto, "unprotect", unprotect)


def test_undecryptable_tokens_ask_for_reconnect(tmp_path, monkeypatch):
    s = make(tmp_path)
    acc = s.upsert_account("tiktok", 1, external_id="o1", display_name="Ник",
                           access_token="AT", refresh_token="RT", expires_at=0)
    s._exec("update accounts set access_token='dpapi:QUJD', refresh_token='dpapi:QUJD' where id=?", (acc,))
    _undecryptable(monkeypatch)
    [row] = s.list_accounts()
    assert row["display_name"] == "Ник"
    assert row["access_token"] == "" and row["refresh_token"] == ""
    assert row["status"] == "needs_reconnect"


def test_undecryptable_secret_setting_counts_as_missing(tmp_path, monkeypatch):
    s = make(tmp_path)
    s._exec("insert into settings(key, value) values('tiktok_client_secret', 'dpapi:QUJD')")
    _undecryptable(monkeypatch)
    assert s.get_setting("tiktok_client_secret", default=None, secret=True) is None
