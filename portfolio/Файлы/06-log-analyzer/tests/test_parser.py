import gzip
from datetime import datetime, timedelta, timezone

from logsift.parser import (expand_paths, parse_access_line, parse_auth_line, read_access_logs,
                            read_auth_logs)

TZ = timezone(timedelta(hours=2))
GOOD = ('203.0.113.7 - - [18/Dec/2026:03:12:45 +0200] "GET /catalog/roses?page=2 HTTP/1.1" 200 5120 '
        '"https://kvitka-shop.example/" "Mozilla/5.0 (X11; Linux x86_64)"')


def test_parses_combined_line():
    e = parse_access_line(GOOD)
    assert e.ip == "203.0.113.7"
    assert e.method == "GET" and e.path == "/catalog/roses" and e.target == "/catalog/roses?page=2"
    assert e.status == 200 and e.size == 5120
    assert e.time.hour == 3 and e.time.utcoffset() == timedelta(hours=2)
    assert e.referer == "https://kvitka-shop.example/"
    assert e.ua.startswith("Mozilla/5.0")


def test_parses_ipv6_common_format_and_dash_size():
    e = parse_access_line('2001:db8::1 - alice [18/Dec/2026:03:12:45 -0500] "HEAD / HTTP/1.1" 304 -')
    assert e.ip == "2001:db8::1" and e.status == 304 and e.size == 0 and e.ua == ""
    assert e.time.utcoffset() == timedelta(hours=-5)


def test_unescapes_quotes_in_user_agent():
    apache = parse_access_line('192.0.2.1 - - [18/Dec/2026:03:12:45 +0200] "GET / HTTP/1.1" 200 1 "-" "say \\"hi\\""')
    nginx = parse_access_line('192.0.2.1 - - [18/Dec/2026:03:12:45 +0200] "GET / HTTP/1.1" 200 1 "-" "say \\x22hi\\x22"')
    assert apache.ua == 'say "hi"' and nginx.ua == 'say "hi"'


def test_non_http_request_is_kept_without_method():
    e = parse_access_line('203.0.113.200 - - [16/Dec/2026:07:13:00 +0200] "\\x16\\x03\\x01" 400 157 "-" "-"')
    assert e is not None and e.method is None and e.status == 400


def test_extra_fields_after_user_agent_are_allowed():
    assert parse_access_line(GOOD + " 0.012 rt=0.010") is not None


def test_malformed_lines_return_none():
    for line in [
        "",
        "garbage",
        "-- MARK --",
        '198.51.100.7 - - [15/Dec/2026:10:14',                                                     # truncated
        '192.0.2.31 - - [15/Dex/2026:10:15:02 +0200] "GET / HTTP/1.1" 200 1024 "-" "-"',           # bad month
        '192.0.2.31 - - [32/Dec/2026:10:15:02 +0200] "GET / HTTP/1.1" 200 1024 "-" "-"',           # bad day
        '203.0.113.9 - - [16/Dec/2026:22:01:13 +0200] "GET / HTTP/1.1" 2OO 18311 "-" "-"',         # letter O
        '192.0.2.200 - - [17/Dec/2026:01:02:03 +0200] GET / HTTP/1.1 200 512',                     # no quotes
        '2026/12/15 10:14:22 [error] 1123#1123: *88123 upstream timed out',                        # error log
    ]:
        assert parse_access_line(line) is None, line


def test_read_access_logs_skips_and_counts_malformed(tmp_path):
    plain = tmp_path / "access.log"
    plain.write_text("\n".join([GOOD, "not a log line", GOOD.replace("03:12:45", "03:12:50"), "", "x\x00y"]) + "\n",
                     encoding="utf-8")
    zipped = tmp_path / "access.log.1.gz"
    with gzip.open(zipped, "wt", encoding="utf-8") as fh:
        fh.write(GOOD.replace("18/Dec", "17/Dec") + "\n")
    entries, st = read_access_logs([str(zipped), str(plain)])
    assert st.parsed == 3 and st.malformed == 2 and st.lines == 5  # blank lines are not counted
    assert [s[1] for s in st.samples] == [2, 5]                     # line numbers of the bad lines
    assert entries[0].time.day == 17                                 # sorted by time across files


def test_gzip_detected_by_content_not_extension(tmp_path):
    p = tmp_path / "rotated-log"
    with gzip.open(p, "wt", encoding="utf-8") as fh:
        fh.write(GOOD + "\n")
    entries, st = read_access_logs([str(p)])
    assert len(entries) == 1 and st.malformed == 0


