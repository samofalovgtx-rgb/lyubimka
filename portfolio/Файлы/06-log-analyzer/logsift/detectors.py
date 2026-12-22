"""Incident detectors. Each one is a pure function over parsed entries.

Thresholds are deliberately simple and configurable: the goal is a short list
of IPs worth a human look, not an automatic verdict.
"""
from __future__ import annotations

import bisect
import ipaddress
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable, Sequence

from .parser import AccessEntry, AuthEvent

SEVERITIES = ("low", "medium", "high", "critical")
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}

# Paths that ordinary visitors almost never request. A 404 on them means probing.
SENSITIVE_PATHS = (
    "/.env", "/.git", "/.svn", "/.hg", "/.aws", "/.ssh", "/.ds_store", "/.htaccess", "/.htpasswd",
    "/wp-login.php", "/wp-admin", "/wp-config", "/xmlrpc.php", "/wp-content/debug.log",
    "/phpmyadmin", "/pma", "/myadmin", "/adminer", "/admin", "/administrator", "/manager/html",
    "/config.php", "/config.json", "/config.yml", "/configuration.php", "/settings.py",
    "/backup", "/db.sql", "/dump.sql", "/database.sql", "/.bash_history",
    "/server-status", "/server-info", "/phpinfo", "/info.php", "/test.php", "/shell", "/cgi-bin",
    "/vendor/phpunit", "/actuator", "/console", "/solr", "/jenkins", "/telescope", "/_profiler",
    "/boaform", "/hnap1", "/owa", "/autodiscover", "/remote/login", "/.vscode", "/.idea",
)
# Of those, paths whose successful (2xx) response would itself be a leak.
EXPOSURE_PATHS = (
    "/.env", "/.git", "/.svn", "/.aws", "/.ssh", "/.htpasswd", "/.bash_history", "/.ds_store",
    "/wp-config", "/db.sql", "/dump.sql", "/database.sql", "/backup", "/phpinfo", "/info.php",
    "/server-status", "/wp-content/debug.log", "/config.json", "/config.yml",
)
SENSITIVE_SUFFIXES = (".sql", ".sql.gz", ".bak", ".old", ".swp", ".tar.gz", ".zip", ".7z", ".rar")

LOGIN_PATHS = (
    "/wp-login.php", "/xmlrpc.php", "/login", "/signin", "/sign-in", "/user/login", "/users/sign_in",
    "/admin/login", "/administrator/index.php", "/api/login", "/api/auth", "/auth/login", "/account/login",
)

SCANNER_UAS = (
    "sqlmap", "nikto", "nmap", "masscan", "zgrab", "nuclei", "wpscan", "dirbuster", "dirb/", "gobuster",
    "ffuf", "feroxbuster", "wfuzz", "acunetix", "nessus", "openvas", "w3af", "arachni", "netsparker",
    "jaeles", "whatweb", "joomscan", "commix", "xsstrike", "hydra", "censysinspect", "l9explore",
    "zmeu", "morfeus", "fuzz faster", "httpx - open-source",
)


@dataclass
class Thresholds:
    ssh_threshold: int = 10           # failed SSH logins ...
    ssh_window: int = 600             # ... within this many seconds
    login_threshold: int = 20         # POSTs to login URLs answered 401/403 ...
    login_window: int = 300           # ... within this many seconds
    scan_threshold: int = 8           # 404s to sensitive paths from one IP
    spike_factor: float = 4.0         # a minute is a spike at factor x baseline ...
    spike_min: int = 120              # ... and at least this many requests
    spike_baseline: int = 60          # baseline = median of the previous N minutes
    spike_share: float = 0.25         # flag IPs that sent at least this share of a spike
    spike_sustain: int = 3            # a shorter burst is "medium" at most (one visitor on a heavy page)


@dataclass
class Incident:
    kind: str                         # ssh_bruteforce | http_bruteforce | path_scan | spike | scanner_ua
    severity: str
    ips: list[str]
    start: datetime
    end: datetime
    count: int                        # the headline number (attempts, 404s, requests...)
    details: dict = field(default_factory=dict)
    evidence: list[str] = field(default_factory=list)

    @property
    def rank(self) -> int:
        return SEV_RANK[self.severity]


class Allowlist:
    def __init__(self, items: Iterable[str] = ()):
        self.nets = []
        for item in items:
            item = item.strip()
            if item:
                self.nets.append(ipaddress.ip_network(item, strict=False))

    def __contains__(self, ip: str) -> bool:
        if not self.nets:
            return False
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        addr = getattr(addr, "ipv4_mapped", None) or addr  # ::ffff:10.0.0.5 is 10.0.0.5
        return any(addr.version == n.version and addr in n for n in self.nets)


