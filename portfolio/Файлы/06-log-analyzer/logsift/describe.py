"""Human-readable descriptions of incidents, shared by the terminal and HTML output."""
from __future__ import annotations

import re

from .detectors import Incident
from .i18n import T

_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def safe(text: str, limit: int = 120) -> str:
    """Make untrusted log text safe to print: control characters (including ANSI escape
    sequences and bidi overrides) become visible \\xNN codes, long values are cut."""
    text = _CTRL.sub(lambda m: f"\\x{ord(m.group(0)):02x}", text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def join(items, limit: int = 4, width: int = 40) -> str:
    items = [safe(str(i), width) for i in items]
    more = len(items) - limit
    text = ", ".join(items[:limit])
    return text + (f" +{more}" if more > 0 else "")


def describe(inc: Incident, t: T) -> tuple[str, list[str]]:
    """Return (title, detail lines) for an incident."""
    d = inc.details
    title = t(f"k_{inc.kind}")
    lines: list[str] = []
    if inc.kind == "ssh_bruteforce":
        lines.append(t("d_ssh_bruteforce", count=t.num(inc.count), peak=t.num(d["peak"]),
                       win=t.num(d["window"] / 60), users=join([u for u, _ in d["users"]], 5)))
        if d.get("success"):
            lines.append(t("d_ssh_success", who=join(f"{u} {T.dt(tm)}" for tm, u in d["success"])))
    elif inc.kind == "http_bruteforce":
        lines.append(t("d_http_bruteforce", count=t.num(inc.count), peak=t.num(d["peak"]),
                       win=t.num(d["window"] / 60), paths=join([p for p, _ in d["paths"]], 3)))
    elif inc.kind == "path_scan":
        lines.append(t("d_path_scan", count=t.num(inc.count), distinct=t.num(d["distinct_paths"]),
                       paths=join([p for p, _ in d["top_paths"]], 4, 28)))
        if d.get("exposed"):
            lines.append(t("d_path_exposed", paths=join(d["exposed"], 4, 40)))
    elif inc.kind == "scanner_ua":
        lines.append(t("d_scanner_ua", needle=safe(d["needle"], 30), count=t.num(inc.count), nips=t.num(len(inc.ips))))
    elif inc.kind == "spike":
        lines.append(t("d_spike", peak=t.num(d["peak"]), base=t.num(d["baseline"]), ratio=t.num(d["ratio"]),
                       minutes=t.num(d["minutes"]), total=t.num(inc.count)))
        if inc.ips:
            shares = {ip: s for ip, _, s in d["contributors"]}
            lines.append(t("d_spike_ips", ips=join([f"{ip} {t.pct(shares[ip], 0)}" for ip in inc.ips], 4, 48)))
        else:
            lines.append(t("d_spike_spread"))
    return title, lines
