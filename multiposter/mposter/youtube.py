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
            raise ApiError(code, data.get("error_description", ""),
                           reconnect=code in ("invalid_grant", "unauthorized_client"))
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
