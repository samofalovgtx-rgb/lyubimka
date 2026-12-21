"""Unit tests for the checks, scoring and snippets. No network: FetchResult is built by hand."""
from __future__ import annotations

import pytest

from hdrscan.checks import (FAIL, INFO, PASS, WARN, Check, check_cookies, check_csp, check_disclosure,
                            check_frame, check_hsts, check_https, check_permissions, check_referrer,
                            check_xcto, check_xxss, csp_weaknesses, grade, mask_cookie, parse_cookie,
                            parse_csp, run_checks, score)
from hdrscan.fetch import FetchResult, Hop, normalize_url
from hdrscan.i18n import STRINGS, T
from hdrscan.render_terminal import safe
from hdrscan.snippets import build

STRICT_CSP = ("default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; "
              "frame-ancestors 'none'")


def res(headers=None, url="https://site.test/", final=None, chain=None, cookies=()):
    final = final or url
    r = FetchResult(url=url, final_url=final, status=200,
                    chain=chain if chain is not None else [Hop(final, 200)])
    r.headers = {k.lower(): v for k, v in (headers or {}).items()}
    r.set_cookies = list(cookies)
    return r


def keys(check: Check) -> list[str]:
    return [k for k, _ in check.notes]


# ------------------------------------------------------------------ CSP parsing
def test_parse_csp_first_directive_wins_and_policies_merge():
    d = parse_csp("default-src 'self'; script-src a.test b.test; script-src evil.test, img-src *")
    assert d["default-src"] == ["'self'"]
    assert d["script-src"] == ["a.test", "b.test"]
    assert d["img-src"] == ["*"]


def test_csp_strict_policy_has_no_issues():
    major, minor = csp_weaknesses(STRICT_CSP)
    assert major == [] and minor == []


@pytest.mark.parametrize("policy,key", [
    ("img-src 'self'", "csp_no_script_src"),
    ("default-src 'self' 'unsafe-inline'", "csp_unsafe_inline"),
    ("script-src 'self' 'unsafe-eval'", "csp_unsafe_eval"),
    ("script-src *", "csp_wildcard"),
    ("script-src https:", "csp_wildcard"),
    ("script-src http://cdn.test", "csp_wildcard"),
])
def test_csp_major_issues(policy, key):
    major, _ = csp_weaknesses(policy)
    assert key in [k for k, _ in major]


def test_csp_inline_with_nonce_is_only_minor():
    major, minor = csp_weaknesses("script-src 'self' 'unsafe-inline' 'nonce-abc123'; object-src 'none'; base-uri 'none'")
    assert major == []
    assert [k for k, _ in minor] == ["csp_inline_ignored"]


def test_check_csp_scores():
    assert check_csp(res({})).status == FAIL
    ok = check_csp(res({"Content-Security-Policy": STRICT_CSP}))
    assert (ok.status, ok.points) == (PASS, 20)
    weak = check_csp(res({"Content-Security-Policy": "default-src * 'unsafe-inline' 'unsafe-eval'"}))
    assert weak.status == WARN and weak.points == 4          # floor: a policy is still better than none
    ro = check_csp(res({"Content-Security-Policy-Report-Only": STRICT_CSP}))
    assert (ro.status, ro.points) == (WARN, 4) and keys(ro) == ["csp_report_only"]


# ------------------------------------------------------------------ HTTPS / HSTS
def test_https_redirect_permanent_and_temporary():
    chain = [Hop("http://site.test/", 301, "https://site.test/"), Hop("https://site.test/", 200)]
    c = check_https(res(url="http://site.test/", final="https://site.test/", chain=chain))
    assert (c.status, c.points) == (PASS, 15)
    chain[0] = Hop("http://site.test/", 302, "https://site.test/")
    c = check_https(res(url="http://site.test/", final="https://site.test/", chain=chain))
    assert (c.status, c.points) == (WARN, 10)


def test_https_missing_and_downgrade():
    c = check_https(res(url="http://site.test/"))
    assert c.status == FAIL and keys(c) == ["https_none"]
    c = check_https(res(url="https://site.test/", final="http://site.test/"))
    assert c.status == FAIL and keys(c) == ["https_downgrade"]
    assert check_https(res()).status == PASS


