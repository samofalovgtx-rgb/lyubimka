"""Security header checks. Each check is a pure function of a FetchResult.

A check returns a status (pass / warn / fail / info), points out of a maximum, the raw
value it looked at, and notes as (i18n key, params) so the same result can be printed in
Ukrainian or English.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .fetch import FetchResult

PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"
HALF_YEAR = 15_552_000


@dataclass
class Check:
    id: str
    status: str
    points: int
    max_points: int
    value: str = ""
    notes: list[tuple[str, dict]] = field(default_factory=list)

    def note(self, key: str, **params) -> "Check":
        self.notes.append((key, params))
        return self


# ---------------------------------------------------------------- CSP parsing
def parse_csp(policy: str) -> dict[str, list[str]]:
    """'default-src 'self'; script-src a b' -> {'default-src': ["'self'"], 'script-src': ['a', 'b']}.
    Several policies (repeated headers joined with ', ') are merged; the first directive wins, as in browsers."""
    out: dict[str, list[str]] = {}
    for chunk in re.split(r"[;,]", policy):
        parts = chunk.strip().split()
        if not parts:
            continue
        name = parts[0].lower()
        if name not in out:
            out[name] = parts[1:]
    return out


def csp_weaknesses(policy: str) -> tuple[list[tuple[str, dict]], list[tuple[str, dict]]]:
    """Return (major, minor) issues as i18n notes."""
    d = parse_csp(policy)
    major: list[tuple[str, dict]] = []
    minor: list[tuple[str, dict]] = []
    script_dir = "script-src" if "script-src" in d else ("default-src" if "default-src" in d else None)
    if script_dir is None:
        major.append(("csp_no_script_src", {}))
    else:
        src = [s.lower() for s in d[script_dir]]
        has_nonce_or_hash = any(s.startswith(("'nonce-", "'sha256-", "'sha384-", "'sha512-")) for s in src)
        if "'unsafe-inline'" in src:
            if has_nonce_or_hash:
                minor.append(("csp_inline_ignored", {"dir": script_dir}))
            else:
                major.append(("csp_unsafe_inline", {"dir": script_dir}))
        if "'unsafe-eval'" in src:
            major.append(("csp_unsafe_eval", {"dir": script_dir}))
        wild = [s for s in src if s in ("*", "http:", "https:", "data:", "blob:") or s.startswith("http://")]
        if wild:
            major.append(("csp_wildcard", {"dir": script_dir, "src": " ".join(wild)}))
    default_none = d.get("default-src", []) == ["'none'"]
    if "object-src" not in d and not default_none:
        minor.append(("csp_object_src", {}))
    elif "object-src" in d and d["object-src"] != ["'none'"]:
        minor.append(("csp_object_src", {}))
    if "base-uri" not in d:
        minor.append(("csp_base_uri", {}))
    style = d.get("style-src", d.get("default-src", []))
    if "'unsafe-inline'" in [s.lower() for s in style] and not any(n[0] == "csp_unsafe_inline" for n in major):
        minor.append(("csp_style_inline", {}))
    return major, minor


# ---------------------------------------------------------------- checks
def check_https(r: FetchResult) -> Check:
    c = Check("https", FAIL, 0, 15)
    if r.scheme_in == "http":
        first = r.chain[0] if r.chain else None
        if r.scheme_final == "https":
            c.value = f"{first.status} → {r.final_url}" if first else r.final_url
            if first and first.status in (301, 308):
                c.status, c.points = PASS, 15
                c.note("https_redirect_ok", code=first.status)
            else:
                c.status, c.points = WARN, 10
                c.note("https_redirect_temp", code=first.status if first else "?")
        else:
            c.value = r.final_url
            c.note("https_none")
    else:
        if r.scheme_final == "https":
            c.status, c.points, c.value = PASS, 15, r.final_url
            c.note("https_used")
        else:
            c.value = r.final_url
            c.note("https_downgrade")
    return c


def check_hsts(r: FetchResult) -> Check:
    c = Check("hsts", FAIL, 0, 15)
    value = r.headers.get("strict-transport-security", "")
    c.value = value
    if r.scheme_final != "https":
        c.note("hsts_http_only" if value else "hsts_missing_http")
        return c
    if not value:
        return c.note("hsts_missing")
    m = re.search(r"max-age\s*=\s*\"?(\d+)", value, re.I)
    if not m:
        c.status, c.points = WARN, 5
        return c.note("hsts_bad")
    age = int(m.group(1))
    if age == 0:
        return c.note("hsts_zero")
    if age < HALF_YEAR:
        c.status, c.points = WARN, 8
        c.note("hsts_short", days=age // 86400)
    else:
        c.status, c.points = PASS, 15
        c.note("hsts_ok", days=age // 86400)
    if "includesubdomains" not in value.lower():
        c.note("hsts_no_sub")
    return c


def check_csp(r: FetchResult) -> Check:
    c = Check("csp", FAIL, 0, 20)
    policy = r.headers.get("content-security-policy", "")
    report_only = r.headers.get("content-security-policy-report-only", "")
    if not policy:
        if report_only:
            c.status, c.points, c.value = WARN, 4, report_only
            return c.note("csp_report_only")
        return c.note("csp_missing")
    c.value = policy
    major, minor = csp_weaknesses(policy)
    c.points = max(4, 20 - 6 * len(major) - min(3, len(minor)))
    c.status = WARN if major else PASS
    if not major and not minor:
        c.note("csp_ok")
    c.notes.extend(major + minor)
    return c


def check_xcto(r: FetchResult) -> Check:
    c = Check("xcto", FAIL, 0, 10)
    value = r.headers.get("x-content-type-options", "")
    c.value = value
    if not value:
        return c.note("missing")
    if value.strip().lower() == "nosniff":
        c.status, c.points = PASS, 10
        return c.note("xcto_ok")
    c.status, c.points = WARN, 3
    return c.note("xcto_bad")


def check_frame(r: FetchResult) -> Check:
    c = Check("frame", FAIL, 0, 10)
    csp = parse_csp(r.headers.get("content-security-policy", ""))
    xfo = r.headers.get("x-frame-options", "")
    if "frame-ancestors" in csp:
        src = csp["frame-ancestors"]
        c.value = "frame-ancestors " + " ".join(src)
        if "*" in src or "https:" in src or "http:" in src:
            c.status, c.points = WARN, 3
            return c.note("frame_any")
        c.status, c.points = PASS, 10
        return c.note("frame_fa_ok")
    c.value = xfo
    if not xfo:
        return c.note("frame_missing")
    v = xfo.strip().upper()
    if v in ("DENY", "SAMEORIGIN"):
        c.status, c.points = PASS, 10
        return c.note("frame_xfo_ok")
    if v.startswith("ALLOW-FROM"):
        c.status, c.points = WARN, 4
        return c.note("frame_allow_from")
    c.status, c.points = WARN, 2
    return c.note("frame_bad")


STRICT_REFERRER = {"no-referrer", "same-origin", "strict-origin", "strict-origin-when-cross-origin"}
LOOSE_REFERRER = {"no-referrer-when-downgrade", "origin", "origin-when-cross-origin"}


def check_referrer(r: FetchResult) -> Check:
    c = Check("referrer", WARN, 2, 5)
    value = r.headers.get("referrer-policy", "")
    c.value = value
    if not value:
        return c.note("referrer_missing")
    tokens = [t.strip().lower() for t in value.split(",") if t.strip()]
    known = [t for t in tokens if t in STRICT_REFERRER | LOOSE_REFERRER | {"unsafe-url"}]
    effective = known[-1] if known else ""
    if effective in STRICT_REFERRER:
        c.status, c.points = PASS, 5
        return c.note("referrer_ok")
    if effective in LOOSE_REFERRER:
        c.status, c.points = WARN, 3
        return c.note("referrer_loose", value=effective)
    if effective == "unsafe-url":
        c.status, c.points = FAIL, 0
        return c.note("referrer_unsafe")
    c.status, c.points = WARN, 1
    return c.note("referrer_unknown")


def check_permissions(r: FetchResult) -> Check:
    c = Check("permissions", WARN, 0, 5)
    value = r.headers.get("permissions-policy", "")
    if value:
        c.status, c.points, c.value = PASS, 5, value
        return c.note("permissions_ok")
    legacy = r.headers.get("feature-policy", "")
    if legacy:
        c.points, c.value = 2, legacy
        return c.note("permissions_legacy")
    return c.note("permissions_missing")


@dataclass
class Cookie:
    name: str
    secure: bool
    httponly: bool
    samesite: str


def mask_cookie(header: str) -> str:
    """Show a Set-Cookie header without its value: reports must not leak session tokens."""
    first, _, rest = header.partition(";")
    name = first.split("=", 1)[0].strip()
    return f"{name}=…" + (f";{rest}" if rest else "")


def parse_cookie(header: str) -> Cookie:
    parts = [p.strip() for p in header.split(";")]
    name = parts[0].split("=", 1)[0].strip() or "(unnamed)"
    attrs = {}
    for p in parts[1:]:
        k, _, v = p.partition("=")
        attrs[k.strip().lower()] = v.strip()
    return Cookie(name=name[:60], secure="secure" in attrs, httponly="httponly" in attrs,
                  samesite=attrs.get("samesite", "").lower())


def check_cookies(r: FetchResult) -> Check:
    c = Check("cookies", PASS, 10, 10)
    if not r.set_cookies:
        return c.note("cookies_none")
    cookies = [parse_cookie(h) for h in r.set_cookies]
    expected = present = 0
    for ck in cookies:
        samesite_ok = ck.samesite in ("lax", "strict") or (ck.samesite == "none" and ck.secure)
        flags = [("Secure", ck.secure), ("HttpOnly", ck.httponly), ("SameSite", samesite_ok)]
        expected += len(flags)
        present += sum(ok for _, ok in flags)
        missing = [f for f, ok in flags if not ok]
        if missing:
            c.note("cookie_missing", name=ck.name, flags=", ".join(missing))
        if ck.samesite == "none" and not ck.secure:
            c.note("cookie_none_insecure", name=ck.name)
    ratio = present / expected
    c.points = round(10 * ratio)
    c.status = PASS if ratio == 1 else (WARN if ratio >= 0.5 else FAIL)
    if ratio == 1:
        c.note("cookies_ok", n=len(cookies))
    c.value = "\n".join(mask_cookie(h) for h in r.set_cookies)
    return c


VERSION_RE = re.compile(r"\d+(\.\d+)+")
LEAKY = ("x-powered-by", "x-aspnet-version", "x-aspnetmvc-version", "x-generator", "x-runtime", "x-drupal-cache")


def check_disclosure(r: FetchResult) -> Check:
    c = Check("disclosure", PASS, 10, 10)
    shown = []
    server = r.headers.get("server", "")
    penalty = 0
    if server:
        shown.append(f"Server: {server}")
        if VERSION_RE.search(server):
            penalty += 5
            c.note("disc_server_version", value=server)
    for h in LEAKY:
        if h in r.headers:
            penalty += 5
            name = "-".join(p.capitalize() for p in h.split("-")).replace("Aspnet", "AspNet").replace("Aspnetmvc", "AspNetMvc")
            shown.append(f"{name}: {r.headers[h]}")
            c.note("disc_header", name=name, value=r.headers[h])
    c.points = max(0, 10 - penalty)
    c.status = PASS if c.points == 10 else (WARN if c.points >= 5 else FAIL)
    if c.points == 10:
        c.note("disc_ok")
    c.value = "\n".join(shown)
    return c


def check_xxss(r: FetchResult) -> Check | None:
    value = r.headers.get("x-xss-protection")
    if value is None or value.strip() == "0":
        return None
    return Check("xxss", INFO, 0, 0, value).note("xxss_legacy")


SCORED = (check_https, check_hsts, check_csp, check_xcto, check_frame, check_referrer, check_permissions,
          check_cookies, check_disclosure)


def run_checks(r: FetchResult) -> list[Check]:
    out = [f(r) for f in SCORED]
    extra = check_xxss(r)
    if extra:
        out.append(extra)
    return out


GRADES = ((90, "A"), (75, "B"), (60, "C"), (40, "D"), (0, "F"))


def grade(score: int) -> str:
    for floor, letter in GRADES:
        if score >= floor:
            return letter
    return "F"


def score(checks: list[Check]) -> int:
    total = sum(c.max_points for c in checks)
    return round(100 * sum(c.points for c in checks) / total) if total else 0
