#!/usr/bin/env python3
"""hdrscan: check the HTTP security headers of sites you own or have written permission to test.

Examples:
  python scan.py https://example.com
  python scan.py https://example.com http://example.com --lang en --fail-under B
"""
from __future__ import annotations

import argparse
import math
import os
import ssl
import sys
from datetime import datetime

import requests

from hdrscan import __version__
from hdrscan.core import scan_url, to_json
from hdrscan.fetch import USER_AGENT, normalize_url
from hdrscan.i18n import T
from hdrscan import render_html, render_terminal

GRADE_ORDER = "ABCDF"


class Parser(argparse.ArgumentParser):
    def error(self, message: str):            # argparse would exit with 2, which here means "--fail-under tripped"
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def seconds(text: str) -> float:
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError("must be a number of seconds greater than 0")
    return value


def header_text(text: str) -> str:
    """An HTTP header can carry only Latin-1 text without line breaks."""
    try:
        text.encode("latin-1")
    except UnicodeEncodeError:
        raise argparse.ArgumentTypeError("only Latin letters, digits and punctuation can be sent") from None
    if not text.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise argparse.ArgumentTypeError("must be one non-empty line")
    return text.strip()


def build_parser() -> argparse.ArgumentParser:
    ap = Parser(
        prog="scan.py",
        description="Check HTTP security headers and grade them A-F. "
                    "Scan only sites you own or have written permission to test.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("urls", nargs="+", help="one or more URLs; without a scheme https:// is assumed")
    ap.add_argument("-o", "--out", default="report", help="output folder")
    ap.add_argument("--html", default="report.html", help="HTML report file name ('' to skip)")
    ap.add_argument("--json", default="report.json", help="JSON file name ('' to skip)")
    ap.add_argument("--timeout", type=seconds, default=10.0, help="seconds per request")
    ap.add_argument("--cacert", help="CA bundle (PEM) to verify certificates against instead of the default one, "
                                     "e.g. the demo server's ca.pem")
    ap.add_argument("--insecure", action="store_true", help="do not verify TLS certificates (not recommended)")
    ap.add_argument("--user-agent", type=header_text, default=USER_AGENT, help="User-Agent header to send")
    ap.add_argument("--lang", default="uk", choices=["uk", "en"], help="language of the output")
    ap.add_argument("--color", default="auto", choices=["auto", "always", "never"], help="colored terminal output")
    ap.add_argument("--fail-under", choices=list(GRADE_ORDER),
                    help="exit with code 2 if any site gets a grade below this one (for CI)")
    ap.add_argument("--demo", action="store_true",
                    help="label the reports as a demo run against the local demo sites (demo_server.py sets it)")
    ap.add_argument("-q", "--quiet", action="store_true", help="no terminal output")
    ap.add_argument("--version", action="version", version=f"hdrscan {__version__}")
    return ap


def shown_command(argv: list[str]) -> str:
    parts = ["python scan.py"]
    for a in argv:
        parts.append(os.path.basename(a) if os.path.isabs(a) else a)
    return " ".join(parts)


def fail(message: str) -> int:
    print(f"hdrscan: {message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    t = T(args.lang)
    try:
        urls = [normalize_url(u) for u in args.urls]
    except ValueError as exc:
        return fail(str(exc))
    verify: bool | str = True
    if args.insecure:
        verify = False
        requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]
    elif args.cacert:
        if not os.path.isfile(args.cacert):
            return fail(f"CA file not found: {args.cacert}")
        try:
            ssl.create_default_context(cafile=args.cacert)
        except (ssl.SSLError, OSError):
            return fail(f"CA file is not a PEM certificate: {args.cacert}")
        verify = args.cacert
    try:
        os.makedirs(args.out, exist_ok=True)
    except OSError as exc:
        return fail(f"cannot create the output folder {args.out}: {exc}")

    session = requests.Session()
    reports = [scan_url(u, timeout=args.timeout, verify=verify, lang=args.lang, session=session,
                        user_agent=args.user_agent) for u in urls]
    now = datetime.now().astimezone()
    command = shown_command(sys.argv[1:] if argv is None else argv)

    outputs, write_failed = [], False
    for label, name, make in (("HTML", args.html, lambda: render_html.render(reports, t, now, command, args.demo)),
                              ("JSON", args.json, lambda: to_json(reports, t, now, args.demo))):
        if not name:
            continue
        path = os.path.join(args.out, name)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(make())
        except OSError as exc:
            fail(f"cannot write {path}: {exc}")
            write_failed = True
            continue
        outputs.append((label, path))

    if not args.quiet:
        text = render_terminal.render(reports, outputs, t, render_terminal.use_color(args.color), demo=args.demo)
        try:
            sys.stdout.write(text + "\n")
        except UnicodeEncodeError:
            sys.stdout.buffer.write((text + "\n").encode("utf-8", "replace"))

    if write_failed:
        return 1
    if any(not r.ok for r in reports):
        return 3
    if args.fail_under and any(GRADE_ORDER.index(r.grade) > GRADE_ORDER.index(args.fail_under) for r in reports):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
