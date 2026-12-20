import time

import pytest

from fakes import FakeClients
from mposter import publisher
from mposter.accounts import AccountService
from mposter.db import Store
from mposter.errors import ApiError
from mposter.publisher import Publisher, validate


@pytest.fixture
def env(tmp_path):
    store = Store(tmp_path / "db.sqlite3")
    clients = FakeClients()
    svc = AccountService(store, clients)
    tt = store.upsert_account("tiktok", 1, external_id="open-1", display_name="Ник",
                              username="nick", access_token="AT", refresh_token="RT",
                              expires_at=time.time() + 86400,
                              profile_url="https://www.tiktok.com/@nick")
    yt = store.upsert_account("youtube", 1, external_id="UC1", display_name="Канал",
                              access_token="YAT", refresh_token="YRT",
                              expires_at=time.time() + 3600)
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"v" * 2048)
    pub = Publisher(store, svc, clients, poll_interval=0, poll_timeout=1)
    return store, clients, pub, tt, yt, video


def form(video, ids, **over):
    f = {"media_path": str(video), "media_name": "clip.mp4", "duration": 30.0,
         "account_ids": ids, "caption": "Смотри до конца 🔥", "hashtags": "#тест, shorts",
         "yt_title": "Моё видео",
         "tiktok": {"mode": "direct", "privacy_level": "PUBLIC_TO_EVERYONE",
                    "allow_comment": True, "allow_duet": False, "allow_stitch": False,
                    "commercial": False, "brand_organic": False, "brand_content": False},
         "youtube": {"privacy": "public", "made_for_kids": False, "category": "22"}}
    f.update(over)
    return f


def accounts(store):
    return store.list_accounts()


def test_validate_ok(env):
    store, clients, pub, tt, yt, video = env
    assert validate(form(video, [tt, yt]), accounts(store)) == []


def test_validate_requires_media_and_accounts(env):
    store, *_ , video = env
    errs = validate(form(video, [], media_path=""), accounts(store))
    assert "Выбери видео." in errs
    assert "Отметь хотя бы один аккаунт." in errs


def test_validate_tiktok_requires_privacy_choice(env):
    store, clients, pub, tt, yt, video = env
    f = form(video, [tt])
    f["tiktok"]["privacy_level"] = ""
    assert "Выбери, кто увидит видео в TikTok." in validate(f, accounts(store))
    f["tiktok"]["mode"] = "inbox"
    assert validate(f, accounts(store)) == []


def test_validate_branded_content_not_private(env):
    store, clients, pub, tt, yt, video = env
    f = form(video, [tt])
    f["tiktok"].update(privacy_level="SELF_ONLY", commercial=True, brand_content=True)
    assert any("Брендированный" in e for e in validate(f, accounts(store)))


def test_validate_commercial_needs_type(env):
    store, clients, pub, tt, yt, video = env
    f = form(video, [tt])
    f["tiktok"]["commercial"] = True
    assert any("тип коммерческого" in e for e in validate(f, accounts(store)))


def test_validate_caption_utf16_limit(env):
    store, clients, pub, tt, yt, video = env
    f = form(video, [tt], caption="🔥" * 1100, hashtags="")
    assert validate(f, accounts(store)) == []
    f = form(video, [tt], caption="🔥" * 1101, hashtags="")
    assert any("2200" in e for e in validate(f, accounts(store)))


def test_validate_youtube_title_and_kids(env):
    store, clients, pub, tt, yt, video = env
    f = form(video, [yt], yt_title="")
    f["youtube"]["made_for_kids"] = None
    errs = validate(f, accounts(store))
    assert "Укажи название для YouTube." in errs
    assert any("для детей" in e for e in errs)


def test_validate_rejects_reconnect_account(env):
    store, clients, pub, tt, yt, video = env
    store.update_account(tt, status="needs_reconnect")
    assert any("Переподключи" in e for e in validate(form(video, [tt]), accounts(store)))


def test_compose_texts():
    assert publisher.tiktok_caption("Привет", "#a, b  #c") == "Привет #a #b #c"
    desc, tags = publisher.youtube_texts("Привет", "#a b")
    assert desc == "Привет\n\n#a #b"
    assert tags == ["a", "b"]