# Reserved for documentation (RFC 5737, RFC 3849): never routed, so a log made only of them is sample data.
DOC_RANGES = Allowlist(["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"])
# Loopback, private and link-local ranges. If one of them looks like an attacker, the real client is hidden
# behind your own proxy, VPN or load balancer: blocking it would cut off the site itself.
INTERNAL_RANGES = Allowlist([
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "224.0.0.0/3", "::/127", "fc00::/7", "fe80::/10", "ff00::/8"])


def is_sample_data(entries: Sequence[AccessEntry], auth: Sequence[AuthEvent] = ()) -> bool:
    ips = {e.ip for e in entries} | {e.ip for e in auth}
    return bool(ips) and all(ip in DOC_RANGES for ip in ips)


def _match_any(path: str, prefixes: Sequence[str]) -> bool:
    p = path.lower()
    return any(p == pre or p.startswith(pre) for pre in prefixes)


def _under(p: str, pre: str) -> bool:
    """Prefix match that stops at a word boundary: /admin covers /admin/, /admin.php and /admin2,
    but not /administration-fees; /backup covers /backup-2024.zip, but not /backup-power-banks.
    Dot paths (/.env, /.git) cover any continuation."""
    if not p.startswith(pre):
        return False
    return pre.startswith("/.") or not p[len(pre):].lstrip("-_")[:1].isalpha()


def _match_word(path: str, prefixes: Sequence[str]) -> bool:
    p = path.lower()
    return any(_under(p, pre) for pre in prefixes)


def _priority(path: str) -> int:
    p = path.lower()
    for i, pre in enumerate(SENSITIVE_PATHS):
        if _under(p, pre):
            return i
    return len(SENSITIVE_PATHS)


def _variant(path: str) -> bool:
    return path != path.lower() or path.endswith("~")


def is_sensitive(path: str, extra: Sequence[str] = ()) -> bool:
    p = path.lower()
    return _match_word(p, SENSITIVE_PATHS) or _match_word(p, extra) or p.endswith(SENSITIVE_SUFFIXES)


def _peak_window(times: Sequence[datetime], window: int) -> tuple[int, datetime, datetime]:
    """Largest number of events inside any `window`-second span (two pointers)."""
    best, best_i, best_j = 0, 0, 0
    span = timedelta(seconds=window)
    i = 0
    for j, t in enumerate(times):
        while t - times[i] > span:
            i += 1
        if j - i + 1 > best:
            best, best_i, best_j = j - i + 1, i, j
    return best, times[best_i], times[best_j]


def detect_ssh_bruteforce(events: Sequence[AuthEvent], th: Thresholds,
                          allow: Allowlist | None = None) -> list[Incident]:
    allow = allow or Allowlist()
    # A key the server does not know is not a guessed password: an agent that holds several keys
    # writes "Failed publickey" on every ordinary login (git hosts are full of such lines).
    def guess(e: AuthEvent) -> bool:
        return e.kind == "failed" and e.method != "publickey"

    # An "Invalid user" line and the "Failed password for invalid user" line that follows it
    # describe the same attempt. Count Failed lines, plus Invalid-user connections without one.
    failed_conns = {(e.ip, e.port) for e in events if guess(e)}
    per_ip: dict[str, list[AuthEvent]] = defaultdict(list)
    accepted: dict[str, list[AuthEvent]] = defaultdict(list)
    for e in events:
        if e.ip in allow:
            continue
        if guess(e) or (e.kind == "invalid_user" and (e.ip, e.port) not in failed_conns):
            per_ip[e.ip].append(e)
        elif e.kind == "accepted":
            accepted[e.ip].append(e)
    out = []
    for ip, evs in per_ip.items():
        times = [e.time for e in evs]
        peak, w_start, w_end = _peak_window(times, th.ssh_window)
        if peak < th.ssh_threshold:
            continue
        users = Counter(e.user for e in evs)
        success = [a for a in accepted.get(ip, []) if a.time >= times[0]]
        severity = "critical" if success else "high"
        out.append(Incident(
            kind="ssh_bruteforce", severity=severity, ips=[ip], start=times[0], end=times[-1], count=len(evs),
            details={"peak": peak, "window_start": w_start, "window_end": w_end, "window": th.ssh_window,
                     "users": users.most_common(6), "distinct_users": len(users),
                     "success": [(a.time, a.user) for a in success[:3]]},
            evidence=[f"{u} ×{n}" for u, n in users.most_common(6)],
        ))
    return out


