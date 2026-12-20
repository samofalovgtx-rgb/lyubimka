"""SQLite-хранилище: аккаунты, публикации, статистика, настройки."""
import json
import sqlite3
import threading
import time
from pathlib import Path

from . import crypto

INTERRUPTED_TEXT = "Прервано: программа была закрыта"
ACTIVE_STATUSES = ("uploading", "processing")

_SCHEMA = """
create table if not exists settings (key text primary key, value text);
create table if not exists accounts (
    id integer primary key autoincrement,
    platform text not null,
    slot integer not null,
    external_id text,
    display_name text,
    username text,
    avatar_url text,
    profile_url text,
    extra text,
    access_token text,
    refresh_token text,
    expires_at real,
    refresh_expires_at real,
    scope text,
    status text default 'ok',
    connected_at real,
    unique(platform, slot)
);
create table if not exists posts (
    id integer primary key autoincrement,
    account_id integer,
    platform text not null,
    account_label text,
    media_path text,
    media_name text,
    title text,
    description text,
    options text,
    status text not null,
    progress integer default 0,
    publish_id text,
    remote_id text,
    url text,
    error text,
    created_at real,
    updated_at real
);
create table if not exists snapshots (
    account_id integer, day text,
    followers integer, views integer, likes integer, videos integer, extra text,
    primary key (account_id, day)
);
create table if not exists daily (
    account_id integer, day text,
    views integer, minutes real, subs_gained integer, subs_lost integer, likes integer,
    primary key (account_id, day)
);
create table if not exists videos (
    account_id integer, video_id text,
    title text, url text, cover_url text, published_at text,
    views integer, likes integer, comments integer, shares integer,
    primary key (account_id, video_id)
);
"""

_ACCOUNT_COLS = {"external_id", "display_name", "username", "avatar_url", "profile_url",
                 "extra", "access_token", "refresh_token", "expires_at",
                 "refresh_expires_at", "scope", "status", "connected_at"}
_TOKEN_COLS = {"access_token", "refresh_token"}
_POST_COLS = {"account_id", "platform", "account_label", "media_path", "media_name", "title",
              "description", "options", "status", "progress", "publish_id", "remote_id",
              "url", "error"}