def test_enqueue_creates_post_per_account(env):
    store, clients, pub, tt, yt, video = env
    ids = pub.enqueue(form(video, [tt, yt]))
    posts = [store.get_post(i) for i in ids]
    assert [p["platform"] for p in posts] == ["tiktok", "youtube"]
    assert all(p["status"] == "queued" for p in posts)
    assert posts[0]["account_label"] == "Ник"
    assert posts[0]["description"] == "Смотри до конца 🔥 #тест #shorts"
    assert posts[1]["title"] == "Моё видео"


def test_publisher_tiktok_happy_path(env):
    store, clients, pub, tt, yt, video = env
    [pid] = pub.enqueue(form(video, [tt]))
    assert pub.run_once("tiktok") is True
    post = store.get_post(pid)
    assert post["status"] == "published"
    assert post["url"] == "https://www.tiktok.com/@nick/video/7001"
    assert post["progress"] == 100
    init = next(c for c in clients.tt.calls if c[0] == "init_upload")
    assert init[1] == "direct"
    assert init[2]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert init[2]["title"] == "Смотри до конца 🔥 #тест #shorts"
    assert init[2]["disable_comment"] is False
    assert init[2]["disable_duet"] is True
    assert init[2]["disable_stitch"] is True
    assert init[3] == 2048
    names = [c[0] for c in clients.tt.calls]
    assert names.index("creator_info") < names.index("init_upload")
    assert pub.run_once("tiktok") is False


