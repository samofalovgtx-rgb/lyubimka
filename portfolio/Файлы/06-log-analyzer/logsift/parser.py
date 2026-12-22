"""Parsers for web server access logs (nginx/Apache "combined") and SSH auth.log.

Every function here is defensive: a line that cannot be parsed is skipped and
counted, never raised as an exception. Log content is untrusted input.
"""
from __future__ import annotations

import glob
import gzip
import io
import os
import re
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable, Iterator

MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}

# 203.0.113.7 - - [18/Dec/2026:03:12:45 +0200] "GET /x HTTP/1.1" 200 512 "ref" "ua"
# Quoted fields may contain escaped quotes (Apache: \" , nginx: \x22).
_Q = r'"((?:[^"\\]|\\.)*)"'
COMBINED_RE = re.compile(
    r'^(?P<ip>[0-9A-Fa-f:.]+)\s+\S+\s+(?P<user>\S+)\s+\[(?P<time>[^\]]+)\]\s+'
    + _Q.replace("(", "(?P<request>", 1)
    + r'\s+(?P<status>\d{3})\s+(?P<size>\d{1,18}|-)'
    + r'(?:\s+' + _Q.replace("(", "(?P<referer>", 1) + r'\s+' + _Q.replace("(", "(?P<ua>", 1) + r')?'
    + r'(?:\s.*)?$'
)
TIME_RE = re.compile(r'^(\d{2})/([A-Z][a-z]{2})/(\d{4}):(\d{2}):(\d{2}):(\d{2})\s+([+-])(\d{2})(\d{2})$')

SYSLOG_RE = re.compile(
    r'^(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2})\s+(?P<hms>\d{2}:\d{2}:\d{2})\s+(?P<host>\S+)\s+(?P<prog>[^:\[\s]+)(?:\[\d+\])?:\s+(?P<msg>.*)$')
ISO_SYSLOG_RE = re.compile(
    r'^(?P<ts>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)\s+(?P<host>\S+)\s+(?P<prog>[^:\[\s]+)(?:\[\d+\])?:\s+(?P<msg>.*)$')

_IP = r'(?P<ip>[0-9A-Fa-f:.]+)'
# The user name comes from the client and may itself contain " from 10.0.0.1 port 1". The match is
# greedy, so the address is always the last "from IP port N" of the line: the one sshd wrote.
SSH_FAILED_RE = re.compile(
    r'^Failed (?P<method>password|publickey|keyboard-interactive/pam|none) for (?:invalid user )?(?P<user>.*) from ' + _IP + r' port (?P<port>\d+)(?:\s.*)?$')
SSH_INVALID_RE = re.compile(r'^Invalid user (?P<user>.*) from ' + _IP + r'(?: port (?P<port>\d+))?$')
SSH_ACCEPTED_RE = re.compile(
    r'^Accepted (?P<method>password|publickey|keyboard-interactive/pam) for (?P<user>\S+) from ' + _IP + r' port (?P<port>\d+)')
REPEATED_RE = re.compile(r'^message repeated (?P<n>\d{1,6}) times: \[\s*(?P<msg>.*?)\s*\]$')

# A clock that was never set (1970) or a damaged year (9999) must not stretch the timeline over decades.
MIN_YEAR, MAX_YEAR = 1995, datetime.now().year + 1


@dataclass(slots=True)
class AccessEntry:
    ip: str
    time: datetime
    method: str | None
    target: str          # full request target, including query string
    path: str            # target without query string
    protocol: str | None
    status: int
    size: int
    referer: str
    ua: str
    source: str


@dataclass(slots=True)
class AuthEvent:
    time: datetime
    ip: str
    kind: str            # "failed" | "invalid_user" | "accepted"
    user: str
    method: str
    port: str
    source: str


@dataclass
class ParseStats:
    files: list[str] = field(default_factory=list)
    lines: int = 0
    parsed: int = 0
    malformed: int = 0
    ignored: int = 0          # auth.log lines that are valid but not SSH auth events
    samples: list[tuple[str, int, str]] = field(default_factory=list)  # (file, line_no, text)
    damaged: list[tuple[str, int]] = field(default_factory=list)       # (.gz file cut short, lines read from it)

    def bad(self, source: str, line_no: int, text: str, keep: int = 8) -> None:
        self.malformed += 1
        if len(self.samples) < keep:
            self.samples.append((os.path.basename(source), line_no, text[:160]))


