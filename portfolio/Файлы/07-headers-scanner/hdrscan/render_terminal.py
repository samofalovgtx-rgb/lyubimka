"""Colored terminal table."""
from __future__ import annotations

import os
import re
import sys
from typing import Sequence

from . import __version__
from .core import UrlReport
from .i18n import T

_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def safe(text: str, limit: int = 200) -> str:
    """Header values come from the remote server: never print control/escape characters raw."""
    text = _CTRL.sub(lambda m: f"\\x{ord(m.group(0)):02x}", text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def enable_windows_ansi() -> bool:
    if os.name != "nt":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32  # type: ignore[attr-defined]
        h = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(mode)):
            return False
        return bool(k.SetConsoleMode(h, mode.value | 0x0004))
    except Exception:
        return False


def use_color(choice: str, stream=sys.stdout) -> bool:
    if choice == "always":
        return True
    if choice == "never" or os.environ.get("NO_COLOR"):
        return False
    return hasattr(stream, "isatty") and stream.isatty() and enable_windows_ansi()


class Painter:
    CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "magenta": "35", "cyan": "36",
             "grey": "90", "bred": "91", "bgreen": "92", "byellow": "93", "bmagenta": "95", "white": "97",
             "inv": "7"}

    def __init__(self, on: bool):
        self.on = on

    def __call__(self, text: str, *styles: str) -> str:
        if not self.on or not styles:
            return text
        return "\x1b[" + ";".join(self.CODES[s] for s in styles) + "m" + text + "\x1b[0m"


ICON = {"pass": "✓", "warn": "!", "fail": "✕", "info": "i"}
STYLE = {"pass": ("bgreen",), "warn": ("yellow",), "fail": ("bred",), "info": ("grey",)}
GRADE_STYLE = {"A": ("bgreen", "bold", "inv"), "B": ("bgreen", "bold", "inv"), "C": ("yellow", "bold", "inv"),
               "D": ("bred", "bold", "inv"), "F": ("bred", "bold", "inv")}


def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    return lines + ([cur] if cur else [])


def terminal_width() -> int:
    import shutil
    return max(80, min(120, shutil.get_terminal_size((100, 24)).columns))


def render(reports: Sequence[UrlReport], outputs: Sequence[tuple[str, str]], t: T, color: bool,
           width: int | None = None, demo: bool = False) -> str:
    width = width or terminal_width()
    p = Painter(color)
    out = ["", f"  {p('hdrscan', 'bmagenta', 'bold')} {p(__version__, 'grey')}  {t('tagline')}",
           "  " + p(t("consent"), "grey")]
    if demo:
        out.append(f"  {p(t('demo_tag'), 'yellow')}  " + p(t("demo_note"), "grey"))
    name_w, st_w = 30, 7
    note_col = 2 + (st_w + 2) + 1 + name_w + 1 + 6 + 2     # where the notes column starts
    for r in reports:
        out.append("")
        url = safe(r.url, 70)
        if not r.ok:
            out.append(f"  {p(url, 'white', 'bold')}")
            for line in _wrap(t("error", err=safe(t.note(r.result.error_note), 300)), width - 2):
                out.append("  " + p(line, "bred"))
            continue
        g = p(f" {r.grade} ", *GRADE_STYLE[r.grade])
        sc = f"{r.score:>3}/100"
        pad = max(2, width - 2 - len(url) - 4 - len(sc) - 2)
        out.append(f"  {p(url, 'white', 'bold')}{' ' * pad}{g}  {sc}")
        steps = []
        for h in r.result.chain:
            steps.append(str(h.status) if h.url == r.url else f"{safe(h.url, 60)} {h.status}")
        out.append("  " + p(" → ".join(steps) + f"   {r.result.elapsed_ms} {t('ms')}", "grey"))
        out.append("  " + p("─" * (width - 2), "grey"))
        for c in r.checks:
            st = c.status
            label = f"{ICON[st]} {t('st_' + st)}".ljust(st_w + 2)
            pts = f"{c.points}/{c.max_points}" if c.max_points else "-"
            notes = t.notes(c) or [""]
            if c.id == "csp" and len(notes) > 3:   # keep the terminal short; the HTML has every note
                notes = notes[:3] + [t("more_in_html", n=len(notes) - 3)]
            lines = []                       # (text, is part of the first note)
            for i, n in enumerate(notes):
                lines += [(part, i == 0) for part in _wrap(safe(n, 300), width - note_col)]
            first = lines[0][0] if lines else ""
            out.append(f"  {p(label, *STYLE[st])} {t('c_' + c.id)[:name_w].ljust(name_w)} {pts:>6}  {first}")
            for extra, main in lines[1:]:
                out.append(" " * note_col + (extra if main else p(extra, "grey")))
    if len(reports) > 1:
        out += ["", "  " + p(t("summary"), "bold")]
        for r in reports:
            if r.ok:
                g = p(f" {r.grade} ", *GRADE_STYLE[r.grade])
                c = r.counts()
                out.append(f"  {g} {r.score:>3}/100  {safe(r.url, 60):<34} "
                           + p(t("counts", p=c['pass'], w=c['warn'], f=c['fail']), "grey"))
            else:
                out.append(f"  {p(' ? ', 'grey')}   -     {safe(r.url, 60):<34} " + p(t("unreachable"), "bred"))
    if outputs:
        out.append("")
        for label, path in outputs:
            out.append(f"  {p('→', 'bmagenta')} {label.ljust(6)} {path}")
    out.append("")
    return "\n".join(out)