@pytest.mark.parametrize("value,status,points,key", [
    ("", FAIL, 0, "hsts_missing"),
    ("max-age=0", FAIL, 0, "hsts_zero"),
    ("max-age=86400", WARN, 8, "hsts_short"),
    ("max-age=31536000; includeSubDomains", PASS, 15, "hsts_ok"),
    ("includeSubDomains", WARN, 5, "hsts_bad"),
])
def test_hsts(value, status, points, key):
    c = check_hsts(res({"Strict-Transport-Security": value} if value else {}))
    assert (c.status, c.points) == (status, points)
    assert key in keys(c)


def test_hsts_without_subdomains_is_noted_and_ignored_over_http():
    c = check_hsts(res({"Strict-Transport-Security": "max-age=31536000"}))
    assert c.status == PASS and "hsts_no_sub" in keys(c)
    c = check_hsts(res({"Strict-Transport-Security": "max-age=31536000"}, url="http://site.test/"))
    assert c.status == FAIL and keys(c) == ["hsts_http_only"]


# ------------------------------------------------------------------ other headers
def test_xcto():
    assert check_xcto(res({"X-Content-Type-Options": "nosniff"})).status == PASS
    assert check_xcto(res({"X-Content-Type-Options": "sniff"})).status == WARN
    assert check_xcto(res({})).status == FAIL


def test_frame_protection():
    assert check_frame(res({})).status == FAIL
    assert check_frame(res({"X-Frame-Options": "DENY"})).status == PASS
    assert check_frame(res({"X-Frame-Options": "ALLOW-FROM https://a.test"})).status == WARN
    # frame-ancestors takes precedence over X-Frame-Options, as in browsers
    c = check_frame(res({"Content-Security-Policy": "frame-ancestors *", "X-Frame-Options": "DENY"}))
    assert c.status == WARN and keys(c) == ["frame_any"]
    c = check_frame(res({"Content-Security-Policy": "frame-ancestors 'self'"}))
    assert c.status == PASS and c.value == "frame-ancestors 'self'"


@pytest.mark.parametrize("value,status", [
    ("", WARN),
    ("unsafe-url", FAIL),
    ("no-referrer-when-downgrade", WARN),
    ("strict-origin-when-cross-origin", PASS),
    ("unsafe-url, strict-origin-when-cross-origin", PASS),   # the last known token is the one used
    ("whatever", WARN),
])
def test_referrer(value, status):
    assert check_referrer(res({"Referrer-Policy": value} if value else {})).status == status


def test_permissions():
    assert check_permissions(res({"Permissions-Policy": "camera=()"})).status == PASS
    legacy = check_permissions(res({"Feature-Policy": "camera 'none'"}))
    assert (legacy.status, legacy.points) == (WARN, 2)
    assert check_permissions(res({})).points == 0


# ------------------------------------------------------------------ cookies
def test_parse_cookie_flags():
    ck = parse_cookie("sid=abc; Path=/; Secure; HttpOnly; SameSite=Strict")
    assert (ck.name, ck.secure, ck.httponly, ck.samesite) == ("sid", True, True, "strict")


def test_mask_cookie_hides_the_value():
    masked = mask_cookie("PHPSESSID=9b1c4f0e7a2d; path=/; HttpOnly")
    assert "9b1c4f0e7a2d" not in masked
    assert masked.startswith("PHPSESSID=…") and "HttpOnly" in masked


def test_cookies_scoring():
    assert check_cookies(res()).status == PASS          # no cookies, nothing to protect
    good = check_cookies(res(cookies=["s=1; Secure; HttpOnly; SameSite=Lax"]))
    assert (good.status, good.points) == (PASS, 10)
    half = check_cookies(res(cookies=["s=1; Secure; HttpOnly; SameSite=Lax", "t=2; path=/"]))
    assert half.status == WARN and half.points == 5
    bad = check_cookies(res(cookies=["t=2; SameSite=None"]))
    assert bad.status == FAIL
    assert "cookie_none_insecure" in keys(bad)
    assert "t=…" in bad.value and "t=2" not in bad.value


