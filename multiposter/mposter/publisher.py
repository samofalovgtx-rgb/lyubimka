"""Очередь публикаций: проверка формы и фоновая загрузка в TikTok и YouTube."""
import logging
import os
import re
import threading
import time

from . import PLATFORMS
from .errors import ApiError
from .tiktok import caption_length, friendly_error as tiktok_friendly
from .youtube import validate_title

log = logging.getLogger("mposter.publisher")

TIKTOK_CAPTION_MAX = 2200
YOUTUBE_DESCRIPTION_MAX_BYTES = 5000
YOUTUBE_TAGS_MAX = 500
YT_PRIVACY = ("public", "unlisted", "private")
INTERRUPTED_CHECK_TEXT = ("Программа закрылась, пока TikTok обрабатывал видео. Проверь профиль "
                          "в TikTok: скорее всего, видео уже вышло. Повторять не нужно — будет дубль.")
CHECK_TEXT = ("TikTok всё ещё обрабатывает видео. Проверь профиль в TikTok через несколько "
              "минут — повторно выкладывать не нужно.")
MISSING_FILE = "Файл видео не найден. Загрузи его заново."


# ---------- тексты ----------
def parse_hashtags(text: str):
    seen, out = set(), []
    for raw in re.split(r"[\s,;]+", text or ""):
        tag = raw.lstrip("#").strip()
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            out.append(tag)
    return out


def tiktok_caption(caption: str, hashtags: str) -> str:
    parts = [(caption or "").strip()] + [f"#{t}" for t in parse_hashtags(hashtags)]
    return " ".join(p for p in parts if p)


def youtube_texts(caption: str, hashtags: str):
    tags = parse_hashtags(hashtags)
    # YouTube не принимает < и > в описании: меняем на похожие ‹ ›, чтобы «<3» не ломало загрузку.
    desc = (caption or "").strip().replace("<", "‹").replace(">", "›")
    if tags:
        desc = (desc + "\n\n" if desc else "") + " ".join(f"#{t}" for t in tags)
    kept, total = [], 0
    for t in tags:
        total += len(t) + (2 if " " in t else 0) + (1 if kept else 0)
        if total > YOUTUBE_TAGS_MAX:
            break
        kept.append(t)
    return desc, kept


# ---------- проверка формы ----------
def validate(form: dict, accounts: list) -> list:
    errors = []
    by_id = {a["id"]: a for a in accounts}
    if not form.get("media_path"):
        errors.append("Выбери видео.")
    ids = form.get("account_ids") or []
    if not ids:
        errors.append("Отметь хотя бы один аккаунт.")
    chosen = []
    for acc_id in ids:
        acc = by_id.get(acc_id)
        if acc is None:
            errors.append("Один из аккаунтов не найден — обнови страницу.")
        elif acc["status"] == "needs_reconnect":
            errors.append(f"Переподключи аккаунт «{acc['display_name']}»: доступ истёк.")
        else:
            chosen.append(acc)
    platforms = {a["platform"] for a in chosen}
    if "tiktok" in platforms:
        tt = form.get("tiktok") or {}
        cap = tiktok_caption(form.get("caption", ""), form.get("hashtags", ""))
        if caption_length(cap) > TIKTOK_CAPTION_MAX:
            errors.append(f"Подпись для TikTok вместе с хэштегами длиннее {TIKTOK_CAPTION_MAX} "
                          f"символов ({caption_length(cap)}).")
        if tt.get("mode") not in ("direct", "inbox"):
            errors.append("Выбери режим публикации в TikTok.")
        if tt.get("mode") == "direct":
            if not tt.get("privacy_level"):
                errors.append("Выбери, кто увидит видео в TikTok.")
            if tt.get("commercial") and not (tt.get("brand_organic") or tt.get("brand_content")):
                errors.append("Выбери тип коммерческого контента TikTok: «Ваш бренд» или "
                              "«Брендированный контент».")
            if tt.get("commercial") and tt.get("brand_content") \
                    and tt.get("privacy_level") == "SELF_ONLY":
                errors.append("Брендированный контент нельзя публиковать с приватностью "
                              "«Только я».")
    if "youtube" in platforms:
        yt = form.get("youtube") or {}
        title_error = validate_title(form.get("yt_title", ""))
        if title_error:
            errors.append(title_error)
        desc, _ = youtube_texts(form.get("caption", ""), form.get("hashtags", ""))
        size = len(desc.encode("utf-8"))
        if size > YOUTUBE_DESCRIPTION_MAX_BYTES:
            errors.append(f"Описание для YouTube длиннее {YOUTUBE_DESCRIPTION_MAX_BYTES} байт "
                          f"({size}; русская буква занимает 2 байта). Сократи подпись.")
        if yt.get("made_for_kids") not in (True, False):
            errors.append("Укажи для YouTube, снято ли видео для детей.")
        if yt.get("privacy") not in YT_PRIVACY:
            errors.append("Выбери доступ к видео на YouTube.")
    return errors