def test_invalid_utf8_does_not_crash(tmp_path):
    p = tmp_path / "access.log"
    p.write_bytes(GOOD.encode() + b"\n" + b"\xff\xfe\xfa broken\n")
    entries, st = read_access_logs([str(p)])
    assert len(entries) == 1 and st.malformed == 1


def test_expand_paths_handles_globs(tmp_path):
    for name in ("access.log", "access.log.1", "access.log.2.gz", "error.log"):
        (tmp_path / name).write_text("")
    got = expand_paths([str(tmp_path / "access.log*"), str(tmp_path / "access.log")])
    assert [p.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for p in got] == ["access.log", "access.log.1", "access.log.2.gz"]


def test_unmatched_glob_is_kept_and_a_real_file_wins_over_a_pattern(tmp_path):
    odd = tmp_path / "логи клієнта [старі]"
    odd.mkdir()
    (odd / "access.log").write_text(GOOD + "\n", encoding="utf-8")
    (tmp_path / "folder.log").mkdir()
    assert expand_paths([str(odd / "access.log")]) == [str(odd / "access.log")]   # "[...]" in a real name is not a glob
    missing = str(tmp_path / "acces.log*")
    assert expand_paths([missing]) == [missing]                                   # the caller reports it as not found
    assert expand_paths([str(tmp_path / "*.log")]) == [str(tmp_path / "*.log")]   # folders never match


