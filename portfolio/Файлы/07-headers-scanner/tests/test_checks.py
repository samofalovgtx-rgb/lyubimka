"""Unit tests for the checks, scoring and snippets. No network: FetchResult is built by hand."""
from __future__ import annotations

import pytest

from hdrscan.checks import (FAIL, INFO, PASS, WARN, Check, check_cookies, check_csp, check_disclosure,
                            check_frame, check_hsts, check_https, check_permissions, check_referrer,
                            check_xcto, check_xxss, csp_weaknesses, grade, mask_cookie, parse_cookie,
                            parse_csp, run_checks, score, split_policies)
from hdrscan.fetch import FetchResult, Hop, normalize_url
from hdrscan.i18n import STRINGS, T
from hdrscan.render_terminal import safe
from hdrscan.snippets import build, config_host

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
def test_parse_csp_first_directive_wins():
    d = parse_csp("default-src 'self'; script-src a.test b.test; script-src evil.test; ; IMG-SRC *")
    assert d == {"default-src": ["'self'"], "script-src": ["a.test", "b.test"], "img-src": ["*"]}


def test_several_policies_are_kept_apart():
    assert split_policies("script-src 'self', object-src 'none',") == [{"script-src": ["'self'"]},
                                                                      {"object-src": ["'none'"]}]


def test_with_several_policies_only_shared_weaknesses_count():
    # the browser applies both policies, so the strict one decides about scripts
    major, minor = csp_weaknesses("default-src * 'unsafe-inline' 'unsafe-eval', " + STRICT_CSP)
    assert major == [] and minor == []
    major, _ = csp_weaknesses("script-src 'self' 'unsafe-eval', default-src 'self' 'unsafe-eval'")
    assert [k for k, _ in major] == ["csp_unsafe_eval"]
    # one policy adds what the other lacks
    _, minor = csp_weaknesses("script-src 'self', object-src 'none'; base-uri 'none'")
    assert minor == []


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


def test_csp_strict_dynamic_makes_scheme_fallbacks_harmless():
    # the pattern recommended for a nonce-based policy: old browsers use https: and 'unsafe-inline', new ones ignore them
    tail = "; object-src 'none'; base-uri 'none'"
    major, _ = csp_weaknesses("script-src 'nonce-r4nd0m' 'strict-dynamic' https: 'unsafe-inline'" + tail)
    assert major == []
    major, _ = csp_weaknesses("script-src 'sha256-AbCd' 'strict-dynamic' https:" + tail)
    assert major == []
    major, _ = csp_weaknesses("script-src 'strict-dynamic' https:" + tail)          # no nonce: https: still counts
    assert [k for k, _ in major] == ["csp_wildcard"]
    major, _ = csp_weaknesses("script-src 'nonce-r4nd0m' 'strict-dynamic' 'unsafe-eval'" + tail)
    assert [k for k, _ in major] == ["csp_unsafe_eval"]


def test_csp_blob_is_not_reported_as_any_source():
    major, _ = csp_weaknesses("script-src 'self' blob:; object-src 'none'; base-uri 'none'")
    assert major == []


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


def test_https_redirect_is_judged_by_the_hop_that_leaves_http():
    chain = [Hop("http://site.test/", 302, "http://www.site.test/"),
             Hop("http://www.site.test/", 301, "https://www.site.test/"), Hop("https://www.site.test/", 200)]
    c = check_https(res(url="http://site.test/", final="https://www.site.test/", chain=chain))
    assert (c.status, c.points) == (PASS, 15) and c.notes[0][1] == {"code": 301}
    chain[0], chain[1] = (Hop("http://site.test/", 301, "http://www.site.test/"),
                          Hop("http://www.site.test/", 307, "https://www.site.test/"))
    c = check_https(res(url="http://site.test/", final="https://www.site.test/", chain=chain))
    assert (c.status, c.points) == (WARN, 10) and c.notes[0][1] == {"code": 307}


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
    ("max-age=15552000", PASS, 15, "hsts_ok"),              # 180 days is the threshold
    ("max-age=15551999", WARN, 8, "hsts_short"),
    ("max-age=31536000; includeSubDomains", PASS, 15, "hsts_ok"),
    ('max-age="31536000"; includeSubDomains; preload', PASS, 15, "hsts_ok"),
    ("includeSubDomains", FAIL, 0, "hsts_bad"),             # no max-age: browsers ignore the whole header
    ("max-age=-1", FAIL, 0, "hsts_bad"),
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
    assert check_xcto(res({"X-Content-Type-Options": "nosniff, nosniff"})).status == PASS   # header sent twice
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
    # with two policies the stricter frame-ancestors is the one that holds
    c = check_frame(res({"Content-Security-Policy": "frame-ancestors *, frame-ancestors 'none'"}))
    assert c.status == PASS and c.value == "frame-ancestors 'none'"
    assert check_frame(res({"Content-Security-Policy": "frame-ancestors https://*"})).status == WARN