def test_publisher_tiktok_inbox(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [{"status": "PROCESSING_UPLOAD", "post_ids": []},
                           {"status": "SEND_TO_USER_INBOX", "post_ids": []}]
    f = form(video, [tt])
    f["tiktok"]["mode"] = "inbox"
    [pid] = pub.enqueue(f)
    pub.run_once("tiktok")
    assert store.get_post(pid)["status"] == "inbox"
    init = next(c for c in clients.tt.calls if c[0] == "init_upload")
    assert init[1] == "inbox" and init[2] is None


def test_publisher_rejects_too_long_video(env):
    store, clients, pub, tt, yt, video = env
    [pid] = pub.enqueue(form(video, [tt], duration=601.0))
    pub.run_once("tiktok")
    post = store.get_post(pid)
    assert post["status"] == "failed"
    assert "600" in post["error"]
    assert not any(c[0] == "init_upload" for c in clients.tt.calls)


def test_publisher_privacy_not_available(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.creator["privacy_level_options"] = ["SELF_ONLY"]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert "приватность" in store.get_post(pid)["error"].lower()


def test_publisher_failure_sets_friendly_error(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.init_error = ApiError("spam_risk_too_many_posts", "",
                                     "TikTok ограничил число публикаций")
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    post = store.get_post(pid)
    assert post["status"] == "failed"
    assert post["error"] == "TikTok ограничил число публикаций"


def test_publisher_reconnect_error_marks_account(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.init_error = ApiError("access_token_invalid", "", reconnect=True)
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert store.get_account(tt)["status"] == "needs_reconnect"


def test_publisher_tiktok_failed_status(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [{"status": "FAILED", "fail_reason": "duration_check_failed",
                            "post_ids": []}]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    post = store.get_post(pid)
    assert post["status"] == "failed" and "длинное" in post["error"]


def test_publisher_tiktok_poll_timeout_needs_check(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [{"status": "PROCESSING_DOWNLOAD", "post_ids": []}]
    pub.poll_timeout = 0
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    post = store.get_post(pid)
    assert post["status"] == "check"
    assert "Проверь" in post["error"]


def test_publisher_missing_file(env):
    store, clients, pub, tt, yt, video = env
    [pid] = pub.enqueue(form(video, [tt]))
    video.unlink()
    pub.run_once("tiktok")
    assert store.get_post(pid)["error"] == "Файл видео не найден. Загрузи его заново."


def test_publisher_youtube_happy_path(env):
    store, clients, pub, tt, yt, video = env
    [pid] = pub.enqueue(form(video, [yt]))
    pub.run_once("youtube")
    post = store.get_post(pid)
    assert post["status"] == "published" and post["url"] == "https://youtu.be/VID9"
    _, tok, size, meta = clients.yt.calls[-1]
    assert tok == "YAT" and size == 2048
    assert meta == {"title": "Моё видео", "description": "Смотри до конца 🔥\n\n#тест #shorts",
                    "tags": ["тест", "shorts"], "privacy": "public", "made_for_kids": False,
                    "category": "22"}


def test_retry_requeues(env):
    store, clients, pub, tt, yt, video = env
    clients.yt.upload_error = ApiError("quotaExceeded", "", "лимит")
    [pid] = pub.enqueue(form(video, [yt]))
    pub.run_once("youtube")
    assert store.get_post(pid)["status"] == "failed"
    clients.yt.upload_error = None
    assert pub.retry(pid) is True
    assert store.get_post(pid)["status"] == "queued"
    pub.run_once("youtube")
    assert store.get_post(pid)["status"] == "published"
    assert store.get_post(pid)["error"] in (None, "")
    assert pub.retry(pid) is False


def test_start_marks_interrupted_and_threads_process(env):
    store, clients, pub, tt, yt, video = env
    stale = store.create_post(account_id=tt, platform="tiktok", media_path=str(video),
                              status="uploading")
    pub.start()
    try:
        assert store.get_post(stale)["status"] == "failed"
        [pid] = pub.enqueue(form(video, [yt]))
        deadline = time.time() + 5
        while time.time() < deadline and store.get_post(pid)["status"] != "published":
            time.sleep(0.05)
        assert store.get_post(pid)["status"] == "published"
    finally:
        pub.stop()


# ---------- без двойных публикаций в TikTok ----------
def net_error():
    return ApiError("network", "timeout", "Нет связи с TikTok.")


def inits(clients):
    return [c for c in clients.tt.calls if c[0] == "init_upload"]


def test_tiktok_poll_blip_keeps_polling(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [net_error(), {"status": "PUBLISH_COMPLETE", "post_ids": ["7001"]}]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert store.get_post(pid)["status"] == "published"
    assert len(inits(clients)) == 1


def test_tiktok_poll_errors_after_upload_end_in_check_not_retry(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [net_error()]
    pub.poll_timeout = 0
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert store.get_post(pid)["status"] == "check"
    assert pub.retry(pid) is False


def test_tiktok_poll_reconnect_error_ends_in_check(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.statuses = [ApiError("access_token_invalid", "x", "Переподключи.", reconnect=True)]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert store.get_post(pid)["status"] == "check"
    assert store.get_account(tt)["status"] == "needs_reconnect"


def test_tiktok_lost_last_chunk_answer_counts_when_tiktok_has_all_bytes(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.upload_error = net_error()
    clients.tt.statuses = [{"status": "PROCESSING_UPLOAD", "uploaded_bytes": 2048},
                           {"status": "PUBLISH_COMPLETE", "post_ids": ["7001"]}]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    assert store.get_post(pid)["status"] == "published"


def test_tiktok_incomplete_upload_fails_and_can_retry(env):
    store, clients, pub, tt, yt, video = env
    clients.tt.upload_error = net_error()
    clients.tt.statuses = [{"status": "PROCESSING_UPLOAD", "uploaded_bytes": 1024}]
    [pid] = pub.enqueue(form(video, [tt]))
    pub.run_once("tiktok")
    post = store.get_post(pid)
    assert post["status"] == "failed" and post["error"] == "Нет связи с TikTok."
    assert pub.retry(pid) is True
    post = store.get_post(pid)
    assert post["publish_id"] in (None, "") and post["url"] in (None, "")


def test_start_turns_interrupted_tiktok_processing_into_check(env):
    store, clients, pub, tt, yt, video = env
    done = store.create_post(account_id=tt, platform="tiktok", media_path=str(video),
                             status="processing", publish_id="pub-9")
    pub.start()
    try:
        post = store.get_post(done)
        assert post["status"] == "check"
        assert pub.retry(done) is False
    finally:
        pub.stop()


# ---------- правила описания YouTube ----------
def test_youtube_description_has_no_angle_brackets():
    desc, _ = publisher.youtube_texts("люблю <3, a -> b", "#тест")
    assert "<" not in desc and ">" not in desc
    assert "люблю ‹3, a -› b" in desc


def test_validate_youtube_description_byte_limit(env):
    store, clients, pub, tt, yt, video = env
    long_caption = "ж" * 2600  # кириллица — 2 байта на букву: 5200 байт
    errs = validate(form(video, [yt], caption=long_caption), accounts(store))
    assert any("5000" in e and "YouTube" in e for e in errs)
    assert not any("5000" in e for e in validate(form(video, [tt], caption="ж" * 2100),
                                                 accounts(store)))
