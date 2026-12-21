"""Uptime math and formatting helpers (no I/O, easy to test)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Iterable, Sequence

from .i18n import MONTHS, tr
from .storage import CheckRow, Incident

# Colour classes of a day in the 90-day strip.
GOOD, MINOR, MAJOR, BAD, NODATA = "good", "minor", "major", "bad", "none"


def uptime_percent(ok: int, total: int) -> float | None:
    """Share of successful checks in percent, or None when there were no checks."""
    if total <= 0:
        return None
    return ok * 100.0 / total


def window_uptime(rows: Sequence[CheckRow], now: datetime, window: timedelta) -> float | None:
    start = now - window
    selected = [r for r in rows if start <= r.checked_at <= now]
    return uptime_percent(sum(r.ok for r in selected), len(selected))


def day_class(uptime: float | None) -> str:
    if uptime is None:
        return NODATA
    if uptime >= 99.9:
        return GOOD
    if uptime >= 99.0:
        return MINOR
    if uptime >= 95.0:
        return MAJOR
    return BAD


def format_percent(value: float | None, lang: str = "uk") -> str:
    """99.95 -> '99,95%' (uk) / '99.95%' (en). Never rounds a failure up to 100%."""
    if value is None:
        return "—"
    if value >= 100:
        text = "100"
    else:
        floored = math.floor(value * 100) / 100
        text = f"{floored:.2f}"
    if lang == "uk":
        text = text.replace(".", ",")
    return text + "%"


def format_duration(seconds: float, lang: str = "uk") -> str:
    """Human-friendly duration: '45 с', '8 хв 28 с', '2 год 5 хв', '3 дн 4 год'."""
    total = max(0, int(round(seconds)))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return tr(lang, "dur_dh", d=days, h=hours) if hours else tr(lang, "dur_d", d=days)
    if hours:
        return tr(lang, "dur_hm", h=hours, m=minutes) if minutes else tr(lang, "dur_h", h=hours)
    if minutes:
        return tr(lang, "dur_ms", m=minutes, s=secs) if secs else tr(lang, "dur_m", m=minutes)
    return tr(lang, "dur_s", s=secs)


def format_day(day: date, lang: str = "uk") -> str:
    month = MONTHS.get(lang, MONTHS["uk"])[day.month - 1]
    return f"{day.day} {month}" if lang == "uk" else f"{month} {day.day}"


def format_dt(value: datetime, tz: tzinfo, with_date: bool = True) -> str:
    local = value.astimezone(tz)
    return local.strftime("%d.%m.%Y %H:%M:%S" if with_date else "%H:%M:%S")


@dataclass(frozen=True)
class DayStat:
    day: date
    total: int
    ok: int
    avg_ms: float | None
    downtime_s: float

    @property
    def uptime(self) -> float | None:
        return uptime_percent(self.ok, self.total)

    @property
    def failed(self) -> int:
        return self.total - self.ok


def _day_bounds(day: date, tz: tzinfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start, datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)


def downtime_by_day(
    incidents: Iterable[Incident], days: Sequence[date], tz: tzinfo, now: datetime
) -> dict[date, float]:
    """Seconds of incident time inside each local day (an incident may span midnight)."""
    result = {d: 0.0 for d in days}
    for incident in incidents:
        start = incident.started_at
        end = incident.ended_at or now
        for d in days:
            day_start, day_end = _day_bounds(d, tz)
            overlap = (min(end, day_end) - max(start, day_start)).total_seconds()
            if overlap > 0:
                result[d] += overlap
    return result


def daily_stats(
    rows: Sequence[CheckRow],
    incidents: Sequence[Incident],
    now: datetime,
    tz: tzinfo,
    days: int = 90,
) -> list[DayStat]:
    """One entry per local day, oldest first, the last one is today."""
    today = now.astimezone(tz).date()
    all_days = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
    totals = {d: [0, 0, 0.0, 0] for d in all_days}  # total, ok, ms sum, ms count
    for row in rows:
        d = row.checked_at.astimezone(tz).date()
        bucket = totals.get(d)
        if bucket is None:
            continue
        bucket[0] += 1
        bucket[1] += int(row.ok)
        if row.ok and row.response_ms is not None:
            bucket[2] += row.response_ms
            bucket[3] += 1
    down = downtime_by_day(incidents, all_days, tz, now)
    return [
        DayStat(
            day=d,
            total=int(totals[d][0]),
            ok=int(totals[d][1]),
            avg_ms=(totals[d][2] / totals[d][3]) if totals[d][3] else None,
            downtime_s=down[d],
        )
        for d in all_days
    ]


def response_series(
    rows: Sequence[CheckRow], now: datetime, hours: int = 24, bucket_minutes: int = 30
) -> list[tuple[datetime, float | None]]:
    """Average response time of successful checks in fixed buckets, oldest first."""
    count = hours * 60 // bucket_minutes
    size = timedelta(minutes=bucket_minutes)
    start = now - size * count
    sums = [0.0] * count
    nums = [0] * count
    for row in rows:
        if not row.ok or row.response_ms is None or row.checked_at < start or row.checked_at > now:
            continue
        index = min(count - 1, int((row.checked_at - start) / size))
        sums[index] += row.response_ms
        nums[index] += 1
    return [
        (start + size * (i + 1), (sums[i] / nums[i]) if nums[i] else None) for i in range(count)
    ]


def percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(0, math.ceil(pct / 100 * len(ordered)) - 1)
    return ordered[rank]
