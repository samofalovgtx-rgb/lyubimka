"""General traffic statistics for the report."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Sequence

from .parser import AccessEntry


@dataclass
class TrafficStats:
    total: int = 0
    unique_ips: int = 0
    bytes: int = 0
    start: datetime | None = None
    end: datetime | None = None
    status: Counter = field(default_factory=Counter)
    status_class: Counter = field(default_factory=Counter)
    methods: Counter = field(default_factory=Counter)
    top_paths: list[tuple[str, int]] = field(default_factory=list)
    top_404: list[tuple[str, int]] = field(default_factory=list)
    top_ips: list[tuple[str, int, int, float]] = field(default_factory=list)  # ip, requests, bytes, error share
    top_uas: list[tuple[str, int]] = field(default_factory=list)
    hourly_start: datetime | None = None
    hourly: list[int] = field(default_factory=list)
    hourly_errors: list[int] = field(default_factory=list)
    daily_bytes: list[tuple[str, int]] = field(default_factory=list)

    @property
    def error_share(self) -> float:
        errors = self.status_class.get("4xx", 0) + self.status_class.get("5xx", 0)
        return errors / self.total if self.total else 0.0


def compute(entries: Sequence[AccessEntry], top: int = 10) -> TrafficStats:
    st = TrafficStats()
    if not entries:
        return st
    st.total = len(entries)
    st.start, st.end = entries[0].time, entries[-1].time
    paths: Counter = Counter()
    p404: Counter = Counter()
    ip_req: Counter = Counter()
    ip_bytes: Counter = Counter()
    ip_err: Counter = Counter()
    uas: Counter = Counter()
    days: Counter = Counter()
    h0 = st.start.replace(minute=0, second=0, microsecond=0)
    n_hours = int((st.end - h0).total_seconds() // 3600) + 1
    hourly = [0] * n_hours
    hourly_err = [0] * n_hours
    for e in entries:
        st.bytes += e.size
        st.status[e.status] += 1
        st.status_class[f"{e.status // 100}xx"] += 1
        st.methods[e.method or "(invalid)"] += 1
        paths[e.path] += 1
        if e.status == 404:
            p404[e.path] += 1
        ip_req[e.ip] += 1
        ip_bytes[e.ip] += e.size
        if e.status >= 400:
            ip_err[e.ip] += 1
        uas[e.ua or "-"] += 1
        days[e.time.strftime("%Y-%m-%d")] += e.size
        h = int((e.time - h0).total_seconds() // 3600)
        hourly[h] += 1
        if e.status >= 400:
            hourly_err[h] += 1
    st.unique_ips = len(ip_req)
    st.top_paths = paths.most_common(top)
    st.top_404 = p404.most_common(top)
    st.top_ips = [(ip, n, ip_bytes[ip], ip_err[ip] / n) for ip, n in ip_req.most_common(top)]
    st.top_uas = uas.most_common(top)
    st.hourly_start, st.hourly, st.hourly_errors = h0, hourly, hourly_err
    st.daily_bytes = sorted(days.items())
    return st


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def hour_label(start: datetime, i: int) -> datetime:
    return start + timedelta(hours=i)
