"""HTTP checks and TLS certificate expiry."""

from __future__ import annotations

import asyncio
import math
import ssl
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

import aiohttp

from .config import Service
from .i18n import tr

MAX_BODY_BYTES = 2_000_000
MAX_REDIRECTS = 10
USER_AGENT = "uptime-monitor/1.0 (portfolio demo)"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CheckResult:
    service: str
    checked_at: datetime
    ok: bool
    status_code: int | None = None
    response_ms: float | None = None
    error: str | None = None


def evaluate_response(
    status: int, body: str | None, service: Service, lang: str = "uk"
) -> tuple[bool, str | None]:
    """Decide whether a response counts as "up". Returns (ok, error text)."""
    if status not in service.expected_status:
        expected = ", ".join(str(code) for code in service.expected_status)
        return False, tr(lang, "err_status", got=status, expected=expected)
    if service.keyword and (body is None or service.keyword not in body):
        return False, tr(lang, "err_keyword", keyword=service.keyword)
    return True, None


_ssl_contexts: dict[str, ssl.SSLContext] = {}


def ssl_context_for(service: Service) -> ssl.SSLContext | bool:
    """Default verification, or a context that trusts the service's own CA file."""
    if not service.ca_file:
        return True
    if service.ca_file not in _ssl_contexts:
        try:
            _ssl_contexts[service.ca_file] = ssl.create_default_context(cafile=service.ca_file)
        except OSError as exc:  # no such file, or it is not a PEM certificate
            raise ValueError(f"ca_file {service.ca_file}: {exc.strerror or exc}") from exc
    return _ssl_contexts[service.ca_file]


def decode_body(raw: bytes, charset: str | None) -> str:
    """Text of the response; a charset Python does not know is read as UTF-8."""
    try:
        return raw.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _short(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text if len(text) <= 160 else text[:157] + "..."


def _format_seconds(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


async def check_service(
    session: aiohttp.ClientSession, service: Service, lang: str = "uk"
) -> CheckResult:
    """Request the service URL once and evaluate the answer."""
    checked_at = utcnow()
    started = time.perf_counter()
    try:
        async with session.get(
            service.url,
            timeout=aiohttp.ClientTimeout(total=service.timeout),
            ssl=ssl_context_for(service),
            allow_redirects=True,
            max_redirects=MAX_REDIRECTS,
            headers={"User-Agent": USER_AGENT},
        ) as resp:
            raw = await resp.content.read(MAX_BODY_BYTES)
            elapsed = (time.perf_counter() - started) * 1000
            body = decode_body(raw, resp.charset) if service.keyword else None
            ok, error = evaluate_response(resp.status, body, service, lang)
            return CheckResult(service.name, checked_at, ok, resp.status, round(elapsed, 1), error)
    except asyncio.TimeoutError:
        error = tr(lang, "err_timeout", seconds=_format_seconds(service.timeout))
    except (aiohttp.ClientConnectorCertificateError, aiohttp.ClientSSLError) as exc:
        error = tr(lang, "err_tls", detail=_short(getattr(exc, "certificate_error", exc)))
    except aiohttp.ClientConnectorError as exc:
        error = tr(lang, "err_connect", detail=_short(exc.os_error or exc))
    except aiohttp.TooManyRedirects:
        error = tr(lang, "err_redirects", limit=MAX_REDIRECTS)
    except (aiohttp.ClientError, OSError, ValueError) as exc:
        error = tr(lang, "err_other", detail=_short(exc))
    return CheckResult(service.name, checked_at, False, None, None, error)


# --- TLS certificate -------------------------------------------------------


async def fetch_cert_expiry(
    host: str,
    port: int = 443,
    timeout: float = 10.0,
    ssl_context: ssl.SSLContext | None = None,
) -> datetime:
    """Open a TLS connection and return the certificate's notAfter (UTC)."""
    context = ssl_context or ssl.create_default_context()
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port, ssl=context, server_hostname=host), timeout
    )
    try:
        cert = writer.get_extra_info("peercert") or {}
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (OSError, ssl.SSLError):
            pass
    not_after = cert.get("notAfter")
    if not not_after:
        raise ValueError("сертифікат без дати notAfter")
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(not_after), tz=timezone.utc)


async def cert_expiry_for(service: Service) -> datetime:
    parts = urlsplit(service.url)
    context = ssl_context_for(service)
    return await fetch_cert_expiry(
        parts.hostname or "",
        parts.port or 443,
        timeout=service.timeout,
        ssl_context=context if isinstance(context, ssl.SSLContext) else None,
    )


def cert_days_left(expires: datetime, now: datetime) -> int:
    """Whole days until expiry; negative once the certificate has expired."""
    return math.floor((expires - now).total_seconds() / 86400)


def cert_needs_warning(days_left: int, warn_days: int) -> bool:
    return warn_days > 0 and days_left <= warn_days
