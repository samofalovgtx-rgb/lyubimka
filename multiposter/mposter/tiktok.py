"""Клиент официального API TikTok (Login Kit for Desktop, Content Posting, Display)."""
import time
from urllib.parse import urlencode

import requests

from .errors import ApiError

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com"
SCOPES = ("user.info.basic,user.info.profile,user.info.stats,"
          "video.list,video.publish,video.upload")
TIMEOUT = 30

_RECONNECT_CODES = {"invalid_grant", "access_token_invalid", "scope_not_authorized",
                    "token_expired", "refresh_token_invalid"}
# Неверные ключи приложения — дело «Настроек», а не аккаунтов: их не помечаем «переподключить».
KEYS_TEXT = ("TikTok не принял ключи приложения. Проверь Client Key и Client Secret "
             "во вкладке «Настройки».")


def _tokenset(data: dict, old_refresh: str = "") -> dict:
    now = time.time()
    return {
        "access_token": data.get("access_token", ""),
        "refresh_token": data.get("refresh_token") or old_refresh,
        "expires_at": now + float(data.get("expires_in") or 0),
        "refresh_expires_at": (now + float(data["refresh_expires_in"])
                               if data.get("refresh_expires_in") else None),
        "scope": data.get("scope", ""),
        "open_id": data.get("open_id", ""),
    }


MiB = 1024 * 1024
SINGLE_CHUNK_MAX = 64 * MiB
CHUNK = 10 * MiB
MAX_SIZE = 4 * 1024 * MiB
USER_FIELDS = ("open_id,union_id,avatar_url,display_name,username,follower_count,"
               "following_count,likes_count,video_count,profile_deep_link")
VIDEO_FIELDS = ("id,title,video_description,create_time,cover_image_url,share_url,"
                "view_count,like_count,comment_count,share_count")

_FRIENDLY = {
    "unaudited_client_can_only_post_to_private_accounts":
        "TikTok пока не проверил твоё приложение, поэтому сразу публиковать можно только "
        "в приватный аккаунт (видео увидишь только ты). Сделай аккаунт приватным в TikTok "
        "или выбери режим «В черновики TikTok» — тогда видео придёт уведомлением в приложение.",
    "spam_risk_too_many_posts":
        "TikTok ограничил число публикаций за сутки для этого аккаунта. Попробуй завтра.",
    "spam_risk_too_many_pending_share":
        "В черновиках TikTok уже 5 неопубликованных видео за сутки. Опубликуй их в приложении "
        "TikTok или подожди.",
    "spam_risk_user_banned_from_posting":
        "TikTok запретил этому аккаунту публиковать видео. Проверь уведомления в приложении.",
    "reached_active_user_cap":
        "Достигнут лимит приложения TikTok на число пользователей в сутки (до проверки — 5). "
        "Попробуй позже.",
    "privacy_level_option_mismatch":
        "Выбранная приватность недоступна для этого аккаунта. Обнови страницу и выбери другую.",
    "rate_limit_exceeded": "Слишком много запросов к TikTok. Подожди минуту и нажми «Повторить».",
    "url_ownership_unverified": "TikTok не подтвердил адрес загрузки. Сообщи разработчику.",
    "picture_size_check_failed": "Видео не подходит по размеру кадра.",
    "file_format_check_failed": "TikTok не принял формат файла. Нужен MP4 (H.264), MOV или WebM.",
    "duration_check_failed": "Видео слишком длинное или слишком короткое для TikTok.",
    "frame_rate_check_failed": "TikTok не принял частоту кадров видео (нужно 23–60 кадров/с).",
    "video_pull_failed": "TikTok не смог получить видео. Нажми «Повторить».",
    "publish_cancelled": "Публикация была отменена.",
    "auth_removed": "Доступ приложения к аккаунту отозван. Переподключи аккаунт.",
    "spam_risk": "TikTok посчитал публикацию подозрительной и отклонил её.",
    "internal": "Внутренняя ошибка TikTok. Нажми «Повторить» чуть позже.",
}


def friendly_error(code: str, message: str = "") -> str:
    if code in _FRIENDLY:
        return _FRIENDLY[code]
    if code in _RECONNECT_CODES:
        return "Доступ к аккаунту TikTok истёк. Переподключи аккаунт кнопкой «Подключить»."
    return f"TikTok вернул ошибку: {code}" + (f" ({message})" if message else "")


def caption_length(text: str) -> int:
    return len((text or "").encode("utf-16-le")) // 2


def chunk_plan(size: int):
    if size <= 0:
        raise ApiError("empty_file", friendly="Файл видео пустой.")
    if size > MAX_SIZE:
        raise ApiError("too_big", friendly="Видео больше 4 ГБ — TikTok такое не принимает.")
    if size <= SINGLE_CHUNK_MAX:
        return size, 1
    return CHUNK, size // CHUNK


def chunk_ranges(size: int):
    chunk, count = chunk_plan(size)
    for i in range(count):
        start = i * chunk
        end = size - 1 if i == count - 1 else start + chunk - 1
        yield start, end


def _content_type(path) -> str:
    suffix = str(path).lower().rsplit(".", 1)[-1]
    return {"mov": "video/quicktime", "webm": "video/webm"}.get(suffix, "video/mp4")


