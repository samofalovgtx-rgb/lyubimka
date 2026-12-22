"""Shared helpers: a tiny local HTTP(S) server and service factories.

Everything runs on 127.0.0.1; tests never touch the internet or Telegram.
"""

from __future__ import annotations

import ssl
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from uptime.config import Config, Service


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def make_service(**kwargs) -> Service:
    data = {"name": "Сторінка оплати", "url": "http://127.0.0.1:9/checkout", "fail_threshold": 3}
    data.update(kwargs)
    if "expected_status" in data and isinstance(data["expected_status"], int):
        data["expected_status"] = (data["expected_status"],)
    return Service(**data)


def make_config(services: list[Service], lang: str = "uk") -> Config:
    return Config(services=services, title="Стан сервісів", brand="Обжар", lang=lang, timezone="Europe/Kyiv")


class LocalServer:
    """Responds according to ``routes``: path -> (status, body, delay seconds).

    For a 301 or 302 the body is the address to redirect to.
    """

    def __init__(self, tls_files: tuple[Path, Path] | None = None):
        self.routes: dict[str, tuple[int, str, float]] = {}
        self.content_type = "text/html; charset=utf-8"
        routes, owner = self.routes, self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                status, body, delay = routes.get(self.path, (404, "not found", 0.0))
                if delay:
                    time.sleep(delay)
                data = body.encode("utf-8")
                try:
                    self.send_response(status)
                    if status in (301, 302):
                        self.send_header("Location", body)
                    self.send_header("Content-Type", owner.content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

        self.httpd = Server(("127.0.0.1", 0), Handler)
        self.scheme = "http"
        if tls_files:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(*tls_files)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
            self.scheme = "https"
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path: str, host: str = "127.0.0.1") -> str:
        return f"{self.scheme}://{host}:{self.port}{path}"

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server():
    srv = LocalServer()
    yield srv
    srv.stop()


@pytest.fixture
def tls_server(tmp_path):
    from demo.make_cert import make_ca_and_leaf

    pems = make_ca_and_leaf(days_left=9)
    for name in ("ca", "cert", "key"):
        (tmp_path / f"{name}.pem").write_bytes(pems[name])
    srv = LocalServer(tls_files=(tmp_path / "cert.pem", tmp_path / "key.pem"))
    srv.ca_file = str(tmp_path / "ca.pem")  # type: ignore[attr-defined]
    yield srv
    srv.stop()


class FakeNotifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> bool:
        self.sent.append(text)
        return True


@pytest.fixture
def no_network(monkeypatch):
    """Fail loudly if anything tries to open aiohttp's default Telegram session."""
    import aiohttp

    def boom(*args, **kwargs):
        raise AssertionError("real HTTP session opened in a test")

    monkeypatch.setattr(aiohttp, "ClientSession", boom)
