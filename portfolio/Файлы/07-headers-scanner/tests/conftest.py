"""Shared fixtures: the demo sites and a factory for one-off local servers.

Everything listens on 127.0.0.1 with a free port picked by the OS, so the tests never
touch the network.
"""
from __future__ import annotations

import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from demo_server import DemoServers, make_handler  # noqa: E402


@pytest.fixture(scope="session")
def demo(tmp_path_factory):
    servers = DemoServers(0, 0, 0, cert_dir=str(tmp_path_factory.mktemp("certs"))).start()
    yield servers
    servers.stop()


@pytest.fixture
def serve():
    """serve(headers) -> URL of a local server that answers every GET with those headers.
    serve(handler_class=...) runs a custom handler instead."""
    started: list[ThreadingHTTPServer] = []

    def _serve(headers=None, handler_class: type[BaseHTTPRequestHandler] | None = None) -> str:
        handler = handler_class or make_handler("test", list(headers or []))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        srv.quiet = True  # type: ignore[attr-defined]
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        started.append(srv)
        return f"http://127.0.0.1:{srv.server_address[1]}/"

    yield _serve
    for srv in started:
        srv.shutdown()
        srv.server_close()
