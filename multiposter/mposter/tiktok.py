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
                    "invalid_client", "token_expired", "refresh_token_invalid"}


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
            raise ApiError(code, data.get("error_description", ""),
                           reconnect=code in _RECONNECT_CODES or "grant" in code)
        return _tokenset(data, old_refresh)

    def exchange_code(self, code: str, redirect_uri: str, verifier: str) -> dict:
        return self._token({"code": code, "grant_type": "authorization_code",
                            "redirect_uri": redirect_uri, "code_verifier": verifier})

    def refresh(self, refresh_token: str) -> dict:
        return self._token({"grant_type": "refresh_token", "refresh_token": refresh_token},
                           old_refresh=refresh_token)
