from datetime import datetime, timedelta, timezone

from logsift import detectors as d
from logsift.parser import AccessEntry, AuthEvent

TZ = timezone(timedelta(hours=2))
T0 = datetime(2026, 12, 15, 3, 0, 0, tzinfo=TZ)


def req(ip, sec, path="/", status=200, method="GET", ua="Mozilla/5.0", size=1000):
    return AccessEntry(ip=ip, time=T0 + timedelta(seconds=sec), method=method, target=path, path=path.split("?")[0],
                       protocol="HTTP/1.1", status=status, size=size, referer="-", ua=ua, source="t")


def auth(ip, sec, kind="failed", user="root", port=None, method="password"):
    return AuthEvent(time=T0 + timedelta(seconds=sec), ip=ip, kind=kind, user=user, method=method,
                     port=str(port if port is not None else 40000 + sec), source="t")


TH = d.Thresholds(ssh_threshold=10, ssh_window=600, login_threshold=20, login_window=300, scan_threshold=8,
                  spike_factor=4, spike_min=100, spike_baseline=60)


# ---------- SSH brute force ----------
def test_ssh_bruteforce_detected_with_peak_window():
    events = [auth("203.0.113.66", i * 20, user=["root", "admin", "test"][i % 3]) for i in range(30)]
    [inc] = d.detect_ssh_bruteforce(events, TH)
    assert inc.kind == "ssh_bruteforce" and inc.severity == "high" and inc.ips == ["203.0.113.66"]
    assert inc.count == 30
    assert inc.details["peak"] == 30  # 30 attempts in 580 s fit into one 10-minute window
    assert dict(inc.details["users"])["root"] == 10


def test_ssh_below_threshold_or_spread_out_is_ignored():
    few = [auth("192.0.2.5", i * 10) for i in range(9)]
    slow = [auth("192.0.2.6", i * 120) for i in range(30)]  # 30 tries, but only 5-6 per 10 minutes
    assert d.detect_ssh_bruteforce(few + slow, TH) == []


def test_invalid_user_and_failed_line_count_once():
    events = []
    for i in range(6):
        events += [auth("192.0.2.7", i, kind="invalid_user", user="oracle", port=5000 + i),
                   auth("192.0.2.7", i, kind="failed", user="oracle", port=5000 + i)]
    events += [auth("192.0.2.7", 10 + i, kind="invalid_user", user="pi", port=6000 + i) for i in range(4)]
    [inc] = d.detect_ssh_bruteforce(events, TH)
    assert inc.count == 10  # 6 failed + 4 invalid-user connections without a Failed line


def test_success_after_bruteforce_is_critical():
    events = [auth("203.0.113.66", i) for i in range(12)] + [auth("203.0.113.66", 60, kind="accepted", user="deploy")]
    [inc] = d.detect_ssh_bruteforce(events, TH)
    assert inc.severity == "critical" and inc.details["success"][0][1] == "deploy"


def test_failed_publickey_is_not_password_guessing():
    # a git host: every developer's agent offers a wrong key first, then logs in
    events = []
    for i in range(40):
        events += [auth("198.51.100.10", i * 10, user="git", method="publickey", port=5000 + i),
                   auth("198.51.100.10", i * 10, kind="accepted", user="git", method="publickey", port=5000 + i)]
    assert d.detect_ssh_bruteforce(events, TH) == []
    # an unknown user is still a guess, whatever the method
    probes = [auth("192.0.2.8", i, kind="invalid_user", user="oracle", port=7000 + i) for i in range(12)]
    probes += [auth("192.0.2.8", i, user="oracle", method="publickey", port=7000 + i) for i in range(12)]
    [inc] = d.detect_ssh_bruteforce(probes, TH)
    assert inc.count == 12


def test_allowlist_cidr_excludes_ip():
    events = [auth("198.51.100.10", i) for i in range(50)]
    assert d.detect_ssh_bruteforce(events, TH, d.Allowlist(["198.51.100.0/24"])) == []
    assert d.detect_ssh_bruteforce(events, TH, d.Allowlist(["2001:db8::/32"])) != []


