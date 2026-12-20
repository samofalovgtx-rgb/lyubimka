import json

import pytest
import requests
import responses

from mposter import youtube
from mposter.errors import ApiError
from mposter.youtube import YouTubeClient

MiB = 1024 * 1024
INIT = "https://www.googleapis.com/upload/youtube/v3/videos"
SESSION = "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=abc"
META = {"title": "Видео", "description": "Описание", "tags": ["a", "b"],
        "privacy": "public", "made_for_kids": False, "category": "22"}


def client():
    return YouTubeClient("cid", "sec")


def make_file(tmp_path, size):
    path = tmp_path / "v.mp4"
    with open(path, "wb") as f:
        f.truncate(size)
    return path


@responses.activate
def test_upload_metadata_body(tmp_path):
    path = make_file(tmp_path, 1000)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    responses.put(SESSION, status=200, json={"id": "VID1"})
    vid = client().upload("TOK", path, 1000, META, lambda p: None)
    init = responses.calls[0].request
    assert "uploadType=resumable" in init.url and "part=snippet%2Cstatus" in init.url
    assert init.headers["X-Upload-Content-Length"] == "1000"
    assert init.headers["Authorization"] == "Bearer TOK"
    body = json.loads(init.body)
    assert body == {"snippet": {"title": "Видео", "description": "Описание",
                                "tags": ["a", "b"], "categoryId": "22"},
                    "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    assert vid == "VID1"


@responses.activate
def test_upload_resumes_after_308(tmp_path):
    size = 20 * MiB
    path = make_file(tmp_path, size)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{8 * MiB - 1}"})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{12 * MiB - 1}"})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{20 * MiB - 2}"})
    responses.put(SESSION, status=201, json={"id": "VID2"})
    progress = []
    vid = client().upload("TOK", path, size, META, progress.append, chunk=8 * MiB)
    ranges = [c.request.headers["Content-Range"] for c in responses.calls[1:]]
    assert ranges == [f"bytes 0-{8 * MiB - 1}/{size}",
                      f"bytes {8 * MiB}-{16 * MiB - 1}/{size}",
                      f"bytes {12 * MiB}-{size - 1}/{size}",
                      f"bytes {size - 1}-{size - 1}/{size}"]
    assert vid == "VID2"
    assert progress[-1] == 100