def _unescape(value: str | None) -> str:
    if not value:
        return ""
    if "\\" not in value:
        return value
    value = re.sub(r'\\x([0-9A-Fa-f]{2})', lambda m: chr(int(m.group(1), 16)), value)
    return value.replace('\\"', '"').replace("\\\\", "\\")


def parse_access_time(text: str) -> datetime | None:
    m = TIME_RE.match(text)
    if not m:
        return None
    day, mon, year, hh, mm, ss, sign, oh, om = m.groups()
    month = MONTHS.get(mon)
    if month is None:
        return None
    offset = timedelta(hours=int(oh), minutes=int(om))
    if sign == "-":
        offset = -offset
    if not MIN_YEAR <= int(year) <= MAX_YEAR:
        return None
    try:
        return datetime(int(year), month, int(day), int(hh), int(mm), int(ss), tzinfo=timezone(offset))
    except ValueError:
        return None


def parse_access_line(line: str, source: str = "") -> AccessEntry | None:
    """Parse one "combined" (or "common") log line. Returns None for malformed lines."""
    m = COMBINED_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    t = parse_access_time(m.group("time"))
    if t is None:
        return None
    status = int(m.group("status"))
    if not 100 <= status <= 599:
        return None
    request = _unescape(m.group("request"))
    parts = request.split(" ")
    if len(parts) == 3 and parts[0].isalpha() and parts[0].isupper():
        method, target, protocol = parts
    elif len(parts) == 2 and parts[0].isalpha() and parts[0].isupper():
        method, target, protocol = parts[0], parts[1], None  # HTTP/0.9 style
    else:
        # garbage such as a TLS handshake sent to a plain-HTTP port; still a real request
        method, target, protocol = None, request, None
    size = m.group("size")
    return AccessEntry(
        ip=m.group("ip"),
        time=t,
        method=method,
        target=target,
        path=target.split("?", 1)[0],
        protocol=protocol,
        status=status,
        size=0 if size == "-" else int(size),
        referer=_unescape(m.group("referer")),
        ua=_unescape(m.group("ua")),
        source=os.path.basename(source),
    )


def expand_paths(patterns: Iterable[str]) -> list[str]:
    """Expand globs ourselves: cmd.exe and PowerShell do not expand `access.log*`.

    A pattern that matches nothing stays in the list, so that the caller reports it
    instead of quietly analyzing zero files.
    """
    out: list[str] = []
    for p in patterns:
        # a real file wins over a pattern: "logs [old]/access.log" is a name, not a glob
        if any(ch in p for ch in "*?[") and not os.path.exists(p):
            out.extend(sorted(m for m in glob.glob(p) if os.path.isfile(m)) or [p])
        else:
            out.append(p)
    seen: set[str] = set()
    return [p for p in out if not (p in seen or seen.add(p))]


def open_log(path: str) -> io.TextIOBase:
    """Open plain or gzip-compressed logs (detected by magic bytes, not by extension)."""
    with open(path, "rb") as fh:
        magic = fh.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8-sig", errors="replace", newline="")
    # a file saved by Notepad or by `>` in Windows PowerShell starts with a byte order mark
    encoding = "utf-16" if magic in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return open(path, "r", encoding=encoding, errors="replace", newline="")


def iter_lines(path: str, stats: ParseStats | None = None) -> Iterator[tuple[int, str]]:
    no = 0
    try:
        with open_log(path) as fh:
            for no, line in enumerate(fh, start=1):
                yield no, line
    except (EOFError, zlib.error, gzip.BadGzipFile):
        # a .gz that was cut off mid-copy or is damaged: keep what was read and say so
        if stats is None:
            raise
        stats.damaged.append((os.path.basename(path), no))


