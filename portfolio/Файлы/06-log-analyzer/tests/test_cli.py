"""End-to-end: generate the sample logs, run the CLI, check the outputs."""
import csv
import hashlib
import os
import subprocess
import sys

import pytest

import analyze
from logsift.describe import safe

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    out = tmp_path_factory.mktemp("logs")
    subprocess.run([sys.executable, os.path.join(ROOT, "make_sample_logs.py"), "--out", str(out), "--seed", "42"],
                   check=True, capture_output=True)
    return out


def test_sample_generator_is_deterministic(sample, tmp_path):
    subprocess.run([sys.executable, os.path.join(ROOT, "make_sample_logs.py"), "--out", str(tmp_path), "--seed", "42"],
                   check=True, capture_output=True)
    for name in ("access.log", "auth.log", "access.log.3.gz"):
        a = hashlib.sha256((sample / name).read_bytes()).hexdigest()
        b = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
        assert a == b, name


def test_sample_uses_documentation_ranges_only(sample):
    import ipaddress
    allowed = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")]
    from logsift.parser import read_access_logs, read_auth_logs
    entries, _ = read_access_logs([str(sample / "access.log"), str(sample / "access.log.3.gz")])
    events, _ = read_auth_logs([str(sample / "auth.log")], year=2026)
    ips = {e.ip for e in entries} | {e.ip for e in events}
    for ip in ips:
        addr = ipaddress.ip_address(ip)
        assert any(addr.version == n.version and addr in n for n in allowed), ip


def test_cli_finds_planted_incidents(sample, tmp_path, capsys):
    out = tmp_path / "report"
    code = analyze.main([str(sample / "access.log*"), "--auth", str(sample / "auth.log"), "--out", str(out),
                         "--blocklist", "--json", "report.json", "--color", "never", "--fail-on", "critical"])
    assert code == 2  # a critical incident exists (the exposed .git), so --fail-on critical trips
    text = capsys.readouterr().out
    assert "Знайдено інцидентів: 5" in text and "пошкоджених: 7" in text
    with open(out / "flagged_ips.csv", encoding="utf-8-sig") as fh:
        rows = {r["ip"]: r for r in csv.DictReader(fh)}
    assert rows["203.0.113.66"]["reasons"] == "ssh_bruteforce"
    assert rows["192.0.2.147"]["reasons"] == "path_scan"
    assert rows["2001:db8:bad:7::17"]["severity"] == "critical"
    assert {"198.51.100.23", "198.51.100.24"} <= set(rows)
    nginx = (out / "blocklist-nginx.conf").read_text(encoding="utf-8")
    assert "deny 203.0.113.66;" in nginx and "REVIEW BEFORE USE" in nginx
    ipset = (out / "blocklist-ipset.txt").read_text(encoding="utf-8")
    assert "add logsift-block6 2001:db8:bad:7::17" in ipset
    html = (out / "report.html").read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>") and "203.0.113.66" in html and "kvitka-shop.example" in html
    assert (out / "report.json").exists()


def test_allowlist_and_block_min(sample, tmp_path):
    out = tmp_path / "r"
    analyze.main([str(sample / "access.log*"), "--auth", str(sample / "auth.log"), "--out", str(out), "-q",
                  "--blocklist", "--block-min", "critical", "--allow", "203.0.113.66"])
    with open(out / "flagged_ips.csv", encoding="utf-8-sig") as fh:
        ips = {r["ip"] for r in csv.DictReader(fh)}
    assert "203.0.113.66" not in ips
    nginx = (out / "blocklist-nginx.conf").read_text(encoding="utf-8")
    assert [l for l in nginx.splitlines() if l.startswith("deny")] == ["deny 2001:db8:bad:7::17;  # critical: path_scan, scanner_ua"]


def test_english_output(sample, tmp_path, capsys):
    analyze.main([str(sample / "access.log"), "--out", str(tmp_path), "--lang", "en", "--color", "never"])
    out = capsys.readouterr().out
    assert "Incidents found" in out and "Request spike" in out
    assert '<html lang="en">' in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_hostile_log_content_is_escaped(tmp_path, capsys):
    log = tmp_path / "access.log"
    lines = []
    for i in range(10):
        lines.append(f'192.0.2.66 - - [18/Dec/2026:03:12:{i:02d} +0200] "GET /.env{i}?x=<img src=x onerror=alert(1)> HTTP/1.1" 404 10 '
                     f'"-" "sqlmap <script>alert(1)</script> \\x1b[31mRED"')
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    analyze.main([str(log), "--out", str(tmp_path), "--color", "never"])
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img src=x" not in html
    term = capsys.readouterr().out
    assert "\x1b[31m" not in term  # an escape sequence from the log never reaches the terminal raw


def test_safe_neutralises_control_characters():
    assert safe("a\x1b[2Jb\u202eevil") == "a\\x1b[2Jb\\x202eevil"
    assert safe("x" * 200, 10) == "x" * 9 + "…"


def test_missing_file_is_a_clean_error(tmp_path, capsys):
    assert analyze.main([str(tmp_path / "nope.log"), "--out", str(tmp_path)]) == 1
    assert "file not found" in capsys.readouterr().err


def line(ip, minute, second, path="/", status=200):
    return (f'{ip} - - [18/Dec/2026:03:{minute:02d}:{second:02d} +0200] "GET {path} HTTP/1.1" {status} 512 '
            f'"https://kvitka-shop.example/" "Mozilla/5.0"')


