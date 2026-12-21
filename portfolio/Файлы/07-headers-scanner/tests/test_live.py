"""End-to-end tests against real local servers (started in fixtures, 127.0.0.1 only)."""
from __future__ import annotations

import json
import socket
from http.server import BaseHTTPRequestHandler

import pytest

import scan
from hdrscan.checks import FAIL, INFO, PASS, WARN
from hdrscan.core import scan_url
from hdrscan.fetch import USER_AGENT, fetch


def by_id(report):
    return {c.id: c for c in report.checks}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ------------------------------------------------------------------ demo sites
def test_bad_demo_site_gets_an_f(demo):
    rep = scan_url(demo.bad_url, verify=demo.ca)
    assert rep.ok and rep.grade == "F" and rep.score < 40
    c = by_id(rep)
    assert c["https"].status == FAIL
    assert c["hsts"].status == FAIL
    assert c["csp"].status == WARN and {"csp_unsafe_inline", "csp_unsafe_eval", "csp_wildcard"} <= {k for k, _ in c["csp"].notes}
    assert c["xcto"].status == FAIL
    assert c["frame"].status == WARN                     # ALLOW-FROM is ignored by modern browsers
    assert c["referrer"].status == FAIL
    assert c["cookies"].status == FAIL
    assert c["disclosure"].status == FAIL
    assert c["xxss"].status == INFO
    assert len(c["cookies"].value.splitlines()) == 2     # both Set-Cookie headers were seen
    assert "9b1c4f0e7a2d" not in c["cookies"].value      # session value masked


def test_good_demo_site_redirects_and_gets_an_a(demo):
    rep = scan_url(demo.good_url, verify=demo.ca)
    assert rep.ok, rep.result.error
    assert [h.status for h in rep.result.chain] == [301, 200]
    assert rep.result.final_url == demo.good_https_url
    assert (rep.grade, rep.score) == ("A", 100)
    assert all(c.status == PASS for c in rep.checks)
    assert by_id(rep)["https"].notes[0][0] == "https_redirect_ok"


def test_https_directly(demo):
    rep = scan_url(demo.good_https_url, verify=demo.ca)
    assert rep.grade == "A"
    assert by_id(rep)["https"].notes[0][0] == "https_used"


def test_untrusted_certificate_is_an_error_not_a_grade(demo):
    rep = scan_url(demo.good_https_url)                   # demo CA not trusted
    assert not rep.ok and rep.result.error.startswith("TLS error")
    assert rep.checks == []


def test_unreachable_host():
    rep = scan_url(f"http://localhost:{free_port()}/", timeout=3)
    assert not rep.ok and rep.result.error.startswith("connection failed")


# ------------------------------------------------------------------ edge cases with custom servers
def test_redirect_loop_stops(serve):
    class Loop(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "/again")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    r = fetch(serve(handler_class=Loop), max_hops=5)
    assert r.error.startswith("too many redirects") and len(r.chain) == 6


def test_user_agent_is_sent(serve):
    seen = []

    class Echo(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("User-Agent"))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    url = serve(handler_class=Echo)
    scan_url(url)
    scan_url(url, user_agent="my-audit/1.0")
    assert seen == [USER_AGENT, "my-audit/1.0"]


def test_repeated_headers_are_merged(serve):
    url = serve([("Content-Security-Policy", "script-src 'self'"),
                 ("Content-Security-Policy", "object-src 'none'"),
                 ("Set-Cookie", "a=1; Secure; HttpOnly; SameSite=Lax"),
                 ("Set-Cookie", "b=2; Secure; HttpOnly; SameSite=Strict")])
    r = fetch(url)
    assert r.headers["content-security-policy"] == "script-src 'self', object-src 'none'"
    assert len(r.set_cookies) == 2


# ------------------------------------------------------------------ CLI
def test_cli_writes_reports(demo, tmp_path, capsys):
    code = scan.main([demo.bad_url, demo.good_url, "--cacert", demo.ca, "--out", str(tmp_path), "--color", "never"])
    assert code == 0
    out = capsys.readouterr().out
    assert "F" in out and "A" in out and "report.html" in out
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert [r["grade"] for r in data["results"]] == ["F", "A"]
    assert data["results"][1]["redirects"][0]["status"] == 301
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<script src" not in html and "http://cdn" not in html      # self-contained, fonts only
    for text in (html, json.dumps(data)):
        assert "9b1c4f0e7a2d" not in text and "5e0c8a71d2" not in text   # cookie values never stored


def test_cli_fail_under_and_errors(demo, tmp_path):
    args = ["--cacert", demo.ca, "--out", str(tmp_path), "-q"]
    assert scan.main([demo.good_url, *args, "--fail-under", "B"]) == 0
    assert scan.main([demo.bad_url, *args, "--fail-under", "B"]) == 2
    assert scan.main([f"http://localhost:{free_port()}/", *args]) == 3
    assert scan.main(["ftp://nope.test/", *args]) == 1
    assert scan.main([demo.good_url, "--cacert", str(tmp_path / "missing.pem"), "-q"]) == 1


def test_cli_english(demo, tmp_path, capsys):
    scan.main([demo.bad_url, "--out", str(tmp_path), "--lang", "en", "--color", "never", "--json", ""])
    out = capsys.readouterr().out
    assert "Cookie flags" in out
    assert not (tmp_path / "report.json").exists()
    assert 'lang="en"' in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_hostile_header_values_are_escaped(serve, tmp_path, capsys):
    url = serve([("Server", "<script>alert(1)</script>"),
                 ("X-Powered-By", "\x1b[2J\x1b[31mPWNED"),
                 ("Content-Security-Policy", "script-src '<img src=x onerror=alert(2)>'")])
    assert scan.main([url, "--out", str(tmp_path), "--color", "never"]) == 0
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<script>alert(1)" not in html and "&lt;script&gt;alert(1)" in html
    assert "<img src=x" not in html
    out = capsys.readouterr().out
    assert "\x1b" not in out
