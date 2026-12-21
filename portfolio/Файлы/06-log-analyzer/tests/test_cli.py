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