# ---------- HTTP login brute force ----------
def test_http_login_bruteforce():
    entries = [req("192.0.2.50", i * 5, "/wp-login.php", 403, "POST") for i in range(25)]
    entries += [req("192.0.2.51", i * 5, "/login", 401, "POST") for i in range(5)]       # few failures: fine
    entries += [req("192.0.2.52", i * 5, "/login", 302, "POST") for i in range(50)]      # successes: fine
    entries += [req("192.0.2.53", i * 5, "/catalog", 403, "POST") for i in range(50)]    # not a login URL
    [inc] = d.detect_http_bruteforce(entries, TH)
    assert inc.ips == ["192.0.2.50"] and inc.count == 25 and inc.severity == "high"


# ---------- path scanning ----------
def test_path_scan_counts_404_on_sensitive_paths():
    paths = ["/.env", "/.git/config", "/wp-login.php", "/phpmyadmin/", "/admin", "/backup.zip", "/db.sql",
             "/server-status", "/.aws/credentials", "/config.php"]
    entries = [req("192.0.2.147", i, p, 404) for i, p in enumerate(paths)]
    entries += [req("192.0.2.9", i, "/product/old-item", 404) for i in range(50)]   # ordinary 404s: not a scan
    entries += [req("192.0.2.10", i, p, 404) for i, p in enumerate(paths[:3])]      # a few probes: below threshold
    [inc] = d.detect_path_scans(entries, TH)
    assert inc.ips == ["192.0.2.147"] and inc.count == 10 and inc.severity == "medium"
    assert inc.details["distinct_paths"] == 10 and inc.details["exposed"] == []


def test_path_scan_with_exposed_file_is_critical():
    entries = [req("2001:db8:bad:7::17", i, f"/.env.{i}", 404) for i in range(10)]
    entries.append(req("2001:db8:bad:7::17", 20, "/.git/HEAD", 200))
    entries.append(req("2001:db8:bad:7::17", 21, "/admin/", 200))  # a real admin page is not a leak by itself
    [inc] = d.detect_path_scans(entries, TH)
    assert inc.severity == "critical" and inc.details["exposed"] == ["/.git/HEAD"]


def test_sensitive_matching_is_case_insensitive_and_supports_extras():
    assert d.is_sensitive("/PHPMYADMIN/index.php")
    assert d.is_sensitive("/site-backup.tar.gz")
    assert not d.is_sensitive("/catalog/roses")
    assert d.is_sensitive("/internal/metrics", extra=["/internal"])


def test_sensitive_prefix_stops_at_a_word_boundary():
    for path in ("/admin", "/admin/", "/admin.php", "/admin2/", "/backup-2024.zip", "/backup_1.tar", "/phpMyAdmin-5.2.1/",
                 "/.envrc", "/.git-credentials", "/wp-config.php.bak", "/shell.php", "/HNAP1/"):
        assert d.is_sensitive(path), path
    for path in ("/administration-fees/", "/telescope-accessories/mount", "/console-tables", "/backup-power-banks",
                 "/shellfish", "/owasp-top-10", "/admin-news"):
        assert not d.is_sensitive(path), path


def test_crawler_on_removed_pages_is_not_a_scanner():
    paths = ["/telescope-accessories/", "/console-tables/", "/backup-power/", "/administration-fees/", "/shellfish/"]
    entries = [req("192.0.2.80", i, paths[i % 5] + f"item-{i}", 404, ua="Mozilla/5.0 (compatible; Googlebot/2.1)") for i in range(60)]
    assert d.detect_path_scans(entries, TH) == []


# ---------- scanner user agents ----------
def test_scanner_user_agents_grouped_by_tool():
    entries = [req("192.0.2.1", i, ua="sqlmap/1.8#stable (https://sqlmap.org)") for i in range(3)]
    entries += [req("192.0.2.2", i, ua="Mozilla/5.0 Nuclei - Open-source project") for i in range(4)]
    entries += [req("192.0.2.3", i, ua="Mozilla/5.0 (Windows NT 10.0)") for i in range(40)]
    incs = {i.details["needle"]: i for i in d.detect_scanner_uas(entries)}
    assert set(incs) == {"sqlmap", "nuclei"}
    assert incs["nuclei"].count == 4 and incs["nuclei"].ips == ["192.0.2.2"]