def _api_call(http, method, path, token, *, body=None, params=None):
    try:
        resp = http.request(method, API + path, params=params, json=body, timeout=TIMEOUT,
                            headers={"Authorization": f"Bearer {token}",
                                     "Content-Type": "application/json; charset=UTF-8"})
    except requests.RequestException as exc:
        raise ApiError("network", str(exc), "Нет связи с TikTok. Проверь интернет.") from exc
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    err = payload.get("error") or {}
    code = err.get("code") if isinstance(err, dict) else str(err)
    if resp.status_code >= 400 or (code and code != "ok"):
        code = code or f"http_{resp.status_code}"
        message = err.get("message", "") if isinstance(err, dict) else ""
        raise ApiError(code, message, friendly_error(code, message),
                       reconnect=code in _RECONNECT_CODES)
    return payload.get("data") or {}


def _put_chunk(http, url, data, headers, attempts=4):
    for attempt in range(attempts):
        try:
            resp = http.put(url, data=data, headers=headers, timeout=300)
        except requests.RequestException as exc:
            if attempt == attempts - 1:
                raise ApiError("network", str(exc),
                               "Связь оборвалась во время загрузки в TikTok. Нажми «Повторить».")
            time.sleep(2 ** (attempt + 1))
            continue
        if resp.status_code in (200, 201, 206):
            return
        if resp.status_code >= 500 and attempt < attempts - 1:
            time.sleep(2 ** (attempt + 1))
            continue
        raise ApiError(f"upload_http_{resp.status_code}", resp.text[:200],
                       f"TikTok не принял часть видео (код {resp.status_code}). Нажми «Повторить».")


class TikTokClient:
    def __init__(self, client_key: str, client_secret: str, session=None):
        self.client_key = client_key
        self.client_secret = client_secret
        self.http = session or requests.Session()

    # ---------- вход ----------
    def auth_url(self, redirect_uri: str, state: str, challenge: str) -> str:
        return AUTH_URL + "?" + urlencode({
            "client_key": self.client_key, "scope": SCOPES, "response_type": "code",
            "redirect_uri": redirect_uri, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "disable_auto_auth": 1})

    def _token(self, form: dict, old_refresh: str = "") -> dict:
        form = {"client_key": self.client_key, "client_secret": self.client_secret, **form}
        try:
            resp = self.http.post(API + "/v2/oauth/token/", data=form, timeout=TIMEOUT,
                                  headers={"Content-Type": "application/x-www-form-urlencoded"})
        except requests.RequestException as exc:
            raise ApiError("network", str(exc), "Нет связи с TikTok. Проверь интернет.") from exc
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400 or data.get("error") or not data.get("access_token"):
            code = data.get("error") or f"http_{resp.status_code}"
            if isinstance(code, dict):
                code = code.get("code", "unknown")
            if code == "invalid_client":
                raise ApiError(code, data.get("error_description", ""), KEYS_TEXT)
            raise ApiError(code, data.get("error_description", ""), friendly_error(code),
                           reconnect=code in _RECONNECT_CODES or "grant" in code)
        return _tokenset(data, old_refresh)

    def exchange_code(self, code: str, redirect_uri: str, verifier: str) -> dict:
        return self._token({"code": code, "grant_type": "authorization_code",
                            "redirect_uri": redirect_uri, "code_verifier": verifier})

    def refresh(self, refresh_token: str) -> dict:
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token},
                           old_refresh=refresh_token)

    # ---------- публикация и статистика ----------
    def creator_info(self, token):
        return _api_call(self.http, "POST", "/v2/post/publish/creator_info/query/", token, body={})


    def user_info(self, token):
        data = _api_call(self.http, "GET", "/v2/user/info/", token, params={"fields": USER_FIELDS})
        return data.get("user") or {}


    def list_videos(self, token, max_pages=50):
        videos, cursor = [], None
        for _ in range(max_pages):
            body = {"max_count": 20}
            if cursor is not None:
                body["cursor"] = cursor
            data = _api_call(self.http, "POST", "/v2/video/list/", token, body=body,
                             params={"fields": VIDEO_FIELDS})
            videos.extend(data.get("videos") or [])
            cursor = data.get("cursor")
            if not data.get("has_more"):
                break
        return videos


    def init_upload(self, token, mode, post_info, video_size):
        chunk, count = chunk_plan(video_size)
        body = {"source_info": {"source": "FILE_UPLOAD", "video_size": video_size,
                                "chunk_size": chunk, "total_chunk_count": count}}
        if mode == "direct":
            body["post_info"] = post_info or {}
            path = "/v2/post/publish/video/init/"
        elif mode == "inbox":
            path = "/v2/post/publish/inbox/video/init/"
        else:
            raise ValueError(mode)
        data = _api_call(self.http, "POST", path, token, body=body)
        return data["publish_id"], data["upload_url"]


    def upload_file(self, upload_url, path, size, progress_cb):
        ctype = _content_type(path)
        with open(path, "rb") as f:
            for start, end in chunk_ranges(size):
                f.seek(start)
                data = f.read(end - start + 1)
                _put_chunk(self.http, upload_url, data, {
                    "Content-Type": ctype, "Content-Length": str(len(data)),
                    "Content-Range": f"bytes {start}-{end}/{size}"})
                progress_cb(int((end + 1) * 100 / size))


    def fetch_status(self, token, publish_id):
        data = _api_call(self.http, "POST", "/v2/post/publish/status/fetch/", token,
                         body={"publish_id": publish_id})
        ids = data.get("publicly_available_post_id") or data.get("publicaly_available_post_id") or []
        return {"status": data.get("status", ""), "fail_reason": data.get("fail_reason", ""),
                "uploaded_bytes": data.get("uploaded_bytes"), "post_ids": [str(i) for i in ids]}