def test_frame_options_sent_twice_or_in_conflict():
    assert check_frame(res({"X-Frame-Options": "SAMEORIGIN, sameorigin"})).status == PASS
    c = check_frame(res({"X-Frame-Options": "DENY, SAMEORIGIN"}))
    assert c.status == WARN and keys(c) == ["frame_conflict"]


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


def test_cookie_name_prefixes():
    flags = "; Secure; HttpOnly; SameSite=Lax"
    assert check_cookies(res(cookies=["__Host-sid=1; Path=/" + flags, "__Secure-id=1" + flags])).status == PASS
    c = check_cookies(res(cookies=["__Host-sid=1; Path=/; Domain=site.test" + flags]))
    assert c.status == WARN and keys(c) == ["cookie_prefix_host"]
    c = check_cookies(res(cookies=["__Host-sid=1; Path=/app" + flags]))
    assert keys(c) == ["cookie_prefix_host"]
    c = check_cookies(res(cookies=["__Secure-id=1; HttpOnly; SameSite=Lax"]))
    assert keys(c) == ["cookie_missing", "cookie_prefix_secure"]


# ------------------------------------------------------------------ disclosure, legacy
def test_disclosure():
    assert check_disclosure(res({"Server": "nginx"})).status == PASS
    c = check_disclosure(res({"Server": "Apache/2.4.29 (Ubuntu)", "X-Powered-By": "PHP/7.4.3"}))
    assert (c.status, c.points) == (FAIL, 0)
    assert c.value.splitlines() == ["Server: Apache/2.4.29 (Ubuntu)", "X-Powered-By: PHP/7.4.3"]
    c = check_disclosure(res({"Server": "nginx/1.25.3"}))
    assert (c.status, c.points) == (WARN, 5)
    c = check_disclosure(res({"X-AspNet-Version": "4.0.30319", "X-AspNetMvc-Version": "5.2"}))
    assert c.value.splitlines() == ["X-AspNet-Version: 4.0.30319", "X-AspNetMvc-Version: 5.2"]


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
    assert "X-Powered-By" not in nginx                # only headers the site really sends are mentioned


def syntax_lines(text):
    return [line for line in text.splitlines() if line and not line.startswith("#")]


def test_snippets_are_safe_to_paste():
    checks = run_checks(res({"Server": "Apache/2.4.29", "X-Powered-By": "PHP/7.4", "X-Generator": "Drupal 9"},
                            url="http://shop.test/", cookies=["a=1"]))
    nginx, apache = build(checks, "http://shop.test/", "uk")
    # the strict starter policy must not be enforced straight away: it would break inline scripts and CDNs
    assert 'add_header Content-Security-Policy-Report-Only "default-src' in nginx
    assert 'Header always set Content-Security-Policy-Report-Only "default-src' in apache
    assert "add_header Content-Security-Policy " not in nginx and "set Content-Security-Policy " not in apache
    assert "preload" not in nginx + apache
    for name in ("X-Powered-By", "X-Generator"):
        assert f"proxy_hide_header {name};" in nginx and f"Header always unset {name}" in apache
    body = nginx.split("server {")[0]
    assert all(line.endswith(";") for line in syntax_lines(body)), body
    assert all(line.endswith(" always;") for line in syntax_lines(body) if line.startswith("add_header"))
    assert all(line.split()[0] in ("Header", "ServerTokens", "ServerSignature", "<VirtualHost", "ServerName",
                                   "Redirect", "</VirtualHost>") for line in syntax_lines(apache))
    assert nginx.count("{") == nginx.count("}")
    # every risky line has its warning right above it
    lines = nginx.splitlines()
    for marker in ("Strict-Transport-Security", "Content-Security-Policy-Report-Only", "proxy_cookie_flags", "server {"):
        i = next(n for n, line in enumerate(lines) if line.startswith(("add_header " + marker, marker)))
        assert lines[i - 1].startswith("#"), marker


def test_snippets_for_a_site_that_is_already_in_report_only():
    checks = [check_csp(res({"Content-Security-Policy-Report-Only": STRICT_CSP}))]
    nginx, apache = build(checks, "https://site.test/", "en")
    assert "add_header" not in nginx and "Header" not in apache.replace("mod_headers", "")
    assert "rename it to Content-Security-Policy" in nginx


def test_snippet_host_is_punycode_and_never_hostile():
    assert config_host("https://мій-сайт.укр/шлях") == "xn----8sbzcl6aj8m.xn--j1amh"
    assert config_host("https://Shop.Test:8443/") == "shop.test"
    assert config_host("https://a;b{c}/") == "example.com"
    nginx, apache = build([Check("https", FAIL, 0, 15)], "http://мій-сайт.укр/", "uk")
    assert "server_name xn----8sbzcl6aj8m.xn--j1amh;" in nginx
    assert "ServerName xn----8sbzcl6aj8m.xn--j1amh" in apache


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
