"""Colored terminal summary."""
from __future__ import annotations

import os
import sys
from typing import Sequence

from . import __version__
from .describe import describe, join, safe
from .detectors import FlaggedIP, Incident
from .i18n import T
from .parser import ParseStats
from .stats import TrafficStats

SEV_ICON = {"critical": "[!!!]", "high": "[!! ]", "medium": "[!  ]", "low": "[ i ]"}


def enable_windows_ansi() -> bool:
    """Turn on ANSI escape processing in the Windows console (Windows 10+)."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def use_color(choice: str, stream=sys.stdout) -> bool:
    if choice == "always":
        return True
    if choice == "never" or os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty() and enable_windows_ansi()


class Painter:
    CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "blue": "34",
             "magenta": "35", "cyan": "36", "grey": "90", "bred": "91", "byellow": "93", "bcyan": "96", "white": "97"}

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, text: str, *styles: str) -> str:
        if not self.enabled or not styles:
            return text
        return "\x1b[" + ";".join(self.CODES[s] for s in styles) + "m" + text + "\x1b[0m"


SEV_STYLE = {"critical": ("bred", "bold"), "high": ("red",), "medium": ("yellow",), "low": ("grey",)}
BARS = " ▁▂▃▄▅▆▇█"


def sparkline(values: Sequence[int], width: int = 48) -> str:
    if not values:
        return ""
    step = max(1, -(-len(values) // width))
    buckets = [sum(values[i:i + step]) for i in range(0, len(values), step)]
    top = max(buckets) or 1
    return "".join(BARS[max(1, min(8, round(v / top * 8)))] if v else BARS[0] for v in buckets)


def render(stats: TrafficStats, pstats: ParseStats, astats: ParseStats | None, incidents: Sequence[Incident],
           flagged: Sequence[FlaggedIP], outputs: Sequence[tuple[str, str]], t: T, color: bool,
           width: int = 92, sample: bool = False, kept_out: Sequence[str] = ()) -> str:
    p = Painter(color)
    out: list[str] = []
    rule = p("─" * width, "grey")
    label_w = 10

    def row(label: str, value: str) -> None:
        out.append(f"  {p(label.ljust(label_w), 'grey')} {value}")

    out.append("")
    out.append(f"  {p('logsift', 'bcyan', 'bold')} {p(__version__, 'grey')}  {t('tool_tagline')}")
    out.append(rule)
    if sample:
        row(t("demo"), p(t("demo_val"), "yellow"))
    files = [os.path.basename(f) for f in pstats.files] + ([os.path.basename(f) for f in astats.files] if astats else [])
    row(t("files"), join(files, 6, 32))
    if stats.start:
        row(t("period"), t.span(stats.start, stats.end))
    bad = p(t.num(pstats.malformed), "yellow") if pstats.malformed else "0"
    row(t("lines"), t("lines_val", parsed=t.num(pstats.parsed), bad=bad))
    if astats and astats.files:
        row("", p(t("auth_lines_val", parsed=t.num(astats.parsed), bad=t.num(astats.malformed)), "grey"))
    for name, n in pstats.damaged + (astats.damaged if astats else []):
        row("", p(t("damaged_val", file=safe(name, 40), n=t.num(n)), "yellow"))
    row(t("traffic"), t("traffic_val", req=t.num(stats.total), ips=t.num(stats.unique_ips),
                        bytes=t.bytes(stats.bytes), err=t.pct(stats.error_share)))
    row(t("per_hour"), p(sparkline(stats.hourly, width - label_w - 6), "cyan"))
    codes = "  ".join(f"{code} {p(t.pct(n / stats.total), 'grey')}" for code, n in stats.status.most_common(6)) if stats.total else "-"
    row(t("codes"), codes)
    out.append(rule)

    if incidents:
        out.append("  " + p(t("found", n=len(incidents)), "bold"))
    elif not stats.total and not (astats and astats.parsed):
        out.append("  " + p(t("no_data"), "yellow"))  # an empty or foreign file is not a clean bill of health
    else:
        out.append("  " + p(t("none_found"), "green"))
    title_w = 34
    for inc in incidents:
        title, lines = describe(inc, t)
        sev = SEV_STYLE[inc.severity]
        badge = p(SEV_ICON[inc.severity], *sev) + " " + p(t(f"sev_{inc.severity}").ljust(10), *sev)
        ips = join(inc.ips, 2, 39) if inc.ips else "-"
        out.append("")
        out.append(f"  {badge} {p(title.ljust(title_w), 'white', 'bold')} {p(ips, 'bcyan')}")
        indent = " " * 19
        for line in lines:
            for chunk in _wrap(line, width - 19):
                out.append(indent + chunk)
        out.append(indent + p(t.span(inc.start, inc.end), "grey"))
    out.append(rule)

    if flagged:
        counts = {}
        for f in flagged:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        summary = ", ".join(f"{t(f'sev_{s}')} {n}" for s, n in counts.items())
        out.append(f"  {p(t('flagged', n=len(flagged)), 'bold')}  {p(summary, 'grey')}")
    for label, path in outputs:
        out.append(f"  {p('→', 'cyan')} {label.ljust(14)} {path}")
    if flagged:
        out.append("  " + p(t("review"), "yellow"))
    if kept_out:
        out.extend("  " + p(chunk, "yellow") for chunk in _wrap(t("block_internal", ips=join(kept_out, 4, 40)), width - 2))
    out.append("")
    return "\n".join(out)


def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = safe(text, 400).split(" "), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        lines.append(cur)
    return lines