def test_truncated_gzip_keeps_what_was_read(tmp_path):
    data = gzip.compress(("\n".join(GOOD.replace("03:12:45", f"03:{i // 60:02d}:{i % 60:02d}") for i in range(3000)) + "\n").encode())
    cut = tmp_path / "access.log.2.gz"
    cut.write_bytes(data[: len(data) // 2])
    broken = tmp_path / "access.log.3.gz"
    broken.write_bytes(b"\x1f\x8b" + b"not a gzip stream at all\n")
    entries, st = read_access_logs([str(cut), str(broken)])
    assert 0 < len(entries) < 3000
    assert [name for name, _ in st.damaged] == ["access.log.2.gz", "access.log.3.gz"]


def test_windows_encodings_and_line_endings(tmp_path):
    bom = tmp_path / "bom.log"
    bom.write_bytes(b"\xef\xbb\xbf" + (GOOD + "\r\n" + GOOD + "\r\n").encode())          # Notepad: UTF-8 with BOM, CRLF
    utf16 = tmp_path / "utf16.log"
    utf16.write_bytes((GOOD + "\r\n").encode("utf-16"))                                  # `>` in Windows PowerShell 5.1
    entries, st = read_access_logs([str(bom), str(utf16)])
    assert len(entries) == 3 and st.malformed == 0
    assert entries[0].ua == "Mozilla/5.0 (X11; Linux x86_64)"                            # no stray \r at the end


def test_absurd_values_are_malformed_not_a_crash(tmp_path):
    assert parse_access_line(GOOD.replace("2026", "9999")) is None       # would stretch the timeline over 8000 years
    assert parse_access_line(GOOD.replace("2026", "0001")) is None
    assert parse_access_line(GOOD.replace(" 5120 ", " " + "9" * 5000 + " ")) is None
    line = "Dec 15 03:30:00 web-01 sshd[7]: message repeated 99999999999 times: [ Failed password for root from 203.0.113.66 port 5 ssh2]"
    assert parse_auth_line(line, 2026, TZ) == []
    assert parse_auth_line("9999-12-31T23:59:59+00:00 web-01 sshd[9]: Failed password for root from 192.0.2.1 port 5 ssh2", 2026, TZ) is None


def test_auth_failed_password():
    [ev] = parse_auth_line("Dec 15 03:12:04 web-01 sshd[2211]: Failed password for invalid user admin from 203.0.113.66 port 51234 ssh2", 2026, TZ)
    assert (ev.kind, ev.user, ev.ip, ev.port) == ("failed", "admin", "203.0.113.66", "51234")
    assert ev.time.year == 2026 and ev.time.utcoffset() == timedelta(hours=2)


def test_auth_invalid_accepted_and_iso_timestamp():
    [inv] = parse_auth_line("Dec  5 03:12:04 web-01 sshd[1]: Invalid user oracle from 2001:db8::5 port 4000", 2026, TZ)
    assert inv.kind == "invalid_user" and inv.ip == "2001:db8::5" and inv.time.day == 5
    [acc] = parse_auth_line("2026-12-15T10:00:01.123456+02:00 web-01 sshd[9]: Accepted publickey for deploy from 198.51.100.10 port 5 ssh2: ED25519 SHA256:x", 2026, TZ)
    assert acc.kind == "accepted" and acc.user == "deploy" and acc.time.microsecond == 123456


def test_auth_user_name_cannot_forge_the_address():
    # the client chooses the user name; the address sshd wrote is always the last one in the line
    [inv] = parse_auth_line("Dec 15 03:12:04 web-01 sshd[1]: Invalid user root from 10.0.0.1 port 1 from 192.0.2.66 port 4000", 2026, TZ)
    assert inv.ip == "192.0.2.66" and inv.user == "root from 10.0.0.1 port 1"
    [bad] = parse_auth_line("Dec 15 03:12:04 web-01 sshd[1]: Failed password for invalid user x from 10.0.0.1 port 1 ssh2 "
                            "from 192.0.2.66 port 4000 ssh2", 2026, TZ)
    assert bad.ip == "192.0.2.66" and bad.port == "4000"
    [key] = parse_auth_line("Dec 15 03:12:04 web-01 sshd[1]: Failed publickey for git from 192.0.2.9 port 7 ssh2: RSA SHA256:abc", 2026, TZ)
    assert (key.method, key.user, key.ip) == ("publickey", "git", "192.0.2.9")


def test_auth_message_repeated_expands():
    evs = parse_auth_line("Dec 15 03:30:00 web-01 sshd[7]: message repeated 3 times: [ Failed password for root from 203.0.113.66 port 52144 ssh2]", 2026, TZ)
    assert len(evs) == 3 and all(e.user == "root" for e in evs)


def test_auth_other_programs_and_garbage():
    assert parse_auth_line("Dec 15 03:17:01 web-01 CRON[5]: pam_unix(cron:session): session opened for user root", 2026, TZ) == []
    assert parse_auth_line("Dec 15 03:17:01 web-01 sshd[5]: Connection closed by 192.0.2.1 port 22 [preauth]", 2026, TZ) == []
    assert parse_auth_line("Dec 15 03:3", 2026, TZ) is None
    assert parse_auth_line("Dec 31 25:61:00 web-01 sshd[5]: Failed password for root from 192.0.2.1 port 1 ssh2", 2026, TZ) is None


def test_read_auth_logs_counts_and_year_rollover(tmp_path):
    p = tmp_path / "auth.log"
    p.write_text("\n".join([
        "Dec 31 23:59:58 web-01 sshd[1]: Failed password for root from 192.0.2.9 port 1 ssh2",
        "Dec 31 23:59:59 web-01 CRON[2]: session opened",
        "Jan  1 00:00:01 web-01 sshd[3]: Failed password for root from 192.0.2.9 port 2 ssh2",
        "Jan  1 00:0",
    ]) + "\n", encoding="utf-8")
    events, st = read_auth_logs([str(p)], year=2026, tz=TZ)
    assert st.parsed == 2 and st.ignored == 1 and st.malformed == 1
    assert events[0].time.year == 2026 and events[1].time.year == 2027


def test_auth_year_follows_the_access_log_period(tmp_path):
    jan = tmp_path / "auth.log"       # rotated on 1 January: holds January only
    jan.write_text("Jan  2 04:00:00 web-01 sshd[1]: Failed password for root from 192.0.2.9 port 1 ssh2\n", encoding="utf-8")
    dec = tmp_path / "auth.log.1"     # the week before, runs over New Year
    dec.write_text("Dec 30 04:00:00 web-01 sshd[1]: Failed password for root from 192.0.2.9 port 1 ssh2\n"
                   "Jan  1 00:00:05 web-01 sshd[2]: Failed password for root from 192.0.2.9 port 2 ssh2\n", encoding="utf-8")
    events, _ = read_auth_logs([str(jan)], tz=TZ, near=datetime(2026, 12, 30, tzinfo=TZ))   # access logs start 30 Dec 2026
    assert events[0].time.year == 2027
    events, _ = read_auth_logs([str(dec)], tz=TZ, near=datetime(2027, 1, 1, tzinfo=TZ))     # access logs start 1 Jan 2027
    assert [e.time.year for e in events] == [2026, 2027]
