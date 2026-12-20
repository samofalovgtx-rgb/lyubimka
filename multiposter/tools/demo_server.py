"""Демо-режим для проверки интерфейса: заполняет временную папку примерами и запускает сервер.

Запуск: python tools/demo_server.py <папка-данных> [порт]
Ничего не отправляет в TikTok и YouTube.
"""
import datetime as dt
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mposter.app import AppContext  # noqa: E402
from mposter.server import make_server  # noqa: E402


class DemoTikTok:
    def creator_info(self, token):
        return {"creator_nickname": "Котики дня", "creator_username": "kotiki.day",
                "privacy_level_options": ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"],
                "comment_disabled": False, "duet_disabled": False, "stitch_disabled": True,
                "max_video_post_duration_sec": 600}

    def auth_url(self, redirect_uri, state, challenge):
        return "https://example.invalid/auth"


class DemoClients:
    def tiktok(self):
        return DemoTikTok()

    def youtube(self):
        return DemoTikTok()

    def for_platform(self, platform):
        return DemoTikTok()


def seed(ctx):
    s = ctx.store
    s.set_setting("tiktok_client_key", "awx8demo")
    s.set_setting("tiktok_client_secret", "x", secret=True)
    s.set_setting("google_client_id", "1234-demo.apps.googleusercontent.com")
    s.set_setting("google_client_secret", "x", secret=True)
    far = time.time() + 10 ** 6
    accs = [
        ("tiktok", 1, "Котики дня", "kotiki.day", 18420),
        ("tiktok", 2, "Рецепты за минуту", "recept.min", 7310),
        ("tiktok", 3, "Авто лайфхаки", "auto.hack", 2290),
        ("youtube", 1, "Котики дня", "@kotikiday", 5120),
        ("youtube", 2, "Рецепты за минуту", "@receptmin", 1840),
    ]
    rnd = random.Random(7)
    today = dt.date.today()
    ids = []
    for platform, slot, name, user, followers in accs:
        acc = s.upsert_account(platform, slot, external_id=f"{platform}-{slot}", display_name=name,
                               username=user, access_token="t", refresh_token="r", expires_at=far,
                               profile_url="https://example.invalid/")
        ids.append(acc)
        f, v = followers - 900, followers * 40
        for back in range(30, -1, -1):
            f += rnd.randint(5, 60)
            v += rnd.randint(500, 4000)
            s.save_snapshot(acc, (today - dt.timedelta(days=back)).isoformat(), followers=f,
                            views=v, likes=v // 12, videos=40 + (30 - back) // 3)
        if platform == "youtube":
            s.save_daily(acc, [{"day": (today - dt.timedelta(days=b)).isoformat(),
                                "views": rnd.randint(300, 2400), "minutes": 100,
                                "subs_gained": rnd.randint(2, 20), "subs_lost": rnd.randint(0, 4),
                                "likes": 10} for b in range(28, 1, -1)])
        s.replace_videos(acc, [{"video_id": f"{acc}-{i}", "title": t, "url": "https://example.invalid/",
                                "views": rnd.randint(2000, 90000), "likes": rnd.randint(100, 5000),
                                "comments": rnd.randint(5, 300)}
                               for i, t in enumerate(["Кот впервые увидел снег", "Пицца за 5 минут",
                                                      "Как не заглохнуть на светофоре",
                                                      "Реакция на огурец", "Самый ленивый понедельник",
                                                      "Завтрак без плиты", "Лайфхак с зеркалами"])])
    s.update_account(ids[2], status="needs_reconnect")
    s.set_setting("analytics_updated_at", time.time() - 1800)
    posts = [
        (ids[0], "tiktok", "Котики дня", "published", 100, "https://example.invalid/", None),
        (ids[3], "youtube", "Котики дня", "uploading", 64, None, None),
        (ids[1], "tiktok", "Рецепты за минуту", "inbox", 100, "https://example.invalid/", None),
        (ids[4], "youtube", "Рецепты за минуту", "failed", 0, None,
         "Дневной лимит YouTube API исчерпан (примерно 6 загрузок в сутки на приложение). "
         "Лимит обновится в полночь по тихоокеанскому времени (утром по Европе) — тогда нажми «Повторить»."),
        (ids[0], "tiktok", "Котики дня", "queued", 0, None, None),
    ]
    for acc, platform, label, status, progress, url, error in posts:
        s.create_post(account_id=acc, platform=platform, account_label=label,
                      media_path="demo.mp4", media_name="kot_sneg_final.mp4",
                      title="Кот впервые увидел снег",
                      description="Кот впервые увидел снег 😹 #коты #снег",
                      status=status, progress=progress,
                      url=url, error=error)


def main():
    data = Path(sys.argv[1])
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 47399
    ctx = AppContext(data, clients=DemoClients(), open_private=lambda url: None)
    if not ctx.store.list_accounts():
        seed(ctx)
    server = make_server(ctx, "127.0.0.1", port)
    print(f"demo on http://127.0.0.1:{port}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
