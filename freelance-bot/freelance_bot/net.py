"""Polite HTTP client for job sites: timeouts, a small retry with backoff, respect for 429."""

from __future__ import annotations

import email.utils
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

import requests

from . import USER_AGENT


class HttpError(Exception):
    """A request failed. ``str()`` is short and safe to log (no query strings, no headers)."""

    def __init__(self, message: str, *, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.snippet = ""  # start of the response body; used only by the self-test report


class RateLimited(HttpError):
    """The site answered 429 and asked us to wait."""


@dataclass
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    content: bytes
    url: str = ""

    @property
    def text(self) -> str:
        for encoding in ("utf-8", "cp1251", "latin-1"):
            try:
                return self.content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.content.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HttpError(f"response is not JSON ({type(exc).__name__})", status=self.status) from exc


def host_of(url: str) -> str:
    """Only the host part of a URL: safe to log even when the URL holds a token."""
    try:
        return url.split("//", 1)[1].split("/", 1)[0].split("?", 1)[0]
    except IndexError:
        return "?"


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """``Retry-After`` header -> seconds (it may be a number or an HTTP date)."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    now = now or datetime.now(timezone.utc)
    return max(0.0, (when - now).total_seconds())


class HttpClient:
    """GET with timeouts, retries on network errors and 5xx, and a hard cap on the body size."""

    def __init__(
        self,
        *,
        timeout_connect: float = 6.0,
        timeout_read: float = 20.0,
        retries: int = 2,
        backoff_seconds: float = 1.5,
        max_bytes: int = 5_000_000,
        max_inline_wait: float = 8.0,
        user_agent: str = USER_AGENT,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = (float(timeout_connect), float(timeout_read))
        self.retries = max(0, int(retries))
        self.backoff_seconds = max(0.0, float(backoff_seconds))
        self.max_bytes = int(max_bytes)
        self.max_inline_wait = float(max_inline_wait)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self._sleep = sleep
        self.requests_made = 0

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any], **kwargs: Any) -> "HttpClient":
        allowed = ("timeout_connect", "timeout_read", "retries", "backoff_seconds", "max_bytes")
        params = {k: cfg[k] for k in allowed if k in cfg}
        params.update(kwargs)
        return cls(**params)

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | list[tuple[str, Any]] | None = None,
        headers: Mapping[str, str] | None = None,
        accept: str = "application/json",
        ok_statuses: tuple[int, ...] = (200,),
    ) -> HttpResponse:
        """Fetch a URL. Raises :class:`HttpError` (or :class:`RateLimited`) on failure."""
        host = host_of(url)
        request_headers = {"Accept": accept}
        if headers:
            request_headers.update(headers)
        last_error: HttpError | None = None
        waited_for_429 = False
        attempt = 0
        while attempt <= self.retries:
            if attempt:
                self._sleep(self.backoff_seconds * (2 ** (attempt - 1)))
            attempt += 1
            self.requests_made += 1
            try:
                response = self.session.get(
                    url, params=params, headers=request_headers, timeout=self.timeout, stream=True
                )
            except requests.Timeout:
                last_error = HttpError(f"{host}: timeout")
                continue
            except requests.ConnectionError:
                last_error = HttpError(f"{host}: connection error")
                continue
            except requests.RequestException as exc:
                # Never include str(exc): it can contain the full URL with query parameters.
                raise HttpError(f"{host}: request failed ({type(exc).__name__})") from None

            try:
                status = response.status_code
                if status == 429:
                    retry_after = parse_retry_after(response.headers.get("Retry-After"))
                    if (
                        not waited_for_429
                        and retry_after is not None
                        and retry_after <= self.max_inline_wait
                    ):
                        waited_for_429 = True
                        self._sleep(retry_after)
                        attempt -= 1  # a short polite wait is not counted as a failed attempt
                        continue
                    raise RateLimited(
                        f"{host}: HTTP 429 (too many requests)", status=429, retry_after=retry_after
                    )
                if 500 <= status < 600:
                    last_error = HttpError(f"{host}: HTTP {status}", status=status)
                    continue
                body = self._read_body(response, host)
                if status not in ok_statuses:
                    error = HttpError(f"{host}: HTTP {status}", status=status)
                    error.snippet = body[:300].decode("utf-8", errors="replace")
                    raise error
                return HttpResponse(status=status, headers=dict(response.headers), content=body, url=url)
            finally:
                response.close()
        raise last_error or HttpError(f"{host}: request failed")

    def pause(self, seconds: float) -> None:
        """A short polite pause between requests to the same site."""
        if seconds > 0:
            self._sleep(seconds)

    def _read_body(self, response: requests.Response, host: str) -> bytes:
        chunks: list[bytes] = []
        size = 0
        try:
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                size += len(chunk)
                if size > self.max_bytes:
                    raise HttpError(f"{host}: response is too large", status=response.status_code)
                chunks.append(chunk)
        except requests.RequestException as exc:
            raise HttpError(f"{host}: failed while reading ({type(exc).__name__})") from None
        return b"".join(chunks)
