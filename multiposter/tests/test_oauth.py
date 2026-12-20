import base64
import hashlib
import time
from urllib.parse import parse_qs, urlparse

import pytest
import responses

from mposter import oauth
from mposter.errors import ApiError
from mposter.tiktok import TikTokClient
from mposter.youtube import YouTubeClient

REDIRECT = "http://127.0.0.1:47321/callback/"


def test_tiktok_challenge_is_hex_sha256():
    verifier, challenge = oauth.make_pkce("hex")
    assert len(verifier) == 64
    assert set(verifier) <= set(oauth.VERIFIER_ALPHABET)
    assert challenge == hashlib.sha256(verifier.encode()).hexdigest()


def test_google_challenge_is_b64url_nopad():
    verifier, challenge = oauth.make_pkce("b64")
    digest = hashlib.sha256(verifier.encode()).digest()
    assert challenge == base64.urlsafe_b64encode(digest).decode().rstrip("=")
    assert "=" not in challenge


def test_pending_state_single_use():
    pending = oauth.Pending()
    state, verifier = pending.start("tiktok", 3)
    item = pending.pop(state)
    assert item["provider"] == "tiktok" and item["slot"] == 3
    assert item["verifier"] == verifier
    assert pending.pop(state) is None
    assert pending.pop("nope") is None


def test_pending_state_expires():
    pending = oauth.Pending(ttl=0.01)
    state, _ = pending.start("youtube", 1)
    time.sleep(0.02)
    assert pending.pop(state) is None


def test_tiktok_auth_url_params():
    url = TikTokClient("ck", "cs").auth_url(REDIRECT, "st", "ch")
    parsed = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert url.startswith("https://www.tiktok.com/v2/auth/authorize/")
    assert q["client_key"] == "ck"
    assert q["scope"] == ("user.info.basic,user.info.profile,user.info.stats,"
                          "video.list,video.publish,video.upload")
    assert q["response_type"] == "code"
    assert q["redirect_uri"] == REDIRECT
    assert q["state"] == "st"
    assert q["code_challenge"] == "ch"
    assert q["code_challenge_method"] == "S256"


@responses.activate
def test_tiktok_exchange_parses_tokens():
    responses.post("https://open.tiktokapis.com/v2/oauth/token/", json={
        "access_token": "act", "expires_in": 86400, "open_id": "oid",
        "refresh_expires_in": 31536000, "refresh_token": "rft",
        "scope": "user.info.basic,video.publish", "token_type": "Bearer"})
    before = time.time()
    tok = TikTokClient("ck", "cs").exchange_code("CODE", REDIRECT, "VER")
    body = parse_qs(responses.calls[0].request.body)
    assert body["code_verifier"] == ["VER"]
    assert body["grant_type"] == ["authorization_code"]
    assert body["client_secret"] == ["cs"]
    assert tok["access_token"] == "act" and tok["refresh_token"] == "rft"
    assert tok["open_id"] == "oid"
    assert before + 86400 - 5 <= tok["expires_at"] <= time.time() + 86400
    assert tok["refresh_expires_at"] > tok["expires_at"]


@responses.activate
def test_tiktok_error_body_raises_apierror():
    responses.post("https://open.tiktokapis.com/v2/oauth/token/", json={
        "error": "invalid_grant", "error_description": "Authorization code is expired.",
        "log_id": "x"}, status=400)
    with pytest.raises(ApiError) as exc:
        TikTokClient("ck", "cs").refresh("old")
    assert exc.value.code == "invalid_grant"
    assert exc.value.reconnect is True
    assert "Переподключи" in exc.value.friendly


def test_google_auth_url_params():
    url = YouTubeClient("cid", "sec").auth_url(REDIRECT, "st", "ch")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    assert q["client_id"] == "cid"
    assert q["access_type"] == "offline"
    assert q["prompt"] == "consent select_account"
    assert q["code_challenge_method"] == "S256"
    assert set(q["scope"].split()) == {
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly"}


@responses.activate
def test_google_refresh_keeps_old_refresh_token():
    responses.post("https://oauth2.googleapis.com/token", json={
        "access_token": "new", "expires_in": 3599, "scope": "s", "token_type": "Bearer"})
    tok = YouTubeClient("cid", "sec").refresh("RT")
    assert tok["access_token"] == "new"
    assert tok["refresh_token"] == "RT"


@responses.activate
def test_google_refresh_invalid_grant_sets_reconnect():
    responses.post("https://oauth2.googleapis.com/token", status=400, json={
        "error": "invalid_grant", "error_description": "Token has been expired or revoked."})
    with pytest.raises(ApiError) as exc:
        YouTubeClient("cid", "sec").refresh("RT")
    assert exc.value.reconnect is True
    assert exc.value.code == "invalid_grant"


@responses.activate
def test_tiktok_wrong_client_secret_points_to_settings():
    responses.post("https://open.tiktokapis.com/v2/oauth/token/", json={
        "error": "invalid_client", "error_description": "Client secret is invalid."})
    with pytest.raises(ApiError) as exc:
        TikTokClient("ck", "bad").refresh("RT")
    assert exc.value.reconnect is False  # аккаунты тут ни при чём — ключи в Настройках
    assert "Настройк" in exc.value.friendly


@responses.activate
def test_google_wrong_client_secret_points_to_settings():
    responses.post("https://oauth2.googleapis.com/token", status=401, json={
        "error": "invalid_client", "error_description": "Unauthorized"})
    with pytest.raises(ApiError) as exc:
        YouTubeClient("cid", "bad").refresh("RT")
    assert exc.value.reconnect is False
    assert "Настройк" in exc.value.friendly


@responses.activate
def test_google_expired_grant_explained_in_russian():
    responses.post("https://oauth2.googleapis.com/token", status=400, json={
        "error": "invalid_grant", "error_description": "Token has been expired or revoked."})
    with pytest.raises(ApiError) as exc:
        YouTubeClient("cid", "sec").refresh("RT")
    assert "Переподключи" in exc.value.friendly