def read_access_logs(paths: Iterable[str]) -> tuple[list[AccessEntry], ParseStats]:
    stats = ParseStats()
    entries: list[AccessEntry] = []
    for path in paths:
        stats.files.append(path)
        for no, line in iter_lines(path, stats):
            if not line.strip():
                continue
            stats.lines += 1
            entry = parse_access_line(line, path)
            if entry is None:
                stats.bad(path, no, line.rstrip("\r\n"))
            else:
                stats.parsed += 1
                entries.append(entry)
    entries.sort(key=lambda e: e.time)
    return entries, stats


def _syslog_time(mon: str, day: str, hms: str, year: int, tz: timezone) -> datetime | None:
    month = MONTHS.get(mon)
    if month is None:
        return None
    try:
        hh, mm, ss = (int(x) for x in hms.split(":"))
        return datetime(year, month, int(day), hh, mm, ss, tzinfo=tz)
    except ValueError:
        return None


def parse_auth_line(line: str, year: int, tz: timezone, source: str = "") -> list[AuthEvent] | None:
    """Parse one auth.log line.

    Returns a list of SSH events (usually 0 or 1; "message repeated N times"
    expands to N), an empty list for valid syslog lines that are not SSH auth
    events, or None for malformed lines.
    """
    text = line.rstrip("\r\n")
    m = SYSLOG_RE.match(text)
    if m:
        t = _syslog_time(m.group("mon"), m.group("day"), m.group("hms"), year, tz)
    else:
        m = ISO_SYSLOG_RE.match(text)
        if not m:
            return None
        try:
            t = datetime.fromisoformat(m.group("ts").replace("Z", "+00:00"))
        except ValueError:
            return None
        if t.tzinfo is None:
            t = t.replace(tzinfo=tz)
    if t is None or not MIN_YEAR <= t.year <= MAX_YEAR:
        return None
    if not m.group("prog").startswith("sshd"):
        return []
    msg = m.group("msg")
    repeat = 1
    rm = REPEATED_RE.match(msg)
    if rm:
        repeat, msg = int(rm.group("n")), rm.group("msg")
    for regex, kind in ((SSH_FAILED_RE, "failed"), (SSH_INVALID_RE, "invalid_user"), (SSH_ACCEPTED_RE, "accepted")):
        em = regex.match(msg)
        if em:
            gd = em.groupdict()
            ev = AuthEvent(time=t, ip=gd["ip"], kind=kind, user=(gd.get("user") or "")[:64],
                           method=gd.get("method") or "", port=gd.get("port") or "",
                           source=os.path.basename(source))
            return [ev] * repeat if repeat > 1 else [ev]
    return []


def nearest_year(month: int, near: datetime) -> int:
    """The year that puts a syslog month closest to `near` (a January line read next to
    access logs that start on 30 December belongs to the following year)."""
    def gap(y: int) -> float:
        return abs((datetime(y, month, 15, tzinfo=near.tzinfo) - near).total_seconds())
    return min((near.year - 1, near.year, near.year + 1), key=gap)


def read_auth_logs(paths: Iterable[str], year: int | None = None, tz: timezone | None = None,
                   near: datetime | None = None) -> tuple[list[AuthEvent], ParseStats]:
    """Read SSH auth logs. Classic syslog lines carry no year or zone.

    `year` is the year of the first line of each file. Without it the year is chosen so that
    the file starts as close as possible to `near` (the start of the access logs; default: now).
    """
    tz = tz or datetime.now().astimezone().tzinfo  # type: ignore[assignment]
    near = near or datetime.now(tz)
    stats = ParseStats()
    events: list[AuthEvent] = []
    for path in paths:
        stats.files.append(path)
        prev_month = 0
        file_year = year or near.year
        for no, line in iter_lines(path, stats):
            if not line.strip():
                continue
            stats.lines += 1
            mon = MONTHS.get(line[:3], 0)
            if mon and not prev_month and not year:
                file_year = nearest_year(mon, near)
            # a log that runs from December into January crosses a year boundary
            if mon and prev_month == 12 and mon == 1:
                file_year += 1
            if mon:
                prev_month = mon
            parsed = parse_auth_line(line, file_year, tz, path)  # type: ignore[arg-type]
            if parsed is None:
                stats.bad(path, no, line.rstrip("\r\n"))
            elif not parsed:
                stats.ignored += 1
            else:
                stats.parsed += 1
                events.extend(parsed)
    events.sort(key=lambda e: e.time)
    return events, stats
