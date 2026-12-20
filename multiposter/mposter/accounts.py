"""Подключённые аккаунты: вход, хранение и обновление токенов."""
import threading
import time

from .errors import ApiError
from .tiktok import TikTokClient
from .youtube import SCOPES as GOOGLE_SCOPES, YouTubeClient

REFRESH_MARGIN = 5 * 60
PLATFORM_NAMES = {"tiktok": "TikTok", "youtube": "YouTube"}


class Clients:
    """Создаёт клиентов платформ из ключей, сохранённых во вкладке «Настройки»."""

    def __init__(self, store):
        self.store = store

    def tiktok(self) -> TikTokClient:
        key = self.store.get_setting("tiktok_client_key")
        secret = self.store.get_setting("tiktok_client_secret", secret=True)
        if not key or not secret:
            raise ApiError("no_keys", friendly="Сначала введи Client Key и Client Secret "
                                               "приложения TikTok во вкладке «Настройки».")
        return TikTokClient(key, secret)

    def youtube(self) -> YouTubeClient:
        cid = self.store.get_setting("google_client_id")
        secret = self.store.get_setting("google_client_secret", secret=True)
        if not cid or not secret:
            raise ApiError("no_keys", friendly="Сначала введи Client ID и Client Secret "
                                               "Google во вкладке «Настройки».")
        return YouTubeClient(cid, secret)

    def for_platform(self, platform):
        return self.tiktok() if platform == "tiktok" else self.youtube()


class AccountService:
    def __init__(self, store, clients):
        self.store = store
        self.clients = clients
        self._locks = {}
        self._guard = threading.Lock()

    def _lock(self, account_id):
        with self._guard:
            return self._locks.setdefault(account_id, threading.Lock())

    def valid_token(self, account_id) -> str:
        with self._lock(account_id):
            acc = self.store.get_account(account_id)
            if acc is None:
                raise ApiError("no_account", friendly="Аккаунт не подключён.")
            if acc["status"] == "needs_reconnect":
                raise ApiError("needs_reconnect", reconnect=True)
            if (acc["expires_at"] or 0) - time.time() > REFRESH_MARGIN:
                return acc["access_token"]
            client = self.clients.for_platform(acc["platform"])
            try:
                tok = client.refresh(acc["refresh_token"])
            except ApiError as exc:
                if exc.reconnect:
                    self.store.update_account(account_id, status="needs_reconnect")
                raise
            self.store.update_account(
                account_id, access_token=tok["access_token"],
                refresh_token=tok.get("refresh_token") or acc["refresh_token"],
                expires_at=tok["expires_at"],
                refresh_expires_at=tok.get("refresh_expires_at") or acc["refresh_expires_at"],
                status="ok")
            return tok["access_token"]

    def mark_reconnect(self, account_id):
        self.store.update_account(account_id, status="needs_reconnect")

    def complete_connect(self, provider: str, slot: int, tokens: dict) -> int:
        token = tokens["access_token"]
        if provider == "youtube" and tokens.get("scope"):
            granted = set(tokens["scope"].split())
            if not set(GOOGLE_SCOPES.split()) <= granted:
                raise ApiError("scope_missing", friendly=(
                    "Google дал не все разрешения. Нажми «Подключить» ещё раз и на странице Google "
                    "отметь все галочки (или «Выбрать всё»)."))
        if provider == "tiktok":
            user = self.clients.tiktok().user_info(token)
            external_id = tokens.get("open_id") or user.get("open_id")
            username = user.get("username", "")
            fields = {
                "display_name": user.get("display_name") or username or "TikTok",
                "username": username, "avatar_url": user.get("avatar_url", ""),
                "profile_url": user.get("profile_deep_link")
                or (f"https://www.tiktok.com/@{username}" if username else ""),
                "extra": {}}
        elif provider == "youtube":
            ch = self.clients.youtube().channel(token)
            external_id = ch["id"]
            fields = {"display_name": ch["title"] or "YouTube", "username": ch.get("handle", ""),
                      "avatar_url": ch.get("avatar_url", ""),
                      "profile_url": f"https://www.youtube.com/channel/{ch['id']}",
                      "extra": {"uploads_playlist": ch.get("uploads_playlist", "")}}
        else:
            raise ValueError(provider)
        existing = self.store.find_account_by_external(provider, external_id)
        if existing and existing["slot"] != slot:
            raise ApiError("duplicate", friendly=(
                f"Этот аккаунт {PLATFORM_NAMES[provider]} уже подключён в слоте "
                f"{existing['slot']}. Войди в другой аккаунт."))
        current = next((a for a in self.store.list_accounts()
                        if a["platform"] == provider and a["slot"] == slot), None)
        if current and current["external_id"] != external_id:
            # Иначе новый аккаунт молча занял бы место старого вместе с его историей и графиком.
            raise ApiError("slot_taken", friendly=(
                f"В слоте {slot} подключён другой аккаунт — «{current['display_name']}». "
                f"Войди именно в него. Чтобы поставить сюда новый аккаунт, сначала нажми «Отключить»."))
        return self.store.upsert_account(
            provider, slot, external_id=external_id,
            access_token=token, refresh_token=tokens.get("refresh_token", ""),
            expires_at=tokens["expires_at"], refresh_expires_at=tokens.get("refresh_expires_at"),
            scope=tokens.get("scope", ""), status="ok", **fields)

    def disconnect(self, account_id):
        self.store.delete_account(account_id)


PUBLIC_FIELDS = ("id", "platform", "slot", "display_name", "username", "avatar_url",
                 "profile_url", "status", "connected_at")


def public_view(acc: dict) -> dict:
    """Аккаунт без токенов — то, что можно отдавать в интерфейс."""
    return {k: acc.get(k) for k in PUBLIC_FIELDS}
