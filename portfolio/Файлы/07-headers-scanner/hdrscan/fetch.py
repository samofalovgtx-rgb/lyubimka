"""Fetch a URL with requests, following redirects by hand so every hop is recorded."""
from __future__ import annotations

import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import requests

from . import __version__
from .i18n import T

USER_AGENT = f"hdrscan/{__version__} (security headers check)"


@dataclass
class Hop:
    url: str
    status: int
    location: str = ""


@dataclass
class FetchResult:
    url: str                                   # as given
    final_url: str = ""
    status: int = 0
    chain: list[Hop] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)       # lower-case name -> value (repeats joined with ", ")
    raw_headers: list[tuple[str, str]] = field(default_factory=list)
    set_cookies: list[str] = field(default_factory=list)
    error: str = ""                            # English text; empty when the page was fetched
    error_note: tuple[str, dict] | None = None  # the same as (i18n key, params), for the reports
    elapsed_ms: int = 0

    @property
    def scheme_in(self) -> str:
        return urlsplit(self.url).scheme.lower()

    @property
    def scheme_final(self) -> str:
        return urlsplit(self.final_url or self.url).scheme.lower()


def normalize_url(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http(s) URL: {url}")
    return url


def _header_items(resp: requests.Response) -> list[tuple[str, str]]:
    raw = getattr(resp.raw, "headers", None)
    if raw is not None and hasattr(raw, "items"):
        return [(k, v) for k, v in raw.items()]          # urllib3 keeps repeated headers as separate items
    return list(resp.headers.items())


def _location(resp: requests.Response) -> str:
    """requests decodes headers as latin-1, but servers often send a Cyrillic path in Location as raw UTF-8."""
    value = resp.headers.get("Location", "")
    try:
        return value.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return value


def fetch(url: str, timeout: float = 10.0, verify: bool | str = True, max_hops: int = 10,
          session: requests.Session | None = None, user_agent: str = USER_AGENT) -> FetchResult:
    result = FetchResult(url=url)
    sess = session or requests.Session()
    current = url
    start = time.monotonic()
    try:
        for _ in range(max_hops + 1):
            resp = sess.get(current, allow_redirects=False, timeout=timeout, verify=verify, stream=True,
                            headers={"User-Agent": user_agent, "Accept": "text/html,*/*;q=0.8"})
            location = _location(resp)
            result.chain.append(Hop(current, resp.status_code, location))
            if resp.is_redirect and location:
                resp.close()
                current = urljoin(current, location)
                continue
            items = _header_items(resp)
            result.final_url, result.status = current, resp.status_code
            result.raw_headers = items
            merged: dict[str, str] = {}
            for k, v in items:
                lk = k.lower()
                if lk == "set-cookie":
                    result.set_cookies.append(v)
                    continue
                merged[lk] = f"{merged[lk]}, {v}" if lk in merged else v
            result.headers = merged
            resp.close()
            break
        else:
            result.error_note = ("err_redirects", {"n": max_hops})
    except requests.exceptions.RequestException as exc:
        result.error_note = _explain(exc, timeout)
    except ValueError as exc:                    # urllib3 and urlsplit reject some host names with errors of their own
        result.error_note = ("err_url", {"detail": _text(exc)})
    except OSError as exc:
        result.error_note = ("err_other", {"detail": _text(exc)})
    if result.error_note:
        result.error = T("en").note(result.error_note)
    result.elapsed_ms = int((time.monotonic() - start) * 1000)
    if not result.final_url and result.chain:
        result.final_url = result.chain[-1].url
    return result


def _causes(exc: BaseException) -> list[BaseException]:
    """exc and everything wrapped in it: requests wraps urllib3, which wraps the socket or ssl error."""
    todo: list = [exc]
    seen: list[BaseException] = []
    while todo:
        e = todo.pop(0)
        if isinstance(e, BaseException) and not any(e is s for s in seen):
            seen.append(e)
            todo += [getattr(e, "reason", None), *e.args, e.__cause__, e.__context__]
    return seen


def _text(exc: BaseException) -> str:
    return " ".join(str(exc).split())[:200]


def _explain(exc: Exception, timeout: float) -> tuple[str, dict]:
    """Say what went wrong in plain words instead of printing nested exception reprs."""
    chain = _causes(exc)

    def find(kind):
        return next((e for e in chain if isinstance(e, kind)), None)

    cert = find(ssl.SSLCertVerificationError)
    if cert:
        return "err_cert", {"detail": (cert.verify_message or _text(cert)).rstrip(".")}
    tls = find(ssl.SSLError)
    if tls or isinstance(exc, requests.exceptions.SSLError):
        reason = getattr(tls, "reason", None)
        return "err_tls", {"detail": reason.replace("_", " ").lower() if reason else _text(chain[-1])}
    if find(socket.gaierror):
        return "err_dns", {}
    if find(ConnectionRefusedError):
        return "err_refused", {}
    if isinstance(exc, requests.exceptions.Timeout) or find(TimeoutError):
        return "err_timeout", {"sec": f"{timeout:g}"}
    if isinstance(exc, (requests.exceptions.InvalidURL, requests.exceptions.InvalidSchema,
                        requests.exceptions.MissingSchema)):
        return "err_url", {"detail": _text(exc)}
    last = chain[-1]
    detail = f"{type(last).__name__}: {_text(last)}"
    return ("err_connection" if isinstance(exc, requests.exceptions.ConnectionError) else "err_other"), {"detail": detail}