# ------------------------------------------------------------------ disclosure, legacy
def test_disclosure():
    assert check_disclosure(res({"Server": "nginx"})).status == PASS
    c = check_disclosure(res({"Server": "Apache/2.4.29 (Ubuntu)", "X-Powered-By": "PHP/7.4.3"}))
    assert (c.status, c.points) == (FAIL, 0)
    assert c.value.splitlines() == ["Server: Apache/2.4.29 (Ubuntu)", "X-Powered-By: PHP/7.4.3"]
    c = check_disclosure(res({"Server": "nginx/1.25.3"}))
    assert (c.status, c.points) == (WARN, 5)


def test_xxss_is_informational_only():
    assert check_xxss(res({})) is None
    assert check_xxss(res({"X-XSS-Protection": "0"})) is None
    c = check_xxss(res({"X-XSS-Protection": "1; mode=block"}))
    assert c.status == INFO and c.max_points == 0


# ------------------------------------------------------------------ grade and score
@pytest.mark.parametrize("points,letter", [(100, "A"), (90, "A"), (89, "B"), (75, "B"), (74, "C"),
                                           (60, "C"), (59, "D"), (40, "D"), (39, "F"), (0, "F")])
def test_grade_boundaries(points, letter):
    assert grade(points) == letter


def test_score_is_a_percentage_of_max_points():
    assert score([Check("a", PASS, 15, 15), Check("b", FAIL, 0, 5)]) == 75
    assert score([]) == 0


def test_perfect_headers_give_a_100():
    r = res({"Strict-Transport-Security": "max-age=63072000; includeSubDomains",
             "Content-Security-Policy": STRICT_CSP, "X-Content-Type-Options": "nosniff",
             "Referrer-Policy": "no-referrer", "Permissions-Policy": "camera=()", "Server": "nginx"},
            cookies=["s=1; Secure; HttpOnly; SameSite=Strict"])
    checks = run_checks(r)
    assert all(c.status == PASS for c in checks)
    assert score(checks) == 100


# ------------------------------------------------------------------ snippets
def test_snippets_only_for_what_is_missing():
    checks = run_checks(res({"X-Content-Type-Options": "nosniff", "Server": "nginx/1.25.3"},
                            url="http://shop.test/"))
    nginx, apache = build(checks, "http://shop.test/", "en")
    assert 'add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;' in nginx
    assert "Header always set Strict-Transport-Security" in apache
    assert "server_tokens off;" in nginx and "ServerTokens Prod" in apache
    assert "return 301 https://$host$request_uri;" in nginx
    assert "X-Content-Type-Options" not in nginx      # already passing, not repeated
    assert "shop.test" in nginx


def test_snippets_when_everything_passes():
    checks = [Check("hsts", PASS, 15, 15)]
    nginx, apache = build(checks, "https://site.test/", "uk")
    assert nginx.startswith("#") and "add_header" not in nginx and "Header" not in apache


# ------------------------------------------------------------------ misc
def test_both_languages_have_the_same_strings():
    assert set(STRINGS["uk"]) == set(STRINGS["en"])


def test_every_note_key_is_translated():
    r = res({"Content-Security-Policy": "default-src * 'unsafe-inline' 'unsafe-eval'",
             "X-Frame-Options": "ALLOW-FROM https://a.test", "Referrer-Policy": "unsafe-url",
             "X-XSS-Protection": "1", "Server": "Apache/2.4.29", "X-Powered-By": "PHP/7.4"},
            url="http://site.test/", cookies=["a=1; SameSite=None"])
    for lang in ("uk", "en"):
        t = T(lang)
        for c in run_checks(r):
            for (key, _), text in zip(c.notes, t.notes(c)):
                assert key in STRINGS[lang], key
                assert "{" not in text, text


def test_normalize_url():
    assert normalize_url("example.test") == "https://example.test"
    assert normalize_url(" http://a.test/x ") == "http://a.test/x"
    with pytest.raises(ValueError):
        normalize_url("ftp://a.test/")


def test_terminal_safe_neutralises_control_characters():
    out = safe("ok\x1b[31mred\x07\u202ebidi")
    assert "\x1b" not in out and "\x07" not in out and "\u202e" not in out