@responses.activate
def test_upload_retries_after_connection_error(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    size = 10 * MiB
    path = make_file(tmp_path, size)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{8 * MiB - 1}"})
    responses.put(SESSION, body=requests.ConnectionError("wifi"))
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{8 * MiB - 1}"})
    responses.put(SESSION, status=200, json={"id": "VID3"})
    vid = client().upload("TOK", path, size, META, lambda p: None, chunk=8 * MiB)
    probe = responses.calls[3].request
    assert probe.headers["Content-Range"] == f"bytes */{size}"
    assert responses.calls[4].request.headers["Content-Range"] == \
        f"bytes {8 * MiB}-{size - 1}/{size}"
    assert vid == "VID3"


@responses.activate
def test_upload_gives_up_after_5_network_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    path = make_file(tmp_path, 1000)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    for _ in range(12):
        responses.put(SESSION, body=requests.ConnectionError("down"))
    with pytest.raises(ApiError) as exc:
        client().upload("TOK", path, 1000, META, lambda p: None)
    assert exc.value.code == "network"


@responses.activate
def test_quota_exceeded_friendly(tmp_path):
    path = make_file(tmp_path, 1000)
    responses.post(INIT, status=403, json={"error": {
        "code": 403, "message": "The request cannot be completed because you have exceeded "
        "your quota.", "errors": [{"reason": "quotaExceeded", "domain": "youtube.quota"}]}})
    with pytest.raises(ApiError) as exc:
        client().upload("TOK", path, 1000, META, lambda p: None)
    assert exc.value.code == "quotaExceeded"
    assert "лимит" in exc.value.friendly.lower()


@responses.activate
def test_unauthorized_requires_reconnect():
    responses.get("https://www.googleapis.com/youtube/v3/channels", status=401, json={
        "error": {"code": 401, "message": "Invalid Credentials",
                  "errors": [{"reason": "authError"}]}})
    with pytest.raises(ApiError) as exc:
        client().channel("TOK")
    assert exc.value.reconnect is True


def test_validate_title_limits():
    assert youtube.validate_title("") is not None
    assert youtube.validate_title("   ") is not None
    assert youtube.validate_title("я" * 100) is None
    assert youtube.validate_title("я" * 101) is not None
    assert youtube.validate_title("a <b>") is not None


@responses.activate
def test_channel_without_items_errors():
    responses.get("https://www.googleapis.com/youtube/v3/channels", json={"items": []})
    with pytest.raises(ApiError) as exc:
        client().channel("TOK")
    assert exc.value.code == "no_channel"


@responses.activate
def test_channel_parsed():
    responses.get("https://www.googleapis.com/youtube/v3/channels", json={"items": [{
        "id": "UC1", "snippet": {"title": "Канал", "customUrl": "@kanal",
                                 "thumbnails": {"default": {"url": "https://img/1"}}},
        "statistics": {"viewCount": "1000", "subscriberCount": "50", "videoCount": "7"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}}]})
    ch = client().channel("TOK")
    assert ch == {"id": "UC1", "title": "Канал", "handle": "@kanal",
                  "avatar_url": "https://img/1", "views": 1000, "subscribers": 50,
                  "videos": 7, "uploads_playlist": "UU1"}
    assert responses.calls[0].request.params["mine"] == "true"


@responses.activate
def test_daily_report_rows():
    responses.get("https://youtubeanalytics.googleapis.com/v2/reports", json={
        "columnHeaders": [{"name": "day"}, {"name": "views"},
                          {"name": "estimatedMinutesWatched"}, {"name": "subscribersGained"},
                          {"name": "subscribersLost"}, {"name": "likes"}],
        "rows": [["2026-12-01", 5, 2.5, 1, 0, 1]]})
    rows = client().daily_report("TOK", "2026-11-22", "2026-12-19")
    params = responses.calls[0].request.params
    assert params["ids"] == "channel==MINE" and params["dimensions"] == "day"
    assert rows == [{"day": "2026-12-01", "views": 5, "minutes": 2.5, "subs_gained": 1,
                     "subs_lost": 0, "likes": 1}]


@responses.activate
def test_recent_videos():
    responses.get("https://www.googleapis.com/youtube/v3/playlistItems", json={
        "items": [{"contentDetails": {"videoId": "v1"}}, {"contentDetails": {"videoId": "v2"}}]})
    responses.get("https://www.googleapis.com/youtube/v3/videos", json={"items": [
        {"id": "v1", "snippet": {"title": "A", "publishedAt": "2026-12-01T10:00:00Z",
                                 "thumbnails": {"medium": {"url": "https://t/1"}}},
         "statistics": {"viewCount": "10", "likeCount": "2", "commentCount": "1"}},
        {"id": "v2", "snippet": {"title": "B", "publishedAt": "2026-12-02T10:00:00Z",
                                 "thumbnails": {}},
         "statistics": {"viewCount": "3"}}]})
    vids = client().recent_videos("TOK", "UU1")
    assert vids[0] == {"video_id": "v1", "title": "A", "url": "https://youtu.be/v1",
                       "cover_url": "https://t/1", "published_at": "2026-12-01T10:00:00Z",
                       "views": 10, "likes": 2, "comments": 1, "shares": None}
    assert vids[1]["likes"] == 0
    assert responses.calls[1].request.params["id"] == "v1,v2"


@responses.activate
def test_upload_token_callable_evaluated_per_request(tmp_path):
    size = 10 * MiB
    path = make_file(tmp_path, size)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{8 * MiB - 1}"})
    responses.put(SESSION, status=200, json={"id": "VID4"})
    tokens = iter(["T1", "T2", "T3"])
    client().upload(lambda: next(tokens), path, size, META, lambda p: None, chunk=8 * MiB)
    auth = [c.request.headers["Authorization"] for c in responses.calls]
    assert auth == ["Bearer T1", "Bearer T2", "Bearer T3"]


def test_insufficient_permissions_explains_checkboxes():
    from mposter.youtube import friendly_error
    assert "галочк" in friendly_error("insufficientPermissions")


@responses.activate
def test_upload_survives_many_separate_recovered_drops(tmp_path, monkeypatch):
    """Каждая часть один раз обрывается и докачивается — это не «обрыв подряд»."""
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    size = 7 * MiB
    path = make_file(tmp_path, size)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    for k in range(7):
        responses.put(SESSION, body=requests.ConnectionError("blip"))
        responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{k * MiB - 1}"} if k else {})
        if k < 6:
            responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{(k + 1) * MiB - 1}"})
    responses.put(SESSION, status=201, json={"id": "VID7"})
    assert client().upload("TOK", path, size, META, lambda p: None, chunk=MiB) == "VID7"


@responses.activate
def test_upload_rides_out_network_error_while_refreshing_token(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    size = 2 * MiB
    path = make_file(tmp_path, size)
    responses.post(INIT, status=200, headers={"Location": SESSION})
    responses.put(SESSION, status=308, headers={"Range": f"bytes=0-{MiB - 1}"})
    responses.put(SESSION, status=200, json={"id": "VID8"})
    calls = {"n": 0}

    def token():
        calls["n"] += 1
        if calls["n"] == 3:  # обновление токена посреди загрузки упало из-за сети
            raise ApiError("network", "dns", "Нет связи с YouTube.")
        return "TOK"
    assert client().upload(token, path, size, META, lambda p: None, chunk=MiB) == "VID8"
