#!/usr/bin/env python3
"""logsift: analyze nginx/Apache access logs and SSH auth.log for brute force, scanning and spikes.

Examples:
  python analyze.py sample_logs/access.log*  --auth sample_logs/auth.log
  python analyze.py /var/log/nginx/access.log* --auth /var/log/auth.log --blocklist --out report
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit

from logsift import __version__
from logsift import detectors, export, render_html, render_terminal, stats as stats_mod
from logsift.i18n import T
from logsift.parser import expand_paths, read_access_logs, read_auth_logs


def read_list(path: str | None) -> list[str]:
    if not path:
        return []
    with open(path, encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip() and not line.startswith("#")]


SEARCH_HOSTS = ("google.", "bing.", "facebook.", "instagram.", "yandex.", "duckduckgo.", "t.co", "youtube.")


def guess_site(entries) -> str:
    """The host that most internal referers point to is almost always the site itself."""
    hosts = Counter()
    for e in entries:
        if e.referer.startswith(("http://", "https://")):
            host = urlsplit(e.referer).hostname or ""
            if host and not any(s in host for s in SEARCH_HOSTS):
                hosts[host] += 1
    if hosts:
        host, n = hosts.most_common(1)[0]
        if n >= max(20, len(entries) * 0.05):
            return host
    return ""


def shown_command(argv: list[str]) -> str:
    """The command line for the report header, without absolute paths of the user's machine."""
    parts = ["python analyze.py"]
    for a in argv:
        parts.append(os.path.basename(a) if os.path.isabs(a) else a)
    return " ".join(parts)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="analyze.py",
        description="Analyze web server access logs (combined format, plain or .gz) and SSH auth.log. "
                    "Defensive use only: your own servers.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("logs", nargs="+", help="access log files or globs (access.log*, *.gz)")
    ap.add_argument("--auth", action="append", default=[], metavar="FILE", help="SSH auth.log (can repeat)")
    ap.add_argument("-o", "--out", default="report", help="output folder")
    ap.add_argument("--html", default="report.html", help="HTML report file name inside --out ('' to skip)")
    ap.add_argument("--csv", default="flagged_ips.csv", help="CSV of flagged IPs inside --out ('' to skip)")
    ap.add_argument("--json", default="", help="also write a JSON summary with this file name")
    ap.add_argument("--blocklist", action="store_true", help="write blocklist-nginx.conf and blocklist-ipset.txt")
    ap.add_argument("--block-min", default="high", choices=detectors.SEVERITIES,
                    help="lowest severity that goes into the blocklist")
    ap.add_argument("--allow", action="append", default=[], metavar="IP/CIDR",
                    help="never flag these addresses (your office, monitoring); can repeat")
    ap.add_argument("--allow-file", help="file with one IP/CIDR per line to never flag")
    ap.add_argument("--site", default="", help="site name shown in the report (default: guessed from referers)")
    ap.add_argument("--sensitive-paths", help="file with extra sensitive path prefixes, one per line")
    ap.add_argument("--scanner-ua", help="file with extra scanner User-Agent substrings, one per line")
    th = ap.add_argument_group("thresholds")
    d = detectors.Thresholds()
    th.add_argument("--ssh-threshold", type=int, default=d.ssh_threshold, help="failed SSH logins per IP")
    th.add_argument("--ssh-window", type=int, default=d.ssh_window // 60, help="... within N minutes")
    th.add_argument("--login-threshold", type=int, default=d.login_threshold, help="POST to login URLs with 401/403")
    th.add_argument("--login-window", type=int, default=d.login_window // 60, help="... within N minutes")
    th.add_argument("--scan-threshold", type=int, default=d.scan_threshold, help="404s on sensitive paths per IP")
    th.add_argument("--spike-factor", type=float, default=d.spike_factor, help="spike = N x baseline")
    th.add_argument("--spike-min", type=int, default=d.spike_min, help="and at least N requests per minute")
    th.add_argument("--spike-baseline", type=int, default=d.spike_baseline, help="baseline = median of previous N minutes")
    ap.add_argument("--year", type=int, help="year for auth.log lines without a year (default: from access logs)")
    ap.add_argument("--top", type=int, default=10, help="rows in top lists")
    ap.add_argument("--lang", default="uk", choices=["uk", "en"], help="language of the output")
    ap.add_argument("--color", default="auto", choices=["auto", "always", "never"], help="colored terminal output")
    ap.add_argument("--fail-on", choices=detectors.SEVERITIES,
                    help="exit with code 2 if an incident of this severity or higher is found (for cron/CI)")
    ap.add_argument("-q", "--quiet", action="store_true", help="no terminal summary")
    ap.add_argument("--version", action="version", version=f"logsift {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    t = T(args.lang)
    log_files = expand_paths(args.logs)
    auth_files = expand_paths(args.auth)
    missing = [p for p in log_files + auth_files if not os.path.isfile(p)]
    if missing:
        print(f"logsift: file not found: {', '.join(missing)}", file=sys.stderr)
        return 1

    entries, pstats = read_access_logs(log_files)
    tz, year = None, args.year
    if entries:
        tz = Counter(e.time.utcoffset() for e in entries[:2000]).most_common(1)[0][0]
        tz = timezone(tz) if tz is not None else None
        year = year or entries[0].time.year
    events, astats = read_auth_logs(auth_files, year=year, tz=tz) if auth_files else ([], None)

    th = detectors.Thresholds(
        ssh_threshold=args.ssh_threshold, ssh_window=args.ssh_window * 60,
        login_threshold=args.login_threshold, login_window=args.login_window * 60,
        scan_threshold=args.scan_threshold, spike_factor=args.spike_factor, spike_min=args.spike_min,
        spike_baseline=args.spike_baseline)
    allow = detectors.Allowlist([*args.allow, *read_list(args.allow_file)])
    incidents = detectors.run_all(entries, events, th, allow, read_list(args.sensitive_paths), read_list(args.scanner_ua))
    flagged = detectors.flag_ips(incidents, entries, events)
    traffic = stats_mod.compute(entries, top=args.top)
    now = datetime.now().astimezone()

    os.makedirs(args.out, exist_ok=True)
    outputs: list[tuple[str, str]] = []
    if args.html:
        path = os.path.join(args.out, args.html)
        html = render_html.render(traffic, pstats, astats, incidents, flagged, th, t, now,
                                  block=export.select_for_block(flagged, args.block_min), block_min=args.block_min,
                                  site=args.site or guess_site(entries),
                                  command=shown_command(sys.argv[1:] if argv is None else argv))
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        outputs.append(("HTML", path))
    if args.csv:
        path = os.path.join(args.out, args.csv)
        export.write_csv(path, flagged)
        outputs.append(("CSV", path))
    if args.blocklist:
        chosen = export.select_for_block(flagged, args.block_min)
        p1 = os.path.join(args.out, "blocklist-nginx.conf")
        p2 = os.path.join(args.out, "blocklist-ipset.txt")
        with open(p1, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(export.nginx_blocklist(chosen, now))
        with open(p2, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(export.ipset_blocklist(chosen, now))
        outputs += [("nginx deny", p1), ("ipset", p2)]
    if args.json:
        path = os.path.join(args.out, args.json)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(export.to_json(traffic, incidents, flagged))
        outputs.append(("JSON", path))

    if not args.quiet:
        color = render_terminal.use_color(args.color)
        text = render_terminal.render(traffic, pstats, astats, incidents, flagged, outputs, t, color)
        try:
            sys.stdout.write(text + "\n")
        except UnicodeEncodeError:  # old Windows code pages
            sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))

    if args.fail_on and any(i.rank >= detectors.SEV_RANK[args.fail_on] for i in incidents):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
