"""Fetch a URL with requests, following redirects by hand so every hop is recorded."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import requests

from . import __version__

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
    error: str = ""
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
            location = resp.headers.get("Location", "")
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
            result.error = f"too many redirects (>{max_hops})"
    except requests.exceptions.SSLError as exc:
        result.error = f"TLS error: {_short(exc)}"
    except requests.exceptions.ConnectionError as exc:
        result.error = f"connection failed: {_short(exc)}"
    except requests.exceptions.Timeout:
        result.error = f"timeout after {timeout:g}s"
    except requests.exceptions.RequestException as exc:
        result.error = _short(exc)
    result.elapsed_ms = int((time.monotonic() - start) * 1000)
    if not result.final_url and result.chain:
        result.final_url = result.chain[-1].url
    return result


def _short(exc: Exception) -> str:
    text = str(exc)
    for marker in ("Caused by ", "(Caused by "):
        if marker in text:
            text = text.split(marker, 1)[1]
    return text.strip("() ")[:200]
