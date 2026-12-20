"""Фейковые клиенты платформ для тестов сервисов."""
import time

from mposter.errors import ApiError
from mposter.youtube import SCOPES as GOOGLE_SCOPES


class FakeTikTok:
    def __init__(self):
        self.calls = []
        self.refresh_error = None
        self.init_error = None
        self.statuses = [{"status": "PUBLISH_COMPLETE", "post_ids": ["7001"], "fail_reason": ""}]
        self.creator = {"creator_nickname": "Ник", "creator_username": "nick",
                        "privacy_level_options": ["PUBLIC_TO_EVERYONE", "SELF_ONLY"],
                        "comment_disabled": False, "duet_disabled": False,
                        "stitch_disabled": True, "max_video_post_duration_sec": 600}
        self.user = {"open_id": "open-1", "display_name": "Ник", "username": "nick",
                     "avatar_url": "https://a/1", "follower_count": 120, "likes_count": 900,
                     "video_count": 3, "profile_deep_link": "https://tiktok.com/@nick"}
        self.videos = [{"id": "1", "title": "A", "view_count": 100, "like_count": 10,
                        "comment_count": 1, "share_count": 2, "share_url": "https://t/1",
                        "create_time": 1765000000, "cover_image_url": "https://c/1"},
                       {"id": "2", "title": "", "video_description": "Описание",
                        "view_count": 50, "like_count": 5}]

    def refresh(self, rt):
        self.calls.append(("refresh", rt))
        if self.refresh_error:
            raise self.refresh_error
        return {"access_token": "AT-new", "refresh_token": "RT-new",
                "expires_at": time.time() + 86400, "refresh_expires_at": time.time() + 10 ** 7,
                "scope": "x"}

    def user_info(self, token):
        self.calls.append(("user_info", token))
        return dict(self.user)

    def list_videos(self, token, max_pages=50):
        return list(self.videos)

    def creator_info(self, token):
        self.calls.append(("creator_info", token))
        return dict(self.creator)

    def init_upload(self, token, mode, post_info, size):
        self.calls.append(("init_upload", mode, post_info, size))
        if self.init_error:
            raise self.init_error
        return "pub-1", "https://upload/1"

    upload_error = None

    def upload_file(self, url, path, size, cb):
        self.calls.append(("upload_file", url, size))
        cb(50)
        if self.upload_error:
            raise self.upload_error
        cb(100)

    def fetch_status(self, token, publish_id):
        self.calls.append(("fetch_status", publish_id))
        item = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if isinstance(item, Exception):
            raise item
        return item


class FakeYouTube:
    def __init__(self):
        self.calls = []
        self.upload_error = None
        self.channel_error = None
        self.ch = {"id": "UC1", "title": "Канал", "handle": "@kanal", "avatar_url": "https://y/1",
                   "views": 5000, "subscribers": 300, "videos": 12, "uploads_playlist": "UU1"}

    def refresh(self, rt):
        return {"access_token": "YAT-new", "refresh_token": rt, "expires_at": time.time() + 3600,
                "refresh_expires_at": None, "scope": "s"}

    def channel(self, token):
        self.calls.append(("channel", token))
        if self.channel_error:
            raise self.channel_error
        return dict(self.ch)

    def upload(self, token, path, size, metadata, cb, chunk=None):
        tok = token() if callable(token) else token
        self.calls.append(("upload", tok, size, metadata))
        if self.upload_error:
            raise self.upload_error
        cb(100)
        return "VID9"

    def recent_videos(self, token, playlist, limit=50):
        return [{"video_id": "v1", "title": "A", "url": "https://youtu.be/v1", "views": 40,
                 "likes": 4, "comments": 0, "shares": None}]

    def daily_report(self, token, start, end):
        return [{"day": "2026-12-15", "views": 10, "minutes": 3, "subs_gained": 2,
                 "subs_lost": 0, "likes": 1},
                {"day": "2026-12-18", "views": 20, "minutes": 5, "subs_gained": 3,
                 "subs_lost": 1, "likes": 2}]


class FakeClients:
    def __init__(self):
        self.tt = FakeTikTok()
        self.yt = FakeYouTube()

    def tiktok(self):
        return self.tt

    def youtube(self):
        return self.yt

    def for_platform(self, platform):
        return self.tt if platform == "tiktok" else self.yt


def reconnect_error():
    return ApiError("invalid_grant", "expired", reconnect=True)


def _auth_url(self, redirect_uri, state, challenge):
    return f"https://auth.example/{self.name}?state={state}&challenge={challenge}"


def _exchange(self, code, redirect_uri, verifier):
    self.calls.append(("exchange_code", code, redirect_uri, verifier))
    if code == "BAD":
        raise ApiError("invalid_grant", "bad code", "Код входа недействителен.")
    return {"access_token": "AT-" + code, "refresh_token": "RT", "expires_at": time.time() + 3600,
            "refresh_expires_at": None, "open_id": "open-1",
            "scope": GOOGLE_SCOPES if self.name == "youtube" else "s"}


for _cls, _name in ((FakeTikTok, "tiktok"), (FakeYouTube, "youtube")):
    _cls.name = _name
    _cls.auth_url = _auth_url
    _cls.exchange_code = _exchange