# ---------- очередь ----------
class Publisher:
    def __init__(self, store, accounts, clients, poll_interval=5.0, poll_timeout=600.0):
        self.store = store
        self.accounts = accounts
        self.clients = clients
        self.poll_interval = poll_interval
        self.poll_timeout = poll_timeout
        self._events = {p: threading.Event() for p in PLATFORMS}
        self._stop = threading.Event()
        self._threads = []

    def enqueue(self, form: dict) -> list:
        ids = []
        caption, hashtags = form.get("caption", ""), form.get("hashtags", "")
        for acc_id in form["account_ids"]:
            acc = self.store.get_account(acc_id)
            if acc["platform"] == "tiktok":
                text = tiktok_caption(caption, hashtags)
                title = (caption or "").strip().split("\n")[0][:100] or form.get("media_name", "")
                options = {**(form.get("tiktok") or {}), "duration": form.get("duration")}
            else:
                text, tags = youtube_texts(caption, hashtags)
                title = (form.get("yt_title") or "").strip()
                options = {**(form.get("youtube") or {}), "tags": tags}
            ids.append(self.store.create_post(
                account_id=acc_id, platform=acc["platform"], account_label=acc["display_name"],
                media_path=form["media_path"], media_name=form.get("media_name", ""),
                title=title, description=text, options=options, status="queued", progress=0))
            self._events[acc["platform"]].set()
        return ids

    def retry(self, post_id) -> bool:
        post = self.store.get_post(post_id)
        if not post or post["status"] != "failed":
            return False
        self.store.update_post(post_id, status="queued", progress=0, error=None,
                               publish_id=None, remote_id=None, url=None)
        self._events[post["platform"]].set()
        return True

    def start(self):
        self.store.mark_interrupted(check_text=INTERRUPTED_CHECK_TEXT)
        self._stop.clear()
        for platform in PLATFORMS:
            t = threading.Thread(target=self._loop, args=(platform,), daemon=True,
                                 name=f"publisher-{platform}")
            t.start()
            self._threads.append(t)

    def stop(self):
        self._stop.set()
        for ev in self._events.values():
            ev.set()
        for t in self._threads:
            t.join(timeout=5)
        self._threads = []

    def _loop(self, platform):
        while not self._stop.is_set():
            try:
                worked = self.run_once(platform)
            except Exception:  # pragma: no cover - защита фонового потока
                log.exception("publisher loop")
                worked = False
            if not worked:
                self._events[platform].wait(2)
                self._events[platform].clear()

    def run_once(self, platform) -> bool:
        post = self.store.next_queued_post(platform)
        if post is None:
            return False
        self._process(post)
        return True

    # ---------- обработка ----------
    def _progress(self, post_id):
        last = {"value": -1}

        def cb(value):
            value = max(0, min(100, int(value)))
            if value != last["value"]:
                last["value"] = value
                self.store.update_post(post_id, progress=value)
        return cb

    def _process(self, post):
        pid = post["id"]
        self.store.update_post(pid, status="uploading", progress=0, error=None)
        try:
            if not os.path.isfile(post["media_path"] or ""):
                raise ApiError("missing_file", friendly=MISSING_FILE)
            if post["platform"] == "tiktok":
                self._tiktok(post)
            else:
                self._youtube(post)
        except ApiError as exc:
            if exc.reconnect and post.get("account_id"):
                self.accounts.mark_reconnect(post["account_id"])
            self.store.update_post(pid, status="failed", error=exc.friendly)
        except Exception as exc:
            log.exception("publish failed")
            self.store.update_post(pid, status="failed", error=f"Непредвиденная ошибка: {exc}")

    def _tiktok(self, post):
        pid, acc_id, opts = post["id"], post["account_id"], post["options"]
        client = self.clients.tiktok()
        acc = self.store.get_account(acc_id)
        info = client.creator_info(self.accounts.valid_token(acc_id))
        max_sec = info.get("max_video_post_duration_sec")
        duration = opts.get("duration")
        if max_sec and duration and float(duration) > float(max_sec):
            raise ApiError("too_long", friendly=(
                f"Видео длиннее, чем разрешено этому аккаунту TikTok: {int(float(duration))} с "
                f"при максимуме {int(max_sec)} с."))
        mode = opts.get("mode", "direct")
        post_info = None
        if mode == "direct":
            privacy = opts.get("privacy_level")
            if privacy not in (info.get("privacy_level_options") or []):
                raise ApiError("privacy_level_option_mismatch",
                               friendly=tiktok_friendly("privacy_level_option_mismatch"))
            commercial = bool(opts.get("commercial"))
            post_info = {
                "title": post["description"] or "",
                "privacy_level": privacy,
                "disable_comment": (not opts.get("allow_comment")) or bool(info.get("comment_disabled")),
                "disable_duet": (not opts.get("allow_duet")) or bool(info.get("duet_disabled")),
                "disable_stitch": (not opts.get("allow_stitch")) or bool(info.get("stitch_disabled")),
                "video_cover_timestamp_ms": 1000,
                "brand_content_toggle": commercial and bool(opts.get("brand_content")),
                "brand_organic_toggle": commercial and bool(opts.get("brand_organic")),
            }
        size = os.path.getsize(post["media_path"])
        publish_id, upload_url = client.init_upload(self.accounts.valid_token(acc_id), mode,
                                                    post_info, size)
        self.store.update_post(pid, publish_id=publish_id)
        try:
            client.upload_file(upload_url, post["media_path"], size, self._progress(pid))
        except ApiError:
            # Ответ на последнюю часть мог потеряться, а файл уже у TikTok: тогда он его
            # опубликует сам, и «Повторить» дало бы дубль.
            if not self._tiktok_has_file(client, acc_id, publish_id, size):
                raise
        self.store.update_post(pid, status="processing", progress=100)
        # С этого момента TikTok опубликует видео и без нас: ошибки опроса не делают
        # публикацию «неудачной», иначе «Повторить» выложило бы видео второй раз.
        deadline = time.time() + self.poll_timeout
        while True:
            try:
                st = client.fetch_status(self.accounts.valid_token(acc_id), publish_id)
            except ApiError as exc:
                if exc.reconnect:
                    self.accounts.mark_reconnect(acc_id)
                    self.store.update_post(pid, status="check", error=CHECK_TEXT,
                                           url=acc.get("profile_url") or "")
                    return
                log.warning("tiktok status poll: %s", exc.code)
                st = {}
            status = st.get("status")
            if status == "PUBLISH_COMPLETE":
                ids = st.get("post_ids") or []
                url = (f"https://www.tiktok.com/@{acc['username']}/video/{ids[0]}"
                       if ids and acc.get("username") else acc.get("profile_url") or "")
                self.store.update_post(pid, status="published", url=url,
                                       remote_id=ids[0] if ids else None)
                return
            if status == "SEND_TO_USER_INBOX":
                self.store.update_post(pid, status="inbox", url=acc.get("profile_url") or "")
                return
            if status == "FAILED":
                reason = st.get("fail_reason") or "unknown"
                raise ApiError(reason, friendly=tiktok_friendly(reason))
            if time.time() >= deadline or self._stop.is_set():
                self.store.update_post(pid, status="check", error=CHECK_TEXT,
                                       url=acc.get("profile_url") or "")
                return
            time.sleep(self.poll_interval)

    def _tiktok_has_file(self, client, acc_id, publish_id, size) -> bool:
        try:
            st = client.fetch_status(self.accounts.valid_token(acc_id), publish_id)
        except ApiError:
            return False
        return int(st.get("uploaded_bytes") or 0) >= size or st.get("status") in (
            "PROCESSING_DOWNLOAD", "SEND_TO_USER_INBOX", "PUBLISH_COMPLETE")

    def _youtube(self, post):
        pid, acc_id, opts = post["id"], post["account_id"], post["options"]
        client = self.clients.youtube()
        size = os.path.getsize(post["media_path"])
        metadata = {"title": post["title"], "description": post["description"] or "",
                    "tags": opts.get("tags") or [], "privacy": opts.get("privacy", "private"),
                    "made_for_kids": bool(opts.get("made_for_kids")),
                    "category": str(opts.get("category") or "22")}
        video_id = client.upload(lambda: self.accounts.valid_token(acc_id), post["media_path"],
                                 size, metadata, self._progress(pid))
        self.store.update_post(pid, status="published", progress=100, remote_id=video_id,
                               url=f"https://youtu.be/{video_id}")
