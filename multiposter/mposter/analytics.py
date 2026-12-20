"""Сбор статистики по аккаунтам и расчёт прироста."""
import datetime as dt
import logging
import time

from .accounts import public_view
from .errors import ApiError

log = logging.getLogger("mposter.analytics")
UPDATED_KEY = "analytics_updated_at"


def _iso_from_unix(value):
    try:
        return dt.datetime.fromtimestamp(int(value), dt.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return ""


class Analytics:
    def __init__(self, store, accounts, clients, today=None):
        self.store = store
        self.accounts = accounts
        self.clients = clients
        self.today = today or dt.date.today

    def _day(self, offset=0) -> str:
        return (self.today() - dt.timedelta(days=offset)).isoformat()

    # ---------- обновление ----------
    def refresh_account(self, acc):
        token = self.accounts.valid_token(acc["id"])
        if acc["platform"] == "tiktok":
            self._refresh_tiktok(acc, token)
        else:
            self._refresh_youtube(acc, token)

    def _refresh_tiktok(self, acc, token):
        client = self.clients.tiktok()
        user = client.user_info(token)
        videos = client.list_videos(token)
        rows = [{"video_id": v["id"],
                 "title": v.get("title") or (v.get("video_description") or "")[:120],
                 "url": v.get("share_url", ""), "cover_url": v.get("cover_image_url", ""),
                 "published_at": _iso_from_unix(v.get("create_time")),
                 "views": v.get("view_count") or 0, "likes": v.get("like_count") or 0,
                 "comments": v.get("comment_count") or 0, "shares": v.get("share_count") or 0}
                for v in videos]
        self.store.replace_videos(acc["id"], rows)
        self.store.save_snapshot(acc["id"], self._day(), followers=user.get("follower_count", 0),
                                 views=sum(r["views"] for r in rows),
                                 likes=user.get("likes_count", 0),
                                 videos=user.get("video_count", len(rows)))
        updates = {k: v for k, v in (("display_name", user.get("display_name")),
                                     ("avatar_url", user.get("avatar_url")),
                                     ("username", user.get("username"))) if v}
        if updates:
            self.store.update_account(acc["id"], **updates)

    def _refresh_youtube(self, acc, token):
        client = self.clients.youtube()
        ch = client.channel(token)
        videos = client.recent_videos(token, ch.get("uploads_playlist", ""))
        self.store.replace_videos(acc["id"], videos)
        try:
            self.store.save_daily(acc["id"], client.daily_report(token, self._day(28), self._day()))
        except ApiError as exc:
            # Нет разрешения только на аналитику — канал всё равно может публиковать.
            if exc.reconnect and exc.code != "insufficientPermissions":
                raise
            log.warning("YouTube Analytics недоступен: %s", exc)
        self.store.save_snapshot(acc["id"], self._day(), followers=ch["subscribers"],
                                 views=ch["views"], likes=sum(v.get("likes") or 0 for v in videos),
                                 videos=ch["videos"])
        self.store.update_account(acc["id"], display_name=ch["title"] or acc["display_name"],
                                  avatar_url=ch.get("avatar_url") or acc["avatar_url"])

    def refresh_all(self) -> dict:
        updated, errors = 0, []
        for acc in self.store.list_accounts():
            if acc["status"] == "needs_reconnect":
                errors.append({"account_id": acc["id"], "label": acc["display_name"],
                               "error": "Переподключи аккаунт: доступ истёк."})
                continue
            try:
                self.refresh_account(acc)
                updated += 1
            except ApiError as exc:
                if exc.reconnect:
                    self.accounts.mark_reconnect(acc["id"])
                errors.append({"account_id": acc["id"], "label": acc["display_name"],
                               "error": exc.friendly})
            except Exception as exc:  # одна поломка не должна мешать остальным
                log.exception("analytics refresh")
                errors.append({"account_id": acc["id"], "label": acc["display_name"],
                               "error": f"Непредвиденная ошибка: {exc}"})
        self.store.set_setting(UPDATED_KEY, time.time())
        return {"updated": updated, "errors": errors}

    def refresh_if_stale(self, hours=3) -> bool:
        last = float(self.store.get_setting(UPDATED_KEY, 0) or 0)
        if time.time() - last < hours * 3600:
            return False
        self.refresh_all()
        return True

    # ---------- чтение ----------
    def _deltas(self, acc, latest):
        if acc["platform"] == "youtube":
            days = self.store.daily(acc["id"], self._day(7))
            if days:
                return (sum((d["subs_gained"] or 0) - (d["subs_lost"] or 0) for d in days),
                        sum(d["views"] or 0 for d in days), 7)
        snaps = self.store.snapshots(acc["id"], "0000-00-00")
        cutoff = self._day(7)
        older = [s for s in snaps if s["day"] <= cutoff]
        base = older[-1] if older else (snaps[0] if snaps else None)
        if not base or not latest or base["day"] == latest["day"]:
            return None, None, 0
        days = (dt.date.fromisoformat(latest["day"]) - dt.date.fromisoformat(base["day"])).days
        return latest["followers"] - base["followers"], latest["views"] - base["views"], days

    def overview(self) -> dict:
        rows = []
        totals = {"followers": 0, "views": 0, "likes": 0, "videos": 0, "followers_delta7": 0,
                  "views_delta7": 0}
        for acc in self.store.list_accounts():
            snaps = self.store.snapshots(acc["id"], "0000-00-00")
            latest = snaps[-1] if snaps else None
            d_followers, d_views, d_days = self._deltas(acc, latest)
            row = {**public_view(acc),
                   "followers": latest["followers"] if latest else None,
                   "views": latest["views"] if latest else None,
                   "likes": latest["likes"] if latest else None,
                   "videos": latest["videos"] if latest else None,
                   "followers_delta7": d_followers, "views_delta7": d_views,
                   "delta_days": d_days, "updated_day": latest["day"] if latest else None}
            rows.append(row)
            for key in ("followers", "views", "likes", "videos", "followers_delta7",
                        "views_delta7"):
                totals[key] += row[key] or 0
        updated = self.store.get_setting(UPDATED_KEY)
        return {"totals": totals, "accounts": rows,
                "updated_at": float(updated) if updated else None}

    def detail(self, account_id) -> dict:
        acc = self.store.get_account(account_id)
        if acc is None:
            raise ApiError("no_account", friendly="Аккаунт не найден.")
        series = [{"day": s["day"], "followers": s["followers"], "views": s["views"],
                   "likes": s["likes"]} for s in self.store.snapshots(account_id, self._day(90))]
        return {"account": public_view(acc), "series": series,
                "daily": self.store.daily(account_id, self._day(28)),
                "top": self.store.top_videos(account_id, 10)}
