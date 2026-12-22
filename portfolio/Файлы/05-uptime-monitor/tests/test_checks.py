import asyncio
import socket
import ssl
from datetime import timedelta

import aiohttp
import pytest
from conftest import make_service, utc

from uptime.checks import (
    cert_days_left,
    cert_needs_warning,
    check_service,
    evaluate_response,
    fetch_cert_expiry,
)


# --- evaluate_response (pure) -------------------------------------------------


def test_expected_status_and_keyword_present():
    service = make_service(keyword="Оплатити")
    assert evaluate_response(200, "<button>Оплатити 640 грн</button>", service) == (True, None)


def test_wrong_status_code():
    ok, error = evaluate_response(503, "", make_service())
    assert not ok
    assert error == "HTTP 503 (очікувався 200)"


def test_several_expected_codes():
    service = make_service(expected_status=(200, 401))
    assert evaluate_response(401, None, service)[0]
    ok, error = evaluate_response(500, None, service)
    assert not ok and "200, 401" in error


def test_keyword_missing():
    ok, error = evaluate_response(200, "<h1>Сайт оновлюється</h1>", make_service(keyword="Оплатити"))
    assert not ok
    assert error == "На сторінці немає тексту «Оплатити»"


def test_keyword_is_case_sensitive():
    assert not evaluate_response(200, "оплатити", make_service(keyword="Оплатити"))[0]


def test_status_is_checked_before_keyword():
    _, error = evaluate_response(500, "Оплатити", make_service(keyword="Оплатити"))
    assert error.startswith("HTTP 500")


def test_english_texts():
    _, error = evaluate_response(200, "", make_service(keyword="Pay"), lang="en")
    assert error == "Text “Pay” not found on the page"


# --- check_service against a local server -------------------------------------


def run_check(service):
    async def go():
        async with aiohttp.ClientSession() as session:
            return await check_service(session, service)

    return asyncio.run(go())


def test_check_ok(server):
    server.routes["/"] = (200, "Кава свіжого обсмаження", 0)
    result = run_check(make_service(url=server.url("/"), keyword="Кава свіжого обсмаження"))
    assert result.ok
    assert result.status_code == 200
    assert result.response_ms is not None and result.response_ms >= 0
    assert result.error is None


def test_check_http_error(server):
    server.routes["/pay"] = (503, "down", 0)
    result = run_check(make_service(url=server.url("/pay")))
    assert not result.ok
    assert result.status_code == 503
    assert "HTTP 503" in result.error


def test_check_keyword_missing(server):
    server.routes["/"] = (200, "Технічні роботи", 0)
    result = run_check(make_service(url=server.url("/"), keyword="Оплатити"))
    assert not result.ok
    assert "Оплатити" in result.error


def test_check_timeout(server):
    server.routes["/slow"] = (200, "late", 1.5)
    result = run_check(make_service(url=server.url("/slow"), timeout=0.3))
    assert not result.ok
    assert result.error == "Тайм-аут: немає відповіді за 0.3 с"


def test_check_unknown_charset_does_not_crash(server):
    server.routes["/"] = (200, "Оплатити", 0)
    server.content_type = "text/html; charset=no-such-charset"
    result = run_check(make_service(url=server.url("/"), keyword="Оплатити"))
    assert result.ok


def test_check_follows_redirect_and_reports_a_loop(server):
    server.routes["/old"] = (301, "/new", 0)
    server.routes["/new"] = (200, "ok", 0)
    server.routes["/loop"] = (302, "/loop", 0)
    assert run_check(make_service(url=server.url("/old"))).ok
    result = run_check(make_service(url=server.url("/loop")))
    assert not result.ok
    assert result.error == "Забагато перенаправлень (більше 10)"


def test_check_missing_ca_file_is_an_error_not_a_crash(server):
    server.routes["/"] = (200, "ok", 0)
    result = run_check(make_service(url=server.url("/"), ca_file="/no/such/ca.pem"))
    assert not result.ok
    assert "ca_file /no/such/ca.pem" in result.error


def test_check_connection_refused():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    result = run_check(make_service(url=f"http://127.0.0.1:{port}/"))
    assert not result.ok
    assert result.error.startswith("Не вдалося з'єднатися")


def test_https_with_own_ca(tls_server):
    tls_server.routes["/api"] = (200, '{"status": "ok"}', 0)
    service = make_service(url=tls_server.url("/api", host="localhost"), keyword='"status": "ok"', ca_file=tls_server.ca_file)
    assert run_check(service).ok


def test_https_untrusted_certificate_is_a_tls_error(tls_server):
    tls_server.routes["/api"] = (200, "ok", 0)
    result = run_check(make_service(url=tls_server.url("/api", host="localhost")))
    assert not result.ok
    assert result.error.startswith("Помилка TLS")


# --- certificate expiry -------------------------------------------------------


def test_cert_days_left_and_warning():
    now = utc(2026, 12, 21, 12, 0)
    assert cert_days_left(now + timedelta(days=9, hours=6), now) == 9
    assert cert_days_left(now + timedelta(hours=5), now) == 0
    assert cert_days_left(now - timedelta(hours=1), now) == -1
    assert cert_needs_warning(9, 14)
    assert cert_needs_warning(14, 14)
    assert not cert_needs_warning(15, 14)
    assert not cert_needs_warning(3, 0)  # 0 turns the warning off


def test_fetch_cert_expiry_from_local_tls_server(tls_server):
    ctx = ssl.create_default_context(cafile=tls_server.ca_file)
    expires = asyncio.run(fetch_cert_expiry("localhost", tls_server.port, timeout=5, ssl_context=ctx))
    from datetime import datetime, timezone

    assert cert_days_left(expires, datetime.now(timezone.utc)) == 9


def test_fetch_cert_expiry_rejects_untrusted(tls_server):
    with pytest.raises(ssl.SSLError):
        asyncio.run(fetch_cert_expiry("localhost", tls_server.port, timeout=5))
