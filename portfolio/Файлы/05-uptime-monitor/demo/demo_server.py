"""Local demo server: a fictional coffee shop "Обжар" whose services can be broken on purpose.

    python demo/demo_server.py

HTTP  http://localhost:8765  - shop, checkout, admin, images, control panel (/_demo/)
HTTPS https://localhost:8766 - catalogue API (local test certificate, expires soon)

Change a service's behaviour:
    python demo/flip.py checkout down      # up | down | error | slow | timeout | wrong
or open http://localhost:8765/_demo/ in a browser.

Standard library only (the HTTPS certificate is made by make_cert.py).
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
CERT_DIR = HERE / ".certs"

MODES = {
    "up": "працює",
    "down": "HTTP 503",
    "error": "HTTP 500",
    "slow": "повільно (1,8 с)",
    "timeout": "зависає (10 с)",
    "wrong": "200, але без потрібного тексту",
}
SERVICES = {
    "shop": "Сайт магазину",
    "api": "API каталогу",
    "checkout": "Сторінка оплати",
    "admin": "Адмін-панель",
    "img": "Зображення товарів",
}
ROUTES = {
    "/": "shop",
    "/checkout": "checkout",
    "/admin/login": "admin",
    "/img/ping.png": "img",
    "/api/v1/health": "api",
}

STATE = {name: "up" for name in SERVICES}
LOCK = threading.Lock()

PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f0005fe02fea7d6a4"
    "e60000000049454e44ae426082"
)


def page(title: str, body: str) -> bytes:
    return (
        "<!doctype html><html lang='uk'><meta charset='utf-8'>"
        f"<title>{title}</title><body style='font-family:system-ui;background:#16110d;color:#f1e7da;padding:40px'>"
        f"{body}</body></html>"
    ).encode("utf-8")


def good_body(service: str) -> tuple[str, bytes]:
    if service == "shop":
        return "text/html; charset=utf-8", page(
            "Обжар", "<h1>Обжар</h1><p>Кава свіжого обсмаження з доставкою по Україні.</p>"
        )
    if service == "checkout":
        return "text/html; charset=utf-8", page(
            "Оплата", "<h1>Оформлення замовлення</h1><button>Оплатити 640 грн</button>"
        )
    if service == "admin":
        return "text/html; charset=utf-8", page("Адмін", "<h1>Вхід в адмін-панель</h1>")
    if service == "img":
        return "image/png", PNG_1X1
    return "application/json", json.dumps(
        {"status": "ok", "products": 48, "version": "2.3.1"}, indent=1
    ).encode("utf-8")


def control_page() -> bytes:
    rows = []
    with LOCK:
        snapshot = dict(STATE)
    for key, title in SERVICES.items():
        links = " ".join(
            f"<a href='/_demo/set?service={key}&amp;mode={mode}' "
            f"style='color:{'#f1e7da' if snapshot[key] == mode else '#c9a98a'};"
            f"font-weight:{700 if snapshot[key] == mode else 400}'>{mode}</a>"
            for mode in MODES
        )
        rows.append(f"<tr><td style='padding:6px 16px 6px 0'>{title}</td><td>{links}</td></tr>")
    return page(
        "Керування демо",
        "<h1>Керування демо-сервісами</h1><table>" + "".join(rows) + "</table>"
        "<p style='color:#c9a98a'>up: працює, down: 503, error: 500, slow: 1,8 с, "
        "timeout: 10 с, wrong: 200 без ключового тексту</p>",
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "ObzharDemo/1.0"
    quiet = True

    def log_message(self, fmt: str, *args: object) -> None:
        if not self.quiet:
            super().log_message(fmt, *args)

    def send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path.rstrip("/") or "/"
        if path in ("/_demo", "/_demo/state", "/_demo/set"):
            return self.control(path, parse_qs(parts.query))
        service = ROUTES.get(path)
        https = isinstance(self.connection, ssl.SSLSocket)
        if service is None or (service == "api") != https:
            return self.send(404, "text/plain; charset=utf-8", b"not found")
        with LOCK:
            mode = STATE[service]
        if mode == "down":
            return self.send(503, "text/plain; charset=utf-8", "Сервіс тимчасово недоступний".encode())
        if mode == "error":
            return self.send(500, "text/plain; charset=utf-8", b"Internal Server Error")
        if mode == "slow":
            time.sleep(1.8)
        if mode == "timeout":
            time.sleep(10)
        if mode == "wrong":
            return self.send(200, "text/html; charset=utf-8", page("Технічні роботи", "<h1>Сайт оновлюється</h1>"))
        content_type, body = good_body(service)
        self.send(200, content_type, body)

    def control(self, path: str, query: dict[str, list[str]]) -> None:
        if path == "/_demo/set":
            service = (query.get("service") or [""])[0]
            mode = (query.get("mode") or [""])[0]
            if service not in SERVICES or mode not in MODES:
                return self.send(400, "application/json", json.dumps(
                    {"error": "service: " + ", ".join(SERVICES) + "; mode: " + ", ".join(MODES)}
                ).encode())
            with LOCK:
                STATE[service] = mode
            print(f"[demo] {SERVICES[service]} → {mode}: {MODES[mode]}", flush=True)
            if "text/html" in (self.headers.get("Accept") or ""):
                self.send_response(303)
                self.send_header("Location", "/_demo/")
                self.end_headers()
                return
        if path == "/_demo":
            return self.send(200, "text/html; charset=utf-8", control_page())
        with LOCK:
            body = json.dumps(STATE, ensure_ascii=False).encode("utf-8")
        self.send(200, "application/json; charset=utf-8", body)


def ensure_certs() -> tuple[Path, Path] | None:
    cert, key = CERT_DIR / "localhost.pem", CERT_DIR / "localhost-key.pem"
    if not cert.exists() or not key.exists():
        try:
            sys.path.insert(0, str(HERE))
            from make_cert import write_certs

            write_certs(CERT_DIR)
            print(f"[demo] створено тестовий сертифікат у {CERT_DIR}")
        except ImportError:
            return None
    return cert, key


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(host: str = "localhost", port: int = 8765, tls_port: int = 8766, verbose: bool = False) -> list[Server]:
    """Start the servers in background threads and return them (used by run_demo.py too)."""
    Handler.quiet = not verbose
    servers = [Server((host, port), Handler)]
    certs = ensure_certs()
    if certs:
        tls = Server((host, tls_port), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*certs)
        tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
        servers.append(tls)
    else:
        print("[demo] HTTPS вимкнено: встановіть cryptography (pip install -r requirements-dev.txt)")
    for srv in servers:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    return servers


def main() -> None:
    p = argparse.ArgumentParser(description="Demo services for the uptime monitor")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--tls-port", type=int, default=8766)
    p.add_argument("--verbose", action="store_true", help="log every request")
    args = p.parse_args()
    servers = serve(port=args.port, tls_port=args.tls_port, verbose=args.verbose)
    print(f"[demo] http://localhost:{args.port}/  (керування: http://localhost:{args.port}/_demo/)")
    if len(servers) > 1:
        print(f"[demo] https://localhost:{args.tls_port}/api/v1/health")
    print("[demo] Ctrl+C щоб зупинити")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        for srv in servers:
            srv.shutdown()


if __name__ == "__main__":
    main()