_VIDEO_COLS = ("title", "url", "cover_url", "published_at", "views", "likes", "comments",
               "shares")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("pragma journal_mode=wal")
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self):
        """Закрывает базу (на Windows иначе файл нельзя удалить или перенести)."""
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None

    # ---------- общее ----------
    def _exec(self, sql, params=()):
        with self._lock:
            cur = self._db.execute(sql, params)
            self._db.commit()
            return cur

    def _all(self, sql, params=()):
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, params).fetchall()]

    def _one(self, sql, params=()):
        rows = self._all(sql, params)
        return rows[0] if rows else None

    # ---------- настройки ----------
    def get_setting(self, key, default=None, secret=False):
        row = self._one("select value from settings where key=?", (key,))
        if row is None or row["value"] in (None, ""):
            return default
        if not secret:
            return row["value"]
        try:
            return crypto.unprotect(row["value"])
        except (OSError, ValueError):
            return default  # не расшифровать на этом ПК — программа попросит ключи заново

    def set_setting(self, key, value, secret=False):
        value = "" if value is None else str(value)
        stored = crypto.protect(value) if secret else value
        self._exec("insert into settings(key, value) values(?, ?) "
                   "on conflict(key) do update set value=excluded.value", (key, stored))

    # ---------- аккаунты ----------
    @staticmethod
    def _encode_account(fields):
        out = {}
        for key, value in fields.items():
            if key not in _ACCOUNT_COLS:
                raise KeyError(f"Неизвестное поле аккаунта: {key}")
            if key in _TOKEN_COLS:
                value = crypto.protect(value or "")
            elif key == "extra" and not isinstance(value, (str, type(None))):
                value = json.dumps(value, ensure_ascii=False)
            out[key] = value
        return out

    @staticmethod
    def _decode_account(row):
        if row is None:
            return None
        for key in _TOKEN_COLS:
            try:
                row[key] = crypto.unprotect(row.get(key))
            except (OSError, ValueError):
                # Папку перенесли на другой ПК или в другую учётную запись Windows:
                # ключ не расшифровать, аккаунт нужно просто подключить заново.
                row[key] = ""
                row["status"] = "needs_reconnect"
        row["extra"] = json.loads(row["extra"]) if row.get("extra") else {}
        return row

    def list_accounts(self):
        return [self._decode_account(r)
                for r in self._all("select * from accounts order by platform, slot")]

    def get_account(self, account_id):
        return self._decode_account(self._one("select * from accounts where id=?",
                                              (account_id,)))

    def find_account_by_external(self, platform, external_id):
        return self._decode_account(self._one(
            "select * from accounts where platform=? and external_id=?",
            (platform, external_id)))

    def upsert_account(self, platform, slot, **fields) -> int:
        fields.setdefault("connected_at", time.time())
        fields.setdefault("status", "ok")
        enc = self._encode_account(fields)
        existing = self._one("select id from accounts where platform=? and slot=?",
                             (platform, slot))
        if existing:
            blank = {c: None for c in _ACCOUNT_COLS}
            blank.update(enc)
            sets = ", ".join(f"{k}=?" for k in blank)
            self._exec(f"update accounts set {sets} where id=?",
                       (*blank.values(), existing["id"]))
            return existing["id"]
        cols = ["platform", "slot", *enc.keys()]
        marks = ", ".join("?" for _ in cols)
        cur = self._exec(f"insert into accounts({', '.join(cols)}) values({marks})",
                         (platform, slot, *enc.values()))
        return cur.lastrowid

    def update_account(self, account_id, **fields):
        if not fields:
            return
        enc = self._encode_account(fields)
        sets = ", ".join(f"{k}=?" for k in enc)
        self._exec(f"update accounts set {sets} where id=?", (*enc.values(), account_id))

    def delete_account(self, account_id):
        with self._lock:
            for table in ("accounts", "snapshots", "daily", "videos"):
                key = "id" if table == "accounts" else "account_id"
                self._db.execute(f"delete from {table} where {key}=?", (account_id,))
            self._db.commit()

    # ---------- публикации ----------
    @staticmethod
    def _decode_post(row):
        if row is None:
            return None
        row["options"] = json.loads(row["options"]) if row.get("options") else {}
        return row

    def create_post(self, **fields) -> int:
        unknown = set(fields) - _POST_COLS
        if unknown:
            raise KeyError(f"Неизвестные поля публикации: {sorted(unknown)}")
        if "options" in fields:
            fields["options"] = json.dumps(fields["options"] or {}, ensure_ascii=False)
        now = time.time()
        fields["created_at"] = fields["updated_at"] = now
        cols = list(fields)
        cur = self._exec(f"insert into posts({', '.join(cols)}) values"
                         f"({', '.join('?' for _ in cols)})", tuple(fields.values()))
        return cur.lastrowid

    def update_post(self, post_id, **fields):
        unknown = set(fields) - _POST_COLS
        if unknown:
            raise KeyError(f"Неизвестные поля публикации: {sorted(unknown)}")
        if "options" in fields:
            fields["options"] = json.dumps(fields["options"] or {}, ensure_ascii=False)
        fields["updated_at"] = time.time()
        sets = ", ".join(f"{k}=?" for k in fields)
        self._exec(f"update posts set {sets} where id=?", (*fields.values(), post_id))

    def get_post(self, post_id):
        return self._decode_post(self._one("select * from posts where id=?", (post_id,)))

    def list_posts(self, limit=200):
        return [self._decode_post(r) for r in
                self._all("select * from posts order by id desc limit ?", (limit,))]

    def next_queued_post(self, platform):
        return self._decode_post(self._one(
            "select * from posts where platform=? and status='queued' order by id limit 1",
            (platform,)))

    def media_in_use(self, failed_since: float) -> set:
        """Файлы видео, которые ещё нужны: идущие задачи и недавние неудачи (для «Повторить»)."""
        rows = self._all("select distinct media_path from posts where media_path != '' and "
                         "(status in ('queued', 'uploading', 'processing') or "
                         "(status = 'failed' and coalesce(updated_at, created_at, 0) >= ?))",
                         (failed_since,))
        return {r["media_path"] for r in rows}

    def count_active_posts(self) -> int:
        row = self._one("select count(*) as n from posts where status in "
                        "('queued', 'uploading', 'processing')")
        return row["n"]

    def mark_interrupted(self, check_text=None) -> int:
        if check_text:
            # Загрузка в TikTok уже закончилась: видео выйдет и без программы, повтор дал бы дубль.
            self._exec("update posts set status='check', error=?, updated_at=? "
                       "where status='processing' and platform='tiktok'", (check_text, time.time()))
        cur = self._exec(
            "update posts set status='failed', error=?, updated_at=? where status in (?, ?)",
            (INTERRUPTED_TEXT, time.time(), *ACTIVE_STATUSES))
        return cur.rowcount

    # ---------- статистика ----------
    def save_snapshot(self, account_id, day, followers=0, views=0, likes=0, videos=0,
                      extra=None):
        self._exec(
            "insert into snapshots(account_id, day, followers, views, likes, videos, extra) "
            "values(?, ?, ?, ?, ?, ?, ?) on conflict(account_id, day) do update set "
            "followers=excluded.followers, views=excluded.views, likes=excluded.likes, "
            "videos=excluded.videos, extra=excluded.extra",
            (account_id, day, followers, views, likes, videos,
             json.dumps(extra or {}, ensure_ascii=False)))

    def snapshots(self, account_id, since_day):
        rows = self._all("select * from snapshots where account_id=? and day>=? order by day",
                         (account_id, since_day))
        for r in rows:
            r["extra"] = json.loads(r["extra"]) if r.get("extra") else {}
        return rows

    def save_daily(self, account_id, rows):
        with self._lock:
            for r in rows:
                self._db.execute(
                    "insert into daily(account_id, day, views, minutes, subs_gained, subs_lost,"
                    " likes) values(?, ?, ?, ?, ?, ?, ?) on conflict(account_id, day) do update"
                    " set views=excluded.views, minutes=excluded.minutes,"
                    " subs_gained=excluded.subs_gained, subs_lost=excluded.subs_lost,"
                    " likes=excluded.likes",
                    (account_id, r["day"], r.get("views", 0), r.get("minutes", 0),
                     r.get("subs_gained", 0), r.get("subs_lost", 0), r.get("likes", 0)))
            self._db.commit()

    def daily(self, account_id, since_day):
        return self._all("select * from daily where account_id=? and day>=? order by day",
                         (account_id, since_day))

    def replace_videos(self, account_id, videos):
        with self._lock:
            self._db.execute("delete from videos where account_id=?", (account_id,))
            for v in videos:
                self._db.execute(
                    f"insert or replace into videos(account_id, video_id, {', '.join(_VIDEO_COLS)})"
                    f" values(?, ?, {', '.join('?' for _ in _VIDEO_COLS)})",
                    (account_id, str(v["video_id"]), *(v.get(c) for c in _VIDEO_COLS)))
            self._db.commit()

    def top_videos(self, account_id, n=10):
        return self._all("select * from videos where account_id=? "
                         "order by coalesce(views, 0) desc limit ?", (account_id, n))

    def video_totals(self, account_id):
        return self._one("select count(*) as count, coalesce(sum(views), 0) as views, "
                         "coalesce(sum(likes), 0) as likes from videos where account_id=?",
                         (account_id,))
