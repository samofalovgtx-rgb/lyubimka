"""Локальный HTTP-сервер: интерфейс, JSON API и приём входа из TikTok/Google."""
import html
import json
import logging
import re
import socket
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import APP_ID, PLATFORMS, SLOTS_PER_PLATFORM, VERSION
from .accounts import public_view
from .errors import ApiError
from .paths import web_dir
from .publisher import validate

log = logging.getLogger("mposter.server")

VIDEO_EXTS = {"mp4", "mov", "webm", "m4v", "avi", "mkv", "mpeg", "mpg", "wmv", "3gp", "flv"}
MEDIA_ID_RE = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{2,5}$")
COPY_CHUNK = 1024 * 1024
POST_PUBLIC = ("id", "account_id", "platform", "account_label", "media_name", "title",
               "description", "status", "progress", "url", "error", "created_at",
               "updated_at")

_PAGE = """<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8">
<title>МультиПостер</title><style>
body{{font:16px/1.5 system-ui,Segoe UI,sans-serif;background:#f6f4ef;color:#1d1b18;
display:grid;place-items:center;min-height:100vh;margin:0}}
main{{background:#fff;border:1px solid #e3ded3;border-radius:14px;padding:32px 36px;max-width:460px}}
h1{{font-size:20px;margin:0 0 8px}} p{{margin:0;color:#5b564c}}
.ok h1{{color:#1f7a4d}} .err h1{{color:#b3261e}}
</style></head><body><main class="{cls}"><h1>{title}</h1><p>{text}</p></main></body></html>"""


def page(title, text, ok):
    return _PAGE.format(cls="ok" if ok else "err", title=html.escape(title),
                        text=html.escape(text)).encode("utf-8")


STATIC_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml; charset=utf-8",
    ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".png": "image/png",
    ".ico": "image/x-icon", ".json": "application/json; charset=utf-8",
}


