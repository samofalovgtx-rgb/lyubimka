"""Bot state: one JSON document, encrypted at rest.

The repository is public and, in the cloud, the state travels through the GitHub Actions
cache, so only ciphertext ever leaves the process. The key is derived from the bot token:
whoever does not know the token cannot read the state. If the file is missing or cannot be
decrypted (a new token, a damaged cache entry) the bot starts from a clean state.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from .models import Job

STATE_VERSION = 1
STATE_FILE = "state.enc"
_KEY_CONTEXT = b"freelance-task-watcher/state/v1\x00"
MAX_SEEN = 30000
MAX_SENT = 600
MAX_EARNINGS = 2000
SENT_TTL_DAYS = 45
DRAFT_TTL_DAYS = 14
STATS_WEEKS_KEPT = 60

COUNTERS = ("fetched", "new", "matched", "sent", "saved", "applied", "dismissed")


def derive_key(token: str) -> bytes:
    """Fernet key from the bot token (SHA-256, url-safe base64)."""
    digest = hashlib.sha256(_KEY_CONTEXT + token.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt_state(data: dict[str, Any], token: str) -> bytes:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return Fernet(derive_key(token)).encrypt(zlib.compress(raw, 6))


def decrypt_state(blob: bytes, token: str) -> dict[str, Any]:
    """Raises InvalidToken (wrong key / damaged) or ValueError (not our format)."""
    raw = Fernet(derive_key(token)).decrypt(blob.strip())
    try:
        data = json.loads(zlib.decompress(raw).decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("state payload is damaged") from exc
    if not isinstance(data, dict):
        raise ValueError("state payload is not an object")
    return data


def _fresh(now: datetime) -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "created_at": now.isoformat(),
        "owner_chat_id": None,
        "update_offset": 0,
        "bootstrapped": False,
        "seen": {},
        "seen_fp": {},
        "queue": [],
        "sent": {},
        "settings": {},
        "keywords": {"add": {}, "remove": {}},
        "sources_toggle": {},
        "sources": {},
        "cursors": {},
        "rates": {},
        "stats": {},
        "earnings": [],
        "last_cycle": {},
        "markers": {},
        "ai": {},
        "counter": 0,
    }


class State:
    """A thin, typed wrapper around the state dictionary."""

    def __init__(self, data: dict[str, Any] | None = None, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        base = _fresh(now)
        if isinstance(data, dict):
            for key, default in base.items():
                value = data.get(key, default)
                # a damaged field of the wrong type falls back to its default
                base[key] = value if isinstance(value, type(default)) or default is None else default
        self.data = base
        self.data["version"] = STATE_VERSION
        self.origin = "fresh"     # "fresh" | "loaded" | "undecryptable" | "corrupt"

    # -- simple accessors ----------------------------------------------------------------------
    @property
    def owner_chat_id(self) -> int | None:
        value = self.data.get("owner_chat_id")
        return int(value) if isinstance(value, int) and not isinstance(value, bool) else None

    @owner_chat_id.setter
    def owner_chat_id(self, value: int | None) -> None:
        self.data["owner_chat_id"] = value

    @property
    def bootstrapped(self) -> bool:
        return bool(self.data.get("bootstrapped"))

    @property
    def queue(self) -> list[dict[str, Any]]:
        return self.data["queue"]

    @property
    def sent(self) -> dict[str, dict[str, Any]]:
        return self.data["sent"]

    @property
    def settings_overrides(self) -> dict[str, Any]:
        return self.data["settings"]

    @property
    def markers(self) -> dict[str, Any]:
        return self.data["markers"]

    def health(self, source: str) -> dict[str, Any]:
        return self.data["sources"].setdefault(
            source,
            {
                "last_success": None, "last_error": "", "last_error_at": None, "fail_streak": 0,
                "items_last": 0, "items_total": 0, "alerted": False, "unavailable": "",
                "notes": "", "skipped_last": 0, "backoff_until": None, "primed": False,
                "empty_streak": 0,
            },
        )

    # -- seen / de-duplication -----------------------------------------------------------------
    def is_seen(self, job: Job) -> bool:
        if job.uid in self.data["seen"]:
            return True
        fingerprint = job.fingerprint()
        return bool(fingerprint and fingerprint in self.data["seen_fp"])

    def mark_seen(self, job: Job, now: datetime) -> None:
        stamp = int(now.timestamp())
        self.data["seen"][job.uid] = stamp
        fingerprint = job.fingerprint()
        if fingerprint:
            self.data["seen_fp"][fingerprint] = stamp

    # -- short ids for buttons -----------------------------------------------------------------
    def new_sid(self) -> str:
        self.data["counter"] = int(self.data.get("counter") or 0) + 1
        number = self.data["counter"]
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        out = ""
        while number:
            number, rest = divmod(number, 36)
            out = digits[rest] + out
        return out or "0"

    # -- statistics ----------------------------------------------------------------------------
    @staticmethod
    def week_key(local_now: datetime) -> str:
        year, week, _ = local_now.isocalendar()
        return f"{year}-W{week:02d}"

    def bump(self, counter: str, local_now: datetime, amount: int = 1) -> None:
        week = self.data["stats"].setdefault(self.week_key(local_now), {})
        week[counter] = max(0, int(week.get(counter) or 0) + amount)

    def week_stats(self, key: str) -> dict[str, int]:
        week = self.data["stats"].get(key) or {}
        return {name: int(week.get(name) or 0) for name in COUNTERS}

    # -- housekeeping --------------------------------------------------------------------------
    def prune(self, now: datetime, seen_ttl_days: int, queue_ttl_hours: int, queue_max: int) -> None:
        stamp = int(now.timestamp())
        seen_limit = stamp - seen_ttl_days * 86400
        for name in ("seen", "seen_fp"):
            table = {k: v for k, v in self.data[name].items() if isinstance(v, (int, float)) and v >= seen_limit}
            if len(table) > MAX_SEEN:
                newest = sorted(table.items(), key=lambda kv: kv[1], reverse=True)[:MAX_SEEN]
                table = dict(newest)
            self.data[name] = table

        queue_limit = stamp - queue_ttl_hours * 3600
        queue = [q for q in self.queue if isinstance(q, dict) and int(q.get("queued_at") or 0) >= queue_limit]
        queue.sort(key=queue_sort_key)
        self.data["queue"] = queue[:queue_max]

        sent_limit = stamp - SENT_TTL_DAYS * 86400
        draft_limit = stamp - DRAFT_TTL_DAYS * 86400
        sent = {}
        for sid, record in self.sent.items():
            if not isinstance(record, dict):
                continue
            ts = int(record.get("ts") or 0)
            keep_forever = record.get("status") == "saved"
            if ts < sent_limit and not keep_forever:
                continue
            if ts < draft_limit and record.get("draft"):
                record["draft"] = ""
            sent[sid] = record
        if len(sent) > MAX_SENT:
            ordered = sorted(sent.items(), key=lambda kv: int(kv[1].get("ts") or 0), reverse=True)
            sent = dict(ordered[:MAX_SENT])
        self.data["sent"] = sent

        weeks = sorted(self.data["stats"].keys())
        for old in weeks[:-STATS_WEEKS_KEPT]:
            self.data["stats"].pop(old, None)
        if len(self.data["earnings"]) > MAX_EARNINGS:
            self.data["earnings"] = self.data["earnings"][-MAX_EARNINGS:]


def queue_sort_key(entry: dict[str, Any]) -> tuple[float, float]:
    """Best score first, then the freshest."""
    score = (entry.get("score") or {}).get("score") or 0
    return (-float(score), -float(entry.get("queued_at") or 0))


# --- files ------------------------------------------------------------------------------------


def load_state(path: Path, token: str, now: datetime | None = None) -> State:
    """Load and decrypt the state; on any problem return a clean state (never raises)."""
    now = now or datetime.now(timezone.utc)
    try:
        blob = Path(path).read_bytes()
    except OSError:
        return State(None, now)
    try:
        data = decrypt_state(blob, token)
    except InvalidToken:
        state = State(None, now)
        state.origin = "undecryptable"
        _set_aside(path, now)
        return state
    except (ValueError, TypeError):
        state = State(None, now)
        state.origin = "corrupt"
        _set_aside(path, now)
        return state
    state = State(data, now)
    state.origin = "loaded"
    return state


def _set_aside(path: Path, now: datetime) -> None:
    """Keep an unreadable state file under another name instead of silently overwriting it."""
    try:
        backup = Path(path).with_name(f"{Path(path).name}.unreadable")
        os.replace(path, backup)
    except OSError:
        pass


def save_state(path: Path, token: str, state: State) -> None:
    """Encrypt and write atomically (write to a temp file, then replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = encrypt_state(state.data, token)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(blob)
    os.replace(temp, path)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def age(value: Any, now: datetime) -> timedelta | None:
    parsed = parse_iso(value)
    return (now - parsed) if parsed else None