def detect_http_bruteforce(entries: Sequence[AccessEntry], th: Thresholds, allow: Allowlist | None = None,
                           login_paths: Sequence[str] = LOGIN_PATHS) -> list[Incident]:
    allow = allow or Allowlist()
    per_ip: dict[str, list[AccessEntry]] = defaultdict(list)
    for e in entries:
        if e.method == "POST" and e.status in (401, 403) and _match_any(e.path, login_paths) and e.ip not in allow:
            per_ip[e.ip].append(e)
    out = []
    for ip, evs in per_ip.items():
        times = [e.time for e in evs]
        peak, w_start, w_end = _peak_window(times, th.login_window)
        if peak < th.login_threshold:
            continue
        paths = Counter(e.path for e in evs)
        out.append(Incident(
            kind="http_bruteforce", severity="high", ips=[ip], start=times[0], end=times[-1], count=len(evs),
            details={"peak": peak, "window_start": w_start, "window_end": w_end, "window": th.login_window,
                     "paths": paths.most_common(5)},
            evidence=[f"POST {p} ×{n}" for p, n in paths.most_common(3)],
        ))
    return out


def detect_path_scans(entries: Sequence[AccessEntry], th: Thresholds, allow: Allowlist | None = None,
                      extra_paths: Sequence[str] = ()) -> list[Incident]:
    allow = allow or Allowlist()
    hits: dict[str, list[AccessEntry]] = defaultdict(list)
    exposed: dict[str, list[AccessEntry]] = defaultdict(list)
    for e in entries:
        if e.ip in allow or not is_sensitive(e.path, extra_paths):
            continue
        if e.status == 404:
            hits[e.ip].append(e)
        elif 200 <= e.status < 300 and (_match_word(e.path, EXPOSURE_PATHS) or e.path.lower().endswith(SENSITIVE_SUFFIXES)):
            exposed[e.ip].append(e)
    out = []
    for ip, evs in hits.items():
        if len(evs) < th.scan_threshold:
            continue
        paths = Counter(e.path for e in evs)
        # most requested first; on a tie, the paths that matter most (/.env, /.git ...) first
        # most sensitive first; plain spellings before scanner variants (/.ENV, /.env~)
        top_paths = sorted(paths.items(), key=lambda kv: (_priority(kv[0]), _variant(kv[0]), -kv[1], kv[0]))
        leaks = sorted({e.path for e in exposed.get(ip, [])})
        severity = "critical" if leaks else ("high" if len(evs) >= th.scan_threshold * 6 else "medium")
        uas = Counter(e.ua for e in evs)
        out.append(Incident(
            kind="path_scan", severity=severity, ips=[ip], start=evs[0].time, end=evs[-1].time, count=len(evs),
            details={"distinct_paths": len(paths), "top_paths": top_paths[:8], "exposed": leaks,
                     "ua": uas.most_common(1)[0][0] if uas else ""},
            evidence=[p for p, _ in top_paths[:8]],
        ))
    return out


def detect_scanner_uas(entries: Sequence[AccessEntry], allow: Allowlist | None = None,
                       extra: Sequence[str] = ()) -> list[Incident]:
    allow = allow or Allowlist()
    needles = [s.lower() for s in (*SCANNER_UAS, *extra) if s]
    groups: dict[str, list[AccessEntry]] = defaultdict(list)
    for e in entries:
        if not e.ua or e.ip in allow:
            continue
        ua = e.ua.lower()
        for n in needles:
            if n in ua:
                groups[n].append(e)
                break
    out = []
    for needle, evs in groups.items():
        ips = Counter(e.ip for e in evs)
        out.append(Incident(
            kind="scanner_ua", severity="medium", ips=[ip for ip, _ in ips.most_common()],
            start=evs[0].time, end=evs[-1].time, count=len(evs),
            details={"needle": needle, "ua": Counter(e.ua for e in evs).most_common(1)[0][0],
                     "per_ip": ips.most_common(10)},
            evidence=[Counter(e.ua for e in evs).most_common(1)[0][0]],
        ))
    return out


