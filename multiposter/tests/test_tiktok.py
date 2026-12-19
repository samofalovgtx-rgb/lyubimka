import json

import pytest
import requests
import responses

from mposter import tiktok
from mposter.errors import ApiError
from mposter.tiktok import TikTokClient

API = "https://open.tiktokapis.com"
MiB = 1024 * 1024


def ok(data):
    return {"data": data, "error": {"code": "ok", "message": "", "log_id": "l"}}


def client():
    return TikTokClient("ck", "cs")


def test_chunk_plan_small():
    assert tiktok.chunk_plan(3 * MiB) == (3 * MiB, 1)


def test_chunk_plan_up_to_64mib_single():
    assert tiktok.chunk_plan(7 * MiB) == (7 * MiB, 1)
    assert tiktok.chunk_plan(64 * MiB) == (64 * MiB, 1)


def test_chunk_plan_large_3gb():
    size = 3 * 1024 * MiB + 12345
    chunk, count = tiktok.chunk_plan(size)
    assert chunk == 10 * MiB
    assert count == size // chunk
    assert count <= 1000
    last = size - chunk * (count - 1)
    assert chunk <= last < 2 * chunk


def test_chunk_plan_rejects_over_4gb():
    with pytest.raises(ApiError):
        tiktok.chunk_plan(4 * 1024 * MiB + 1)


def test_chunk_ranges_cover_file():
    size = 100 * MiB + 7
    ranges = list(tiktok.chunk_ranges(size))
    assert ranges[0] == (0, 10 * MiB - 1)
    assert ranges[-1][1] == size - 1
    assert all(b + 1 == c for (_, b), (c, _) in zip(ranges, ranges[1:]))


@responses.activate
def test_upload_sends_ranges_in_order(tmp_path):
    size = 70 * MiB + 3
    path = tmp_path / "v.mp4"
    with open(path, "wb") as f:
        f.truncate(size)
    url = "https://upload.example/video?x=1"
    expected = list(tiktok.chunk_ranges(size))
    for i, _ in enumerate(expected):
        responses.put(url, status=201 if i == len(expected) - 1 else 206)
    progress = []
    client().upload_file(url, path, size, progress.append)
    sent = [c.request.headers["Content-Range"] for c in responses.calls]
    assert sent == [f"bytes {a}-{b}/{size}" for a, b in expected]
    assert all(c.request.headers["Content-Type"] == "video/mp4" for c in responses.calls)
    lengths = [int(c.request.headers["Content-Length"]) for c in responses.calls]
    assert lengths == [b - a + 1 for a, b in expected]
    assert progress[-1] == 100


@responses.activate
def test_upload_retries_chunk_after_network_error(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok.time, "sleep", lambda s: None)
    path = tmp_path / "v.mp4"
    path.write_bytes(b"x" * 1000)
    url = "https://upload.example/v"
    responses.put(url, body=requests.ConnectionError("boom"))
    responses.put(url, status=201)
    client().upload_file(url, path, 1000, lambda p: None)
    assert len(responses.calls) == 2


@responses.activate
def test_init_direct_body():
    responses.post(API + "/v2/post/publish/video/init/",
                   json=ok({"publish_id": "p1", "upload_url": "https://up/1"}))
    info = {"title": "Привет #тест", "privacy_level": "SELF_ONLY", "disable_duet": True,
            "disable_comment": False, "disable_stitch": True}
    pid, url = client().init_upload("TOK", "direct", info, 1000)
    req = responses.calls[0].request
    body = json.loads(req.body)
    assert req.headers["Authorization"] == "Bearer TOK"
    assert body["post_info"] == info
    assert body["source_info"] == {"source": "FILE_UPLOAD", "video_size": 1000,
                                   "chunk_size": 1000, "total_chunk_count": 1}
    assert (pid, url) == ("p1", "https://up/1")


@responses.activate
def test_init_inbox_uses_inbox_endpoint():
    responses.post(API + "/v2/post/publish/inbox/video/init/",
                   json=ok({"publish_id": "p2", "upload_url": "https://up/2"}))
    pid, _ = client().init_upload("TOK", "inbox", None, 2000)
    body = json.loads(responses.calls[0].request.body)
    assert "post_info" not in body
    assert body["source_info"]["video_size"] == 2000
    assert pid == "p2"


@responses.activate
def test_unaudited_error_friendly_text():
    responses.post(API + "/v2/post/publish/video/init/", status=403, json={
        "data": {}, "error": {"code": "unaudited_client_can_only_post_to_private_accounts",
                              "message": "Please review our integration guidelines",
                              "log_id": "l"}})
    with pytest.raises(ApiError) as exc:
        client().init_upload("TOK", "direct", {"privacy_level": "PUBLIC_TO_EVERYONE"}, 10)
    assert "приватн" in exc.value.friendly
    assert "черновик" in exc.value.friendly
    assert exc.value.reconnect is False


@responses.activate
def test_invalid_token_requires_reconnect():
    responses.post(API + "/v2/post/publish/creator_info/query/", status=401, json={
        "data": {}, "error": {"code": "access_token_invalid", "message": "x", "log_id": "l"}})
    with pytest.raises(ApiError) as exc:
        client().creator_info("TOK")
    assert exc.value.reconnect is True


@responses.activate
def test_status_accepts_both_spellings():
    url = API + "/v2/post/publish/status/fetch/"
    responses.post(url, json=ok({"status": "PUBLISH_COMPLETE",
                                 "publicaly_available_post_id": [7123]}))
    responses.post(url, json=ok({"status": "PUBLISH_COMPLETE",
                                 "publicly_available_post_id": [7456]}))
    assert client().fetch_status("TOK", "p1")["post_ids"] == ["7123"]
    assert client().fetch_status("TOK", "p1")["post_ids"] == ["7456"]
    assert json.loads(responses.calls[0].request.body) == {"publish_id": "p1"}


@responses.activate
def test_creator_info_returns_data():
    responses.post(API + "/v2/post/publish/creator_info/query/", json=ok({
        "creator_nickname": "Ник", "creator_username": "nick",
        "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
        "comment_disabled": False, "duet_disabled": True, "stitch_disabled": True,
        "max_video_post_duration_sec": 600}))
    info = client().creator_info("TOK")
    assert info["creator_username"] == "nick"
    assert info["max_video_post_duration_sec"] == 600


@responses.activate
def test_user_info_requests_fields():
    responses.get(API + "/v2/user/info/", json=ok({"user": {
        "open_id": "o", "display_name": "Ник", "follower_count": 10}}))
    user = client().user_info("TOK")
    fields = responses.calls[0].request.params["fields"].split(",")
    assert {"follower_count", "likes_count", "video_count", "username"} <= set(fields)
    assert user["follower_count"] == 10


@responses.activate
def test_list_videos_paginates():
    url = API + "/v2/video/list/"
    responses.post(url, json=ok({"videos": [{"id": "1", "view_count": 5}],
                                 "cursor": 111, "has_more": True}))
    responses.post(url, json=ok({"videos": [{"id": "2", "view_count": 7}],
                                 "cursor": 222, "has_more": False}))
    videos = client().list_videos("TOK")
    assert [v["id"] for v in videos] == ["1", "2"]
    first, second = (json.loads(c.request.body) for c in responses.calls)
    assert first == {"max_count": 20}
    assert second == {"max_count": 20, "cursor": 111}
    assert "view_count" in responses.calls[0].request.params["fields"]


def test_caption_length_counts_utf16_units():
    assert tiktok.caption_length("абв") == 3
    assert tiktok.caption_length("🔥") == 2