# ---------- spikes ----------
def _traffic(per_minute, ip_for=lambda m, k: f"203.0.113.{k % 50 + 1}"):
    out = []
    for m, n in enumerate(per_minute):
        for k in range(n):
            out.append(req(ip_for(m, k), m * 60 + (k * 59) / max(n, 1)))
    return out


def test_spike_detected_against_rolling_baseline():
    minutes = [10] * 120 + [400, 600, 500] + [10] * 30
    bots = lambda m, k: ("198.51.100.23" if k % 2 else "198.51.100.24") if 120 <= m < 123 else f"203.0.113.{k % 50 + 1}"
    [inc] = d.detect_spikes(_traffic(minutes, bots), TH)
    assert inc.kind == "spike" and inc.details["peak"] == 600 and inc.details["minutes"] == 3
    assert inc.details["baseline"] == 10
    assert set(inc.ips) == {"198.51.100.23", "198.51.100.24"}  # each sent ~50% of the spike
    assert inc.start.minute == 0 and inc.start.hour == 5


def test_short_burst_is_medium_and_a_sustained_spike_is_high():
    one = lambda m, k: "198.51.100.77" if m == 90 else f"203.0.113.{k % 50 + 1}"
    [burst] = d.detect_spikes(_traffic([4] * 90 + [150] + [4] * 30, one), TH)     # one visitor opens a page with 150 images
    assert burst.severity == "medium" and burst.ips == ["198.51.100.77"]
    bots = lambda m, k: "198.51.100.23" if 90 <= m < 95 else f"203.0.113.{k % 50 + 1}"
    [flood] = d.detect_spikes(_traffic([4] * 90 + [300] * 5 + [4] * 30, bots), TH)
    assert flood.severity == "high" and flood.details["minutes"] == 5


def test_no_spike_in_steady_or_small_traffic():
    assert d.detect_spikes(_traffic([50] * 200), TH) == []
    assert d.detect_spikes(_traffic([2] * 100 + [60] + [2] * 50), TH) == []  # 30x, but below spike_min


def test_spike_spread_over_many_ips_flags_nobody():
    minutes = [10] * 90 + [500] + [10] * 10
    [inc] = d.detect_spikes(_traffic(minutes, lambda m, k: f"203.0.113.{k % 200 + 1}" if k < 200 else f"192.0.2.{k % 250 + 1}"), TH)
    assert inc.ips == []


def test_rolling_baseline_uses_previous_minutes_only():
    base = d.rolling_baseline([1] * 60 + [100] * 5, 60)
    assert base[60] == 1 and base[64] == 1


# ---------- aggregation ----------
def test_flag_ips_merges_reasons_and_keeps_highest_severity():
    entries = [req("192.0.2.147", i, f"/.env{i}", 404) for i in range(10)] + \
              [req("192.0.2.147", 30 + i, "/", ua="nikto/2.5") for i in range(3)]
    events = [auth("192.0.2.147", i) for i in range(15)]
    incidents = d.run_all(entries, events, TH)
    [f] = d.flag_ips(incidents, entries, events)
    assert f.ip == "192.0.2.147" and f.severity == "high"
    assert set(f.reasons) == {"ssh_bruteforce", "path_scan", "scanner_ua"}
    assert f.requests == 13 and f.ssh_failures == 15 and f.sensitive_404 == 10
    assert incidents[0].rank >= incidents[-1].rank


def test_sample_data_is_recognised_by_documentation_ranges():
    doc = [req("192.0.2.1", 0), req("2001:db8::7", 1)]
    assert d.is_sample_data(doc, [auth("203.0.113.66", 0)])
    assert not d.is_sample_data(doc + [req("10.1.2.3", 2)])     # one address outside the ranges: not a sample
    assert not d.is_sample_data([])
