"""Сборка всех частей программы в одном объекте."""
import logging
import secrets
import threading
import time
from pathlib import Path

from . import PORT
from .accounts import AccountService, Clients
from .analytics import Analytics
from .db import Store
from .oauth import Pending
from .publisher import Publisher

log = logging.getLogger("mposter.app")


class AppContext:
    def __init__(self, data_dir: Path, clients=None, open_private=None):
        from . import launcher
        self.data_dir = Path(data_dir)
        self.media_dir = self.data_dir / "media"
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.data_dir / "multiposter.sqlite3")
        self.clients = clients or Clients(self.store)
        self.accounts = AccountService(self.store, self.clients)
        self.publisher = Publisher(self.store, self.accounts, self.clients)
        self.analytics = Analytics(self.store, self.accounts, self.clients)
        self.pending = Pending()
        self.open_private = open_private or launcher.open_private
        self.redirect_uri = f"http://127.0.0.1:{PORT}/callback/"
        self.token = secrets.token_urlsafe(24)
        self.last_beat = time.time()
        self._refreshing = threading.Lock()

    # ---------- «пульс» окна и автовыход ----------
    def heartbeat(self):
        self.last_beat = time.time()

    def idle_seconds(self) -> float:
        return time.time() - self.last_beat

    def should_exit(self, idle_limit=60) -> bool:
        return self.idle_seconds() > idle_limit and self.store.count_active_posts() == 0

    # ---------- фоновые задачи ----------
    @property
    def refreshing(self) -> bool:
        return self._refreshing.locked()

    def refresh_analytics(self, only_if_stale=False, account_id=None) -> bool:
        if not self._refreshing.acquire(blocking=False):
            return False

        def work():
            try:
                if account_id is not None:
                    acc = self.store.get_account(account_id)
                    if acc:
                        self.analytics.refresh_account(acc)
                elif only_if_stale:
                    self.analytics.refresh_if_stale(hours=3)
                else:
                    self.analytics.refresh_all()
            except Exception:
                log.exception("analytics refresh")
            finally:
                self._refreshing.release()

        threading.Thread(target=work, daemon=True, name="analytics").start()
        return True

    def start_background(self):
        self.clean_media()
        self.publisher.start()
        self.refresh_analytics(only_if_stale=True)

    def stop_background(self):
        self.publisher.stop()

    # ---------- копии видео ----------
    def clean_media(self, now=None, unused_hours=6, failed_days=7) -> int:
        """Удаляет копии видео, которые больше не нужны: опубликованные, брошенные
        (загружены, но не отправлены за 6 часов) и неудачные старше недели."""
        now = time.time() if now is None else now
        keep = self.store.media_in_use(failed_since=now - failed_days * 86400)
        removed = 0
        for path in self.media_dir.iterdir():
            try:
                if not path.is_file() or str(path) in keep:
                    continue
                if now - path.stat().st_mtime < unused_hours * 3600:
                    continue  # только что загружено, публикацию ещё могут нажать
                path.unlink()
                removed += 1
            except OSError:
                log.warning("media cleanup: cannot remove %s", path.name)
        return removed

    def close(self):
        self.store.close()
