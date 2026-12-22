"""CSV, blocklist and JSON exports."""
from __future__ import annotations

import csv
import ipaddress
import json
from datetime import datetime
from typing import Sequence

from . import __version__
from .detectors import INTERNAL_RANGES, SEV_RANK, FlaggedIP, Incident
from .stats import TrafficStats

CSV_FIELDS = ["ip", "severity", "reasons", "requests", "ssh_failures", "sensitive_404", "login_failures",
              "first_seen", "last_seen"]


def _iso(t: datetime | None) -> str:
    return t.isoformat(timespec="seconds") if t else ""


def write_csv(path: str, flagged: Sequence[FlaggedIP], sep: str = ",") -> None:
    # utf-8-sig so that Excel on Windows opens it with the right encoding
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=sep)
        w.writerow(CSV_FIELDS)
        for f in flagged:
            w.writerow([f.ip, f.severity, ";".join(f.reasons), f.requests, f.ssh_failures, f.sensitive_404,
                        f.login_failures, _iso(f.first_seen), _iso(f.last_seen)])


def _blockable(flagged: Sequence[FlaggedIP], min_severity: str) -> list[FlaggedIP]:
    out = []
    for f in flagged:
        if SEV_RANK[f.severity] < SEV_RANK[min_severity]:
            continue
        try:
            ipaddress.ip_address(f.ip)
        except ValueError:
            continue  # never write something that is not a plain IP into a config file
        out.append(f)
    return out


def select_for_block(flagged: Sequence[FlaggedIP], min_severity: str) -> list[FlaggedIP]:
    """Addresses for the blocklist draft. Loopback and private addresses never get there."""
    return [f for f in _blockable(flagged, min_severity) if f.ip not in INTERNAL_RANGES]


def kept_out(flagged: Sequence[FlaggedIP], min_severity: str) -> list[str]:
    """Flagged loopback and private addresses, left out of the blocklist on purpose."""
    return [f.ip for f in _blockable(flagged, min_severity) if f.ip in INTERNAL_RANGES]


def _header(generated: datetime, skipped: Sequence[str]) -> list[str]:
    lines = [
        f"# logsift {__version__} blocklist draft, generated {generated:%Y-%m-%d %H:%M}",
        "# REVIEW BEFORE USE: the thresholds are simple and can catch legitimate traffic",
        "# (an office or a mobile operator behind one address, your own monitoring).",
    ]
    if skipped:
        lines.append("# Left out on purpose (loopback or private address, most likely your own proxy): " + ", ".join(skipped))
    return lines


def nginx_blocklist(flagged: Sequence[FlaggedIP], generated: datetime, skipped: Sequence[str] = ()) -> str:
    lines = _header(generated, skipped) + [
        "# Include inside an http/server/location block:",
        "#   include /etc/nginx/conf.d/blocklist-nginx.conf;",
        "# Then check and reload: nginx -t && systemctl reload nginx",
    ]
    for f in flagged:
        lines.append(f"deny {f.ip};  # {f.severity}: {', '.join(f.reasons)}")
    return "\n".join(lines) + "\n"


def ipset_blocklist(flagged: Sequence[FlaggedIP], generated: datetime, skipped: Sequence[str] = (),
                    name: str = "logsift-block") -> str:
    v4 = [f for f in flagged if ipaddress.ip_address(f.ip).version == 4]
    v6 = [f for f in flagged if ipaddress.ip_address(f.ip).version == 6]
    lines = _header(generated, skipped) + [
        "# Load with: ipset restore -exist < blocklist-ipset.txt",
        f"# Then drop the set in the firewall, e.g.: iptables -I INPUT -m set --match-set {name} src -j DROP",
        f"#                                     ip6tables -I INPUT -m set --match-set {name}6 src -j DROP",
        f"# For fail2ban instead: fail2ban-client set <jail> banip <IP>",
        f"create {name} hash:ip family inet -exist",
        f"create {name}6 hash:ip family inet6 -exist",
    ]
    lines += [f"add {name} {f.ip} -exist" for f in v4]
    lines += [f"add {name}6 {f.ip} -exist" for f in v6]
    return "\n".join(lines) + "\n"


def _jsonable(obj):
    if isinstance(obj, datetime):
        return obj.isoformat(timespec="seconds")
    if isinstance(obj, (list, tuple)):
        return [_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items() if k not in ("series", "series_base")}
    return obj


def to_json(stats: TrafficStats, incidents: Sequence[Incident], flagged: Sequence[FlaggedIP],
            sample: bool = False) -> str:
    data = {
        "tool": f"logsift {__version__}",
        "sample_data": sample,
        "period": [_jsonable(stats.start), _jsonable(stats.end)],
        "requests": stats.total, "unique_ips": stats.unique_ips, "bytes": stats.bytes,
        "status": {str(k): v for k, v in sorted(stats.status.items())},
        "incidents": [{"kind": i.kind, "severity": i.severity, "ips": i.ips, "start": _jsonable(i.start),
                       "end": _jsonable(i.end), "count": i.count, "details": _jsonable(i.details)} for i in incidents],
        "flagged": [{k: _jsonable(getattr(f, k)) for k in CSV_FIELDS} for f in flagged],
    }
    return json.dumps(data, ensure_ascii=False, indent=2)