def per_minute(entries: Sequence[AccessEntry]) -> tuple[datetime | None, list[int]]:
    """Requests per minute from the first to the last minute, zero-filled."""
    if not entries:
        return None, []
    start = entries[0].time.replace(second=0, microsecond=0)
    end = entries[-1].time.replace(second=0, microsecond=0)
    n = int((end - start).total_seconds() // 60) + 1
    counts = [0] * n
    for e in entries:
        counts[int((e.time - start).total_seconds() // 60)] += 1
    return start, counts


def rolling_baseline(counts: Sequence[int], window: int) -> list[float]:
    """Median of the previous `window` minutes (global median until enough history)."""
    if not counts:
        return []
    global_median = statistics.median(counts)
    out: list[float] = []
    win: list[int] = []
    for i, c in enumerate(counts):
        if len(win) >= max(10, window // 2):
            mid = len(win) // 2
            out.append(float(win[mid]) if len(win) % 2 else (win[mid - 1] + win[mid]) / 2)
        else:
            out.append(float(global_median))
        bisect.insort(win, c)
        if i >= window:
            old = counts[i - window]
            del win[bisect.bisect_left(win, old)]
    return out


def detect_spikes(entries: Sequence[AccessEntry], th: Thresholds, allow: Allowlist | None = None) -> list[Incident]:
    allow = allow or Allowlist()
    start, counts = per_minute(entries)
    if start is None:
        return []
    base = rolling_baseline(counts, th.spike_baseline)
    flagged = [i for i, c in enumerate(counts) if c >= th.spike_min and c >= th.spike_factor * max(base[i], 1.0)]
    # merge runs of spike minutes (a one-minute dip does not end a spike)
    runs: list[list[int]] = []
    for i in flagged:
        if runs and i - runs[-1][-1] <= 2:
            runs[-1].append(i)
        else:
            runs.append([i])
    out = []
    for run in runs:
        a, b = run[0], run[-1]
        t0, t1 = start + timedelta(minutes=a), start + timedelta(minutes=b + 1)
        window = [e for e in entries if t0 <= e.time < t1]
        total = len(window)
        peak_i = max(range(a, b + 1), key=lambda k: counts[k])
        baseline = base[a]
        ips = Counter(e.ip for e in window)
        contributors = [(ip, n, n / total) for ip, n in ips.most_common(6)]
        flagged_ips = [ip for ip, n, share in contributors if share >= th.spike_share and ip not in allow]
        ratio = counts[peak_i] / max(baseline, 1.0)
        sustained = b - a + 1 >= th.spike_sustain
        out.append(Incident(
            kind="spike", severity="high" if sustained and ratio >= th.spike_factor * 4 else "medium",
            ips=flagged_ips, start=t0, end=t1, count=total,
            details={"peak": counts[peak_i], "peak_at": start + timedelta(minutes=peak_i), "baseline": baseline,
                     "ratio": ratio, "minutes": b - a + 1, "contributors": contributors,
                     "paths": Counter(e.path for e in window).most_common(5),
                     "series_start": start + timedelta(minutes=max(0, a - 45)),
                     "series": counts[max(0, a - 45): min(len(counts), b + 46)],
                     "series_base": base[max(0, a - 45): min(len(counts), b + 46)]},
            evidence=[f"{ip} {share:.0%}" for ip, _, share in contributors[:3]],
        ))
    return out


def run_all(entries: Sequence[AccessEntry], auth: Sequence[AuthEvent], th: Thresholds,
            allow: Allowlist | None = None, extra_paths: Sequence[str] = (),
            extra_uas: Sequence[str] = ()) -> list[Incident]:
    incidents = [
        *detect_ssh_bruteforce(auth, th, allow),
        *detect_http_bruteforce(entries, th, allow),
        *detect_path_scans(entries, th, allow, extra_paths),
        *detect_scanner_uas(entries, allow, extra_uas),
        *detect_spikes(entries, th, allow),
    ]
    incidents.sort(key=lambda i: (-i.rank, i.start))
    return incidents


@dataclass
class FlaggedIP:
    ip: str
    severity: str
    reasons: list[str]
    requests: int = 0
    ssh_failures: int = 0
    sensitive_404: int = 0
    login_failures: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None


def flag_ips(incidents: Sequence[Incident], entries: Sequence[AccessEntry], auth: Sequence[AuthEvent]) -> list[FlaggedIP]:
    flags: dict[str, FlaggedIP] = {}
    for inc in incidents:
        for ip in inc.ips:
            f = flags.get(ip)
            if f is None:
                f = flags[ip] = FlaggedIP(ip=ip, severity=inc.severity, reasons=[])
            if SEV_RANK[inc.severity] > SEV_RANK[f.severity]:
                f.severity = inc.severity
            if inc.kind not in f.reasons:
                f.reasons.append(inc.kind)
            if inc.kind == "ssh_bruteforce":
                f.ssh_failures += inc.count
            elif inc.kind == "path_scan":
                f.sensitive_404 += inc.count
            elif inc.kind == "http_bruteforce":
                f.login_failures += inc.count
    for e in entries:
        f = flags.get(e.ip)
        if f:
            f.requests += 1
            f.first_seen = e.time if f.first_seen is None or e.time < f.first_seen else f.first_seen
            f.last_seen = e.time if f.last_seen is None or e.time > f.last_seen else f.last_seen
    for a in auth:
        f = flags.get(a.ip)
        if f:
            f.first_seen = a.time if f.first_seen is None or a.time < f.first_seen else f.first_seen
            f.last_seen = a.time if f.last_seen is None or a.time > f.last_seen else f.last_seen
    return sorted(flags.values(), key=lambda f: (-SEV_RANK[f.severity], -(f.ssh_failures + f.sensitive_404 + f.requests)))
