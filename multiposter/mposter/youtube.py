"""Клиент YouTube Data API v3 и YouTube Analytics API."""
import time
from urllib.parse import urlencode

import requests

from .errors import ApiError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload "
          "https://www.googleapis.com/auth/youtube.readonly "
          "https://www.googleapis.com/auth/yt-analytics.readonly")
TIMEOUT = 30


MiB = 1024 * 1024
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
MAX_FAILURES = 5

_FRIENDLY = {
    "insufficientPermissions": "Google не дал программе нужное разрешение. Нажми «Переподключить» "
                               "и на странице Google отметь все галочки.",
    "quotaExceeded": "Дневной лимит YouTube API исчерпан (примерно 6 загрузок в сутки на "
                     "приложение). Лимит обновится в полночь по тихоокеанскому времени "
                     "(утром по Европе) — тогда нажми «Повторить».",
    "uploadLimitExceeded": "YouTube ограничил число загрузок для этого канала на сегодня. "
                           "Попробуй завтра.",
    "youtubeSignupRequired": "У этого Google-аккаунта нет канала YouTube. Создай канал на "
                             "youtube.com и подключи заново.",
    "forbidden": "YouTube запретил это действие для канала. Проверь, что канал подтверждён.",
    "invalidTitle": "YouTube не принял название видео.",
    "invalidDescription": "YouTube не принял описание видео.",
    "invalidTags": "YouTube не принял хэштеги/теги.",
    "rateLimitExceeded": "Слишком много запросов к YouTube. Подожди минуту и нажми «Повторить».",
    "accessNotConfigured": "В Google Cloud не включены YouTube Data API v3 и YouTube Analytics "
                           "API. Включи их (см. «Настройки» → инструкция).",
}
KEYS_TEXT = ("Google не принял ключи приложения. Проверь Client ID и Client Secret "
             "во вкладке «Настройки».")
_RECONNECT = {"authError", "invalid_grant", "unauthorized", "UNAUTHENTICATED", "insufficientPermissions"}


def friendly_error(reason: str, message: str = "") -> str:
    if reason in _FRIENDLY:
        return _FRIENDLY[reason]
    if reason in _RECONNECT:
        return "Доступ к каналу YouTube истёк. Переподключи канал кнопкой «Подключить»."
    return f"YouTube вернул ошибку: {reason}" + (f" ({message})" if message else "")


def validate_title(title: str):
    title = (title or "").strip()
    if not title:
        return "Укажи название для YouTube."
    if len(title) > 100:
        return f"Название для YouTube длиннее 100 символов ({len(title)})."
    if "<" in title or ">" in title:
        return "В названии для YouTube нельзя использовать символы < и >."
    return None


def _error_from(resp) -> ApiError:
    try:
        err = resp.json().get("error") or {}
    except ValueError:
        err = {}
    if not isinstance(err, dict):
        err = {"status": str(err)}
    errors = err.get("errors") or []
    reason = (errors[0].get("reason") if errors else None) or err.get("status") \
        or f"http_{resp.status_code}"
    if reason == "forbidden" and "quota" in str(err.get("message", "")).lower():
        reason = "quotaExceeded"
    message = err.get("message", "")
    reconnect = resp.status_code == 401 or reason in _RECONNECT
    return ApiError(reason, message, friendly_error(reason, message), reconnect=reconnect)


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _video_ctype(path) -> str:
    suffix = str(path).lower().rsplit(".", 1)[-1]
    return {"mov": "video/quicktime", "webm": "video/webm", "avi": "video/x-msvideo",
            "mkv": "video/x-matroska"}.get(suffix, "video/mp4")


def _next_offset(resp):
    rng = resp.headers.get("Range")
    if not rng:
        return 0
    return int(rng.split("-")[-1]) + 1


class _Network(Exception):
    pass


