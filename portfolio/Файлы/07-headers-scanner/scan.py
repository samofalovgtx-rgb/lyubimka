#!/usr/bin/env python3
"""hdrscan: check the HTTP security headers of sites you own or have written permission to test.

Examples:
  python scan.py https://example.com
  python scan.py http://localhost:8080/ http://localhost:8081/ --cacert %TEMP%\\hdrscan-demo\\ca.pem
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

import requests

from hdrscan import __version__
from hdrscan.core import scan_url, to_json
from hdrscan.fetch import USER_AGENT, normalize_url
from hdrscan.i18n import T
from hdrscan import render_html, render_terminal

GRADE_ORDER = "ABCDF"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="scan.py",
        description="Check HTTP security headers and grade them A-F. "
                    "Scan only sites you own or have written permission to test.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("urls", nargs="+", help="one or more URLs; without a scheme https:// is assumed")
    ap.add_argument("-o", "--out", default="report", help="output folder")
    ap.add_argument("--html", default="report.html", help="HTML report file name ('' to skip)")
    ap.add_argument("--json", default="report.json", help="JSON file name ('' to skip)")
    ap.add_argument("--timeout", type=float, default=10.0, help="seconds per request")
    ap.add_argument("--cacert", help="CA bundle (PEM) to verify certificates against instead of the default one, "
                                     "e.g. the demo server's ca.pem")
    ap.add_argument("--insecure", action="store_true", help="do not verify TLS certificates (not recommended)")
    ap.add_argument("--user-agent", default=USER_AGENT, help="User-Agent header to send")
    ap.add_argument("--lang", default="uk", choices=["uk", "en"], help="language of the output")
    ap.add_argument("--color", default="auto", choices=["auto", "always", "never"], help="colored terminal output")
    ap.add_argument("--fail-under", choices=list(GRADE_ORDER),
                    help="exit with code 2 if any site gets a grade below this one (for CI)")
    ap.add_argument("-q", "--quiet", action="store_true", help="no terminal output")
    ap.add_argument("--version", action="version", version=f"hdrscan {__version__}")
    return ap


def shown_command(argv: list[str]) -> str:
    parts = ["python scan.py"]
    for a in argv:
        parts.append(os.path.basename(a) if os.path.isabs(a) else a)
    return " ".join(parts)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    t = T(args.lang)
    try:
        urls = [normalize_url(u) for u in args.urls]
    except ValueError as exc:
        print(f"hdrscan: {exc}", file=sys.stderr)
        return 1
    verify: bool | str = True
    if args.insecure:
        verify = False
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
    elif args.cacert:
        if not os.path.isfile(args.cacert):
            print(f"hdrscan: CA file not found: {args.cacert}", file=sys.stderr)
            return 1
        verify = args.cacert

    session = requests.Session()
    reports = [scan_url(u, timeout=args.timeout, verify=verify, lang=args.lang, session=session,
                        user_agent=args.user_agent) for u in urls]
    now = datetime.now().astimezone()

    os.makedirs(args.out, exist_ok=True)
    outputs = []
    if args.html:
        path = os.path.join(args.out, args.html)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(render_html.render(reports, t, now, shown_command(sys.argv[1:] if argv is None else argv)))
        outputs.append(("HTML", path))
    if args.json:
        path = os.path.join(args.out, args.json)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(to_json(reports, t, now))
        outputs.append(("JSON", path))

    if not args.quiet:
        text = render_terminal.render(reports, outputs, t, render_terminal.use_color(args.color))
        try:
            sys.stdout.write(text + "\n")
        except UnicodeEncodeError:
            sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))

    if any(not r.ok for r in reports):
        return 3
    if args.fail_under and any(GRADE_ORDER.index(r.grade) > GRADE_ORDER.index(args.fail_under) for r in reports):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
