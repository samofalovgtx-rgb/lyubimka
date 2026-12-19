"""PKCE и реестр незавершённых входов."""
import base64
import hashlib
import secrets
import threading
import time

VERIFIER_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"


def make_pkce(kind: str):
    """kind='hex' — для TikTok (hex SHA-256), kind='b64' — для Google (base64url без '=')."""
    verifier = "".join(secrets.choice(VERIFIER_ALPHABET) for _ in range(64))
    digest = hashlib.sha256(verifier.encode("ascii"))
    if kind == "hex":
        return verifier, digest.hexdigest()
    if kind == "b64":
        return verifier, base64.urlsafe_b64encode(digest.digest()).decode("ascii").rstrip("=")
    raise ValueError(kind)


class Pending:
    def __init__(self, ttl: float = 15 * 60):
        self.ttl = ttl
        self._items = {}
        self._lock = threading.Lock()

    def start(self, provider: str, slot: int):
        kind = "hex" if provider == "tiktok" else "b64"
        verifier, challenge = make_pkce(kind)
        state = secrets.token_urlsafe(24)
        with self._lock:
            self._items[state] = {"provider": provider, "slot": slot, "verifier": verifier,
                                  "challenge": challenge, "created": time.time()}
        return state, verifier

    def challenge(self, state: str):
        with self._lock:
            item = self._items.get(state)
            return item["challenge"] if item else None

    def pop(self, state: str):
        with self._lock:
            item = self._items.pop(state, None)
        if item is None or time.time() - item["created"] > self.ttl:
            return None
        return item