class Handler(BaseHTTPRequestHandler):
    ctx = None
    server_version = "MultiPoster"

    # ---------- общее ----------
    def log_message(self, fmt, *args):
        log.debug("%s %s", self.address_string(), fmt % args)

    def _send(self, status, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=200):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _error(self, message, status=400, **extra):
        self._json({"error": message, **extra}, status)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            return None

    def _host_ok(self):
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _token_ok(self):
        return self.headers.get("X-MP-Token") == self.ctx.token

    def _guard(self, need_token):
        if not self._host_ok():
            self._send(403, b"forbidden", "text/plain")
            return False
        if need_token and not self._token_ok():
            self._error("Нет доступа: обнови окно программы.", 403)
            return False
        return True

    def _route(self, method):
        path = urlparse(self.path).path
        for m, pattern, name in ROUTES:
            if m != method:
                continue
            match = re.fullmatch(pattern, path)
            if match:
                return getattr(self, name), match.groups()
        return None, ()

    def _dispatch(self, method):
        fn, args = self._route(method)
        is_callback = urlparse(self.path).path == "/callback/"
        if not self._guard(need_token=method != "GET" and not is_callback):
            return
        if fn is None:
            if method == "GET":
                return self._static()
            return self._error("Не найдено", 404)
        try:
            fn(*args)
        except ApiError as exc:
            self._error(exc.friendly, 400, code=exc.code, reconnect=exc.reconnect)
        except Exception as exc:
            log.exception("request failed")
            self._error(f"Непредвиденная ошибка: {exc}", 500)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    # ---------- интерфейс ----------
    def _static(self):
        rel = unquote(urlparse(self.path).path).lstrip("/") or "index.html"
        root = web_dir().resolve()
        target = (root / rel).resolve()
        if root not in target.parents or not target.is_file():
            return self._send(404, "Не найдено".encode("utf-8"), "text/plain; charset=utf-8")
        body = target.read_bytes()
        # Свой список: mimetypes в Windows читает реестр, где .js бывает text/plain.
        ctype = STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream")
        if target.name == "index.html":
            body = body.replace(b"{{MP_TOKEN}}", self.ctx.token.encode("ascii"))
        self._send(200, body, ctype)

    # ---------- API ----------
    def api_ping(self):
        self._json({"app": APP_ID, "version": VERSION})

    def api_heartbeat(self):
        self.ctx.heartbeat()
        self._json({"ok": True})

    def api_state(self):
        ctx = self.ctx
        accounts = {(a["platform"], a["slot"]): a for a in ctx.store.list_accounts()}
        slots = {p: [{"slot": n, "account": public_view(accounts[(p, n)])
                      if (p, n) in accounts else None}
                     for n in range(1, SLOTS_PER_PLATFORM + 1)] for p in PLATFORMS}
        s = ctx.store
        settings = {
            "tiktok_client_key": s.get_setting("tiktok_client_key", ""),
            "has_tiktok_secret": bool(s.get_setting("tiktok_client_secret", secret=True)),
            "google_client_id": s.get_setting("google_client_id", ""),
            "has_google_secret": bool(s.get_setting("google_client_secret", secret=True)),
            "redirect_uri": ctx.redirect_uri}
        self._json({"version": VERSION, "slots": slots, "settings": settings,
                    "active_posts": s.count_active_posts()})

    def api_settings(self):
        body = self._body()
        if body is None:
            return self._error("Неверные данные")
        for key in ("tiktok_client_key", "google_client_id"):
            if key in body:
                self.ctx.store.set_setting(key, (body[key] or "").strip())
        for key in ("tiktok_client_secret", "google_client_secret"):
            if body.get(key):
                self.ctx.store.set_setting(key, body[key].strip(), secret=True)
        self._json({"ok": True})

    def api_connect(self):
        body = self._body() or {}
        platform, slot = body.get("platform"), body.get("slot")
        if platform not in PLATFORMS or not isinstance(slot, int) \
                or not 1 <= slot <= SLOTS_PER_PLATFORM:
            return self._error("Неверный аккаунт или слот")
        client = self.ctx.clients.for_platform(platform)
        state, _ = self.ctx.pending.start(platform, slot)
        url = client.auth_url(self.ctx.redirect_uri, state, self.ctx.pending.challenge(state))
        self.ctx.open_private(url)
        self._json({"auth_url": url})

    def api_callback(self):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        item = self.ctx.pending.pop(q.get("state", ""))
        if item is None:
            return self._send(400, page("Ссылка входа устарела",
                                        "Вернись в МультиПостер и нажми «Подключить» ещё раз.",
                                        False), "text/html; charset=utf-8")
        if q.get("error") or not q.get("code"):
            text = q.get("error_description") or q.get("error") or "нет кода входа"
            return self._send(400, page("Вход отменён", f"Аккаунт не подключён: {text}.", False),
                              "text/html; charset=utf-8")
        try:
            client = self.ctx.clients.for_platform(item["provider"])
            tokens = client.exchange_code(q["code"], self.ctx.redirect_uri, item["verifier"])
            acc_id = self.ctx.accounts.complete_connect(item["provider"], item["slot"], tokens)
        except ApiError as exc:
            return self._send(400, page("Не получилось подключить", exc.friendly, False),
                              "text/html; charset=utf-8")
        acc = self.ctx.store.get_account(acc_id)
        self.ctx.refresh_analytics(account_id=acc_id)
        self._send(200, page("Готово", f"Аккаунт «{acc['display_name']}» подключён. "
                                       "Закрой это окно, прежде чем подключать следующий аккаунт: "
                                       "иначе новое окно входа откроется уже в этом аккаунте.", True),
                   "text/html; charset=utf-8")

    def api_disconnect(self, acc_id):
        self.ctx.accounts.disconnect(int(acc_id))
        self._json({"ok": True})

    def api_media(self):
        name = unquote(self.headers.get("X-Filename") or "video.mp4")
        name = Path(name.replace("\\", "/")).name or "video.mp4"
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if ext not in VIDEO_EXTS:
            return self._error("Такой формат видео не поддерживается. Нужен MP4, MOV или WebM.")
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return self._error("Файл пустой.")
        media_id = f"{uuid.uuid4().hex}.{ext}"
        target = self.ctx.media_dir / media_id
        left = length
        try:
            with open(target, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(COPY_CHUNK, left))
                    if not chunk:
                        raise IOError("соединение оборвалось")
                    f.write(chunk)
                    left -= len(chunk)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        self._json({"media_id": media_id, "size": length, "name": name})

    def api_creator_info(self, acc_id):
        acc_id = int(acc_id)
        token = self.ctx.accounts.valid_token(acc_id)
        self._json(self.ctx.clients.tiktok().creator_info(token))

    def api_publish(self):
        form = self._body()
        if form is None:
            return self._error("Неверные данные")
        media_id = str(form.get("media_id") or "")
        path = self.ctx.media_dir / media_id
        form["media_path"] = str(path) if MEDIA_ID_RE.match(media_id) and path.is_file() else ""
        ids = form.get("account_ids") or []
        form["account_ids"] = [int(i) for i in ids if str(i).isdigit()]
        errors = validate(form, self.ctx.store.list_accounts())
        if errors:
            return self._json({"errors": errors}, 400)
        self._json({"post_ids": self.ctx.publisher.enqueue(form)})

    def api_posts(self):
        posts = [{k: p.get(k) for k in POST_PUBLIC} for p in self.ctx.store.list_posts()]
        self._json({"posts": posts, "active": self.ctx.store.count_active_posts()})

    def api_retry(self, post_id):
        ok = self.ctx.publisher.retry(int(post_id))
        self._json({"ok": ok}, 200 if ok else 400)

    def api_analytics(self):
        self._json({**self.ctx.analytics.overview(), "refreshing": self.ctx.refreshing})

    def api_analytics_refresh(self):
        self._json({"started": self.ctx.refresh_analytics()})

    def api_analytics_detail(self, acc_id):
        self._json(self.ctx.analytics.detail(int(acc_id)))


ROUTES = [
    ("GET", r"/api/ping", "api_ping"),
    ("POST", r"/api/heartbeat", "api_heartbeat"),
    ("GET", r"/api/state", "api_state"),
    ("POST", r"/api/settings", "api_settings"),
    ("POST", r"/api/connect", "api_connect"),
    ("GET", r"/callback/", "api_callback"),
    ("POST", r"/api/accounts/(\d+)/disconnect", "api_disconnect"),
    ("PUT", r"/api/media", "api_media"),
    ("GET", r"/api/creator_info/(\d+)", "api_creator_info"),
    ("POST", r"/api/publish", "api_publish"),
    ("GET", r"/api/posts", "api_posts"),
    ("POST", r"/api/posts/(\d+)/retry", "api_retry"),
    ("GET", r"/api/analytics", "api_analytics"),
    ("POST", r"/api/analytics/refresh", "api_analytics_refresh"),
    ("GET", r"/api/analytics/(\d+)", "api_analytics_detail"),
]


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # В Windows SO_REUSEADDR позволяет второй программе занять тот же порт —
        # там просим порт в единоличное пользование, чтобы занятый порт был виден сразу.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(ctx, host="127.0.0.1", port=47321) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"ctx": ctx})
    return LocalServer((host, port), handler)
