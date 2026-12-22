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
    assert rep.result.error_note[0] == "err_cert" and "(" not in rep.result.error_note[1]["detail"]
    assert rep.checks == []


def test_unreachable_host():
    rep = scan_url(f"http://127.0.0.1:{free_port()}/", timeout=3)
    assert not rep.ok and rep.result.error.startswith("connection failed")
    assert rep.result.error_note == ("err_refused", {})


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


def redirect_to(serve, location: bytes, code: int = 301) -> str:
    """A server whose only answer is a redirect with these exact bytes in Location."""
    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            self.wfile.write(b"HTTP/1.1 %d Moved\r\nLocation: " % code + location + b"\r\nContent-Length: 0\r\n\r\n")

    return serve(handler_class=Redirect)


def test_cyrillic_location_sent_as_raw_utf8(serve):
    seen = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    target = serve(handler_class=Target)
    r = fetch(redirect_to(serve, (target + "новини/?q=київ").encode("utf-8")))
    assert not r.error and r.final_url == target + "новини/?q=київ"
    assert seen == ["/%D0%BD%D0%BE%D0%B2%D0%B8%D0%BD%D0%B8/?q=%D0%BA%D0%B8%D1%97%D0%B2"]


@pytest.mark.parametrize("location", [b"http://a..b.test/", b"http://[::1/", b"http://127.0.0.1:99999/",
                                      b"ftp://127.0.0.1/x", b"mailto:a@example.com"])
def test_broken_redirect_target_is_an_error_not_a_crash(serve, location):
    r = fetch(redirect_to(serve, location), timeout=3)
    assert r.error and r.error_note[0] == "err_url"
    assert not r.status and not r.headers


def test_server_that_never_answers_times_out():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)                               # accepts the connection, never replies
        r = fetch(f"http://127.0.0.1:{srv.getsockname()[1]}/", timeout=0.5)
    assert r.error_note == ("err_timeout", {"sec": "0.5"})


def test_garbage_instead_of_http(serve):
    class Garbage(BaseHTTPRequestHandler):
        def handle(self):
            self.rfile.readline()
            self.wfile.write(b"this is not http\r\n\r\n")

    r = fetch(serve(handler_class=Garbage), timeout=3)
    assert r.error_note[0] == "err_connection" and "BadStatusLine" in r.error


def test_busy_port_is_reported_with_its_number(demo, tmp_path):
    from demo_server import DemoServers
    taken = demo.bad.server_address[1]
    with pytest.raises(OSError, match=f"port {taken} "):
        DemoServers(0, taken, 0, cert_dir=str(tmp_path))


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
    assert scan.main([f"http://127.0.0.1:{free_port()}/", *args]) == 3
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


def test_cli_rejects_bad_options_with_code_1(tmp_path, capsys):
    url = f"http://127.0.0.1:{free_port()}/"
    for extra in (["--timeout", "0"], ["--timeout", "-5"], ["--timeout", "nan"], ["--timeout", "soon"],
                  ["--user-agent", "сканер"], ["--user-agent", "a\nb"], ["--fail-under", "E"], ["--no-such-option"]):
        with pytest.raises(SystemExit) as exc:
            scan.main([url, "--out", str(tmp_path), *extra])
        assert exc.value.code == 1, extra             # 2 is reserved for --fail-under
    assert "Traceback" not in capsys.readouterr().err
    assert scan.main(["", "--out", str(tmp_path), "-q"]) == 1


def test_cli_output_folder_problems(demo, tmp_path, capsys):
    blocker = tmp_path / "file.txt"
    blocker.write_text("x", encoding="utf-8")
    assert scan.main([demo.bad_url, "--out", str(blocker), "-q"]) == 1
    assert "cannot create the output folder" in capsys.readouterr().err
    assert scan.main([demo.bad_url, "--out", str(tmp_path), "--html", "missing/dir/r.html", "-q"]) == 1
    assert "cannot write" in capsys.readouterr().err
    assert (tmp_path / "report.json").exists()         # the other report is still written


def test_unreachable_site_is_explained_in_both_languages(tmp_path, capsys):
    url = f"http://127.0.0.1:{free_port()}/"
    assert scan.main([url, "--out", str(tmp_path), "--color", "never"]) == 3
    assert "з'єднання відхилено" in capsys.readouterr().out
    assert scan.main([url, "--out", str(tmp_path), "--color", "never", "--lang", "en"]) == 3
    out = capsys.readouterr().out
    assert "nothing answers on this port" in out and "Error(" not in out
    data = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert data["results"][0]["error_kind"] == "refused" and data["results"][0]["grade"] is None
    assert "nothing answers on this port" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_demo_label_only_when_asked(demo, tmp_path, capsys):
    args = [demo.bad_url, "--cacert", demo.ca, "--out", str(tmp_path), "--color", "never"]
    scan.main(args)
    assert "demo_server.py" not in capsys.readouterr().out
    assert 'class="demo"' not in (tmp_path / "report.html").read_text(encoding="utf-8")
    scan.main([*args, "--demo"])
    assert "demo_server.py" in capsys.readouterr().out
    assert 'class="demo"' in (tmp_path / "report.html").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["demo"] is True


def test_idn_host_is_sent_as_punycode(serve, monkeypatch):
    seen = []

    class Host(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Host"))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):
            pass

    port = serve(handler_class=Host).rsplit(":", 1)[1].rstrip("/")
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **kw: real("127.0.0.1", *a, **kw))
    monkeypatch.setenv("NO_PROXY", "*")                 # the request must stay on this machine
    rep = scan_url(f"http://мій-сайт.укр:{port}/")
    assert rep.ok and seen == [f"xn----8sbzcl6aj8m.xn--j1amh:{port}"]
    assert "server_name xn----8sbzcl6aj8m.xn--j1amh;" in rep.nginx