class YouTubeClient:
    def __init__(self, client_id: str, client_secret: str, session=None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.http = session or requests.Session()

    # ---------- вход ----------
    def auth_url(self, redirect_uri: str, state: str, challenge: str) -> str:
        return AUTH_URL + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": redirect_uri,
            "response_type": "code", "scope": SCOPES, "access_type": "offline",
            "prompt": "consent select_account", "include_granted_scopes": "true",
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})

    def _token(self, form: dict, old_refresh: str = "") -> dict:
        form = {"client_id": self.client_id, "client_secret": self.client_secret, **form}
        try:
            resp = self.http.post(TOKEN_URL, data=form, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise ApiError("network", str(exc), "Нет связи с Google. Проверь интернет.") from exc
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400 or not data.get("access_token"):
            code = data.get("error") or f"http_{resp.status_code}"
            if code == "invalid_client":
                raise ApiError(code, data.get("error_description", ""), KEYS_TEXT)
            if code == "unauthorized_client":  # ключи сменили на другой проект Google
                raise ApiError(code, data.get("error_description", ""), (
                    "Канал подключён через другие ключи Google. Если ты менял ключи в «Настройках», "
                    "переподключи канал."), reconnect=True)
            reconnect = code == "invalid_grant"
            raise ApiError(code, data.get("error_description", ""),
                           friendly_error("invalid_grant") if reconnect
                           else f"Google не выдал доступ ({code}). Попробуй ещё раз.",
                           reconnect=reconnect)
        now = time.time()
        return {"access_token": data["access_token"],
                "refresh_token": data.get("refresh_token") or old_refresh,
                "expires_at": now + float(data.get("expires_in") or 3600),
                "refresh_expires_at": None, "scope": data.get("scope", "")}

    def exchange_code(self, code: str, redirect_uri: str, verifier: str) -> dict:
        return self._token({"code": code, "grant_type": "authorization_code",
                            "redirect_uri": redirect_uri, "code_verifier": verifier})

    def refresh(self, refresh_token: str) -> dict:
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token},
                           old_refresh=refresh_token)

    # ---------- загрузка и статистика ----------
    def _get(self, url, token, params):
        try:
            resp = self.http.get(url, params=params, timeout=TIMEOUT,
                                 headers={"Authorization": f"Bearer {token}"})
        except requests.RequestException as exc:
            raise ApiError("network", str(exc), "Нет связи с YouTube. Проверь интернет.") from exc
        if resp.status_code >= 400:
            raise _error_from(resp)
        return resp.json()


    def channel(self, token):
        data = self._get(API + "/channels", token,
                         {"part": "snippet,statistics,contentDetails", "mine": "true"})
        items = data.get("items") or []
        if not items:
            raise ApiError("no_channel", friendly="У этого Google-аккаунта нет канала YouTube. "
                                                  "Создай канал и подключи заново.")
        it = items[0]
        sn, st = it.get("snippet", {}), it.get("statistics", {})
        thumbs = sn.get("thumbnails") or {}
        thumb = (thumbs.get("default") or thumbs.get("medium") or {}).get("url", "")
        return {"id": it["id"], "title": sn.get("title", ""), "handle": sn.get("customUrl", ""),
                "avatar_url": thumb, "views": _int(st.get("viewCount")),
                "subscribers": _int(st.get("subscriberCount")), "videos": _int(st.get("videoCount")),
                "uploads_playlist": it.get("contentDetails", {}).get("relatedPlaylists", {})
                .get("uploads", "")}


    def _start_upload(self, token, size, metadata, ctype):
        body = {"snippet": {"title": metadata["title"], "description": metadata.get("description", ""),
                            "tags": metadata.get("tags") or [],
                            "categoryId": str(metadata.get("category") or "22")},
                "status": {"privacyStatus": metadata.get("privacy", "private"),
                           "selfDeclaredMadeForKids": bool(metadata.get("made_for_kids"))}}
        try:
            resp = self.http.post(UPLOAD_URL, params={"uploadType": "resumable",
                                                      "part": "snippet,status"},
                                  json=body, timeout=TIMEOUT, headers={
                                      "Authorization": f"Bearer {token}",
                                      "Content-Type": "application/json; charset=UTF-8",
                                      "X-Upload-Content-Length": str(size),
                                      "X-Upload-Content-Type": ctype})
        except requests.RequestException as exc:
            raise ApiError("network", str(exc), "Нет связи с YouTube. Проверь интернет.") from exc
        if resp.status_code >= 400:
            raise _error_from(resp)
        location = resp.headers.get("Location")
        if not location:
            raise ApiError("no_session", friendly="YouTube не выдал адрес для загрузки. "
                                                  "Нажми «Повторить».")
        return location

    def upload(self, token, path, size, metadata, progress_cb, chunk=8 * MiB):
        """token — строка или функция, которая возвращает свежий токен (для долгих загрузок)."""
        get_token = token if callable(token) else (lambda: token)
        ctype = _video_ctype(path)
        session_url = self._start_upload(get_token(), size, metadata, ctype)
        offset, failures, probe = 0, 0, False
        with open(path, "rb") as f:
            while True:
                try:
                    auth = {"Authorization": f"Bearer {get_token()}"}
                    if probe:
                        resp = self.http.put(session_url, data=b"", timeout=TIMEOUT, headers={
                            **auth, "Content-Length": "0", "Content-Range": f"bytes */{size}"})
                    else:
                        end = min(offset + chunk, size) - 1
                        f.seek(offset)
                        data = f.read(end - offset + 1)
                        resp = self.http.put(session_url, data=data, timeout=300, headers={
                            **auth, "Content-Type": ctype, "Content-Length": str(len(data)),
                            "Content-Range": f"bytes {offset}-{end}/{size}"})
                    if resp.status_code >= 500:
                        raise _Network(f"HTTP {resp.status_code}")
                except (requests.RequestException, _Network, ApiError) as exc:
                    # Сеть пропала, в том числе пока обновлялся токен, — докачиваем.
                    if isinstance(exc, ApiError) and exc.code != "network":
                        raise
                    failures += 1
                    if failures > MAX_FAILURES:
                        raise ApiError("network", str(exc), "Связь с YouTube оборвалась несколько "
                                       "раз подряд. Проверь интернет и нажми «Повторить».") from exc
                    time.sleep(2 ** failures)
                    probe = True
                    continue
                probe = False
                if resp.status_code in (200, 201):
                    progress_cb(100)
                    return resp.json()["id"]
                if resp.status_code == 308:
                    new_offset = _next_offset(resp)
                    if new_offset > offset:
                        failures = 0  # дело движется: считаем только обрывы подряд
                    offset = new_offset
                    progress_cb(int(offset * 100 / size))
                    continue
                raise _error_from(resp)


    def daily_report(self, token, start, end):
        data = self._get(ANALYTICS_URL, token, {
            "ids": "channel==MINE", "startDate": start, "endDate": end, "dimensions": "day",
            "metrics": "views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes",
            "sort": "day"})
        names = {"day": "day", "views": "views", "estimatedMinutesWatched": "minutes",
                 "subscribersGained": "subs_gained", "subscribersLost": "subs_lost",
                 "likes": "likes"}
        cols = [names.get(h["name"], h["name"]) for h in data.get("columnHeaders", [])]
        return [dict(zip(cols, row)) for row in data.get("rows") or []]


    def recent_videos(self, token, uploads_playlist, limit=50):
        if not uploads_playlist:
            return []
        items = self._get(API + "/playlistItems", token, {
            "part": "contentDetails", "playlistId": uploads_playlist,
            "maxResults": min(limit, 50)}).get("items") or []
        ids = [i["contentDetails"]["videoId"] for i in items if i.get("contentDetails")]
        if not ids:
            return []
        data = self._get(API + "/videos", token, {"part": "snippet,statistics", "id": ",".join(ids),
                                                  "maxResults": 50})
        out = []
        for v in data.get("items") or []:
            sn, st = v.get("snippet", {}), v.get("statistics", {})
            thumbs = sn.get("thumbnails") or {}
            out.append({"video_id": v["id"], "title": sn.get("title", ""),
                        "url": f"https://youtu.be/{v['id']}",
                        "cover_url": (thumbs.get("medium") or thumbs.get("default") or {}).get("url", ""),
                        "published_at": sn.get("publishedAt", ""),
                        "views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")),
                        "comments": _int(st.get("commentCount")), "shares": None})
        return out