def test_wrong_arguments_are_clean_errors(tmp_path, capsys):
    log = tmp_path / "access.log"
    log.write_text(line("192.0.2.1", 0, 0) + "\n", encoding="utf-8")
    assert analyze.main([str(tmp_path / "acces.log*"), "--out", str(tmp_path / "r")]) == 1    # a typo in a pattern
    assert "file not found" in capsys.readouterr().err and not (tmp_path / "r").exists()
    assert analyze.main([str(log), "--allow", "office", "--out", str(tmp_path / "r")]) == 1
    assert "--allow" in capsys.readouterr().err
    assert analyze.main([str(log), "--allow-file", str(tmp_path / "none.txt"), "--out", str(tmp_path / "r")]) == 1
    assert "cannot read" in capsys.readouterr().err
    assert analyze.main([str(log), "--out", str(log)]) == 1                                   # --out points at a file
    assert "cannot write" in capsys.readouterr().err


def test_allow_file_from_notepad(tmp_path):
    log = tmp_path / "access.log"
    log.write_text("\n".join(line("192.0.2.66", 0, i, f"/.env{i}", 404) for i in range(10)) + "\n", encoding="utf-8")
    allow = tmp_path / "allow.txt"
    allow.write_bytes(b"\xef\xbb\xbf192.0.2.66\r\n  # office\r\n")                      # BOM, CRLF, indented comment
    assert analyze.main([str(log), "--allow-file", str(allow), "--out", str(tmp_path), "-q"]) == 0
    assert "192.0.2.66" not in (tmp_path / "flagged_ips.csv").read_text(encoding="utf-8-sig")


def test_empty_or_foreign_file_is_not_reported_as_clean(tmp_path, capsys):
    empty = tmp_path / "access.log"
    empty.write_text("", encoding="utf-8")
    auth = tmp_path / "auth.log"
    auth.write_text("Dec 15 03:17:01 web-01 CRON[5]: session opened\n", encoding="utf-8")
    for path in (empty, auth):                                   # an empty file, then an auth.log passed as an access log
        assert analyze.main([str(path), "--out", str(tmp_path / "r"), "--color", "never"]) == 0
        text = capsys.readouterr().out
        assert "Жодного рядка не розібрано" in text and "не знайдено" not in text
    assert "Жодного рядка не розібрано" in (tmp_path / "r" / "report.html").read_text(encoding="utf-8")


def test_blocklist_never_contains_internal_addresses(tmp_path, capsys):
    rows = [line(f"192.0.2.{s % 9 + 1}", m, s) for m in range(40) for s in range(0, 60, 12)]      # 5 requests a minute
    for ip, start in (("10.0.0.5", 40), ("127.0.0.1", 44), ("::1", 48), ("198.51.100.23", 52)):  # four floods, 4 min each
        rows += [line(ip, m, s % 60, f"/search?q={s}") for m in range(start, start + 3) for s in range(240)]
    log = tmp_path / "access.log"
    log.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert analyze.main([str(log), "--out", str(tmp_path), "--blocklist", "--color", "never"]) == 0
    nginx = (tmp_path / "blocklist-nginx.conf").read_text(encoding="utf-8")
    assert [l.split(";")[0] for l in nginx.splitlines() if l.startswith("deny")] == ["deny 198.51.100.23"]
    assert "Left out on purpose" in nginx and "10.0.0.5, 127.0.0.1, ::1" in nginx
    ipset = (tmp_path / "blocklist-ipset.txt").read_text(encoding="utf-8")
    assert "REVIEW BEFORE USE" in ipset and [l for l in ipset.splitlines() if l.startswith("add")] == ["add logsift-block 198.51.100.23 -exist"]
    with open(tmp_path / "flagged_ips.csv", encoding="utf-8-sig") as fh:
        assert {"10.0.0.5", "127.0.0.1", "::1", "198.51.100.23"} <= {r["ip"] for r in csv.DictReader(fh)}   # still shown for review
    assert "не потрапили внутрішні адреси" in capsys.readouterr().out
    assert "не потрапили внутрішні адреси" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_demo_label_only_for_documentation_addresses(sample, tmp_path, capsys):
    analyze.main([str(sample / "access.log"), "--out", str(tmp_path / "demo"), "--color", "never", "--json", "r.json"])
    assert "демо" in capsys.readouterr().out
    assert 'class="demo"' in (tmp_path / "demo" / "report.html").read_text(encoding="utf-8")
    assert '"sample_data": true' in (tmp_path / "demo" / "r.json").read_text(encoding="utf-8")
    log = tmp_path / "access.log"
    log.write_text(line("192.0.2.1", 0, 0) + "\n" + line("10.1.2.3", 0, 1) + "\n", encoding="utf-8")
    analyze.main([str(log), "--out", str(tmp_path / "own"), "--color", "never"])
    assert "демо" not in capsys.readouterr().out
    assert 'class="demo"' not in (tmp_path / "own" / "report.html").read_text(encoding="utf-8")


def test_csv_separator_for_excel(sample, tmp_path):
    analyze.main([str(sample / "access.log.3.gz"), "--out", str(tmp_path), "-q", "--csv-sep", ";"])
    with open(tmp_path / "flagged_ips.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh, delimiter=";"))
    assert rows[0][:3] == ["ip", "severity", "reasons"] and rows[1][0] == "192.0.2.147"


def test_legacy_console_encoding_does_not_crash(sample, tmp_path):
    env = dict(os.environ, PYTHONIOENCODING="cp866")             # what a piped stdout looks like on an old Windows setup
    run = subprocess.run([sys.executable, os.path.join(ROOT, "analyze.py"), str(sample / "access.log"), "--out", str(tmp_path)],
                         capture_output=True, env=env)
    assert run.returncode == 0 and run.stderr == b""
    assert "Знайдено інцидентів" in run.stdout.decode("utf-8")
