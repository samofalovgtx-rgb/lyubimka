from datetime import date, timedelta
from zoneinfo import ZoneInfo

from conftest import utc

from uptime.stats import (
    BAD,
    GOOD,
    MINOR,
    NODATA,
    DayStat,
    daily_stats,
    downtime_by_day,
    format_duration,
    format_percent,
    percentile,
    response_series,
    uptime_percent,
    window_uptime,
)
from uptime.statuspage import day_severity
from uptime.storage import CheckRow, Incident

KYIV = ZoneInfo("Europe/Kyiv")
NOW = utc(2026, 12, 21, 12, 0)  # 14:00 in Kyiv


def rows_every(minutes: int, start, end, fail_at=()):
    rows, t = [], start
    while t <= end:
        rows.append(CheckRow(t, t not in fail_at, 100.0))
        t += timedelta(minutes=minutes)
    return rows


def test_uptime_percent():
    assert uptime_percent(0, 0) is None
    assert uptime_percent(288, 288) == 100.0
    assert uptime_percent(287, 288) == 287 * 100 / 288
    assert round(uptime_percent(1435, 1440), 3) == 99.653


def test_window_uptime_counts_only_inside_window():
    start = NOW - timedelta(days=2)
    fail = {start + timedelta(minutes=10)}  # 2 days ago: outside the 24 h window
    rows = rows_every(10, start, NOW, fail_at=fail)
    assert window_uptime(rows, NOW, timedelta(hours=24)) == 100.0
    assert window_uptime(rows, NOW, timedelta(days=7)) < 100.0
    assert window_uptime([], NOW, timedelta(hours=24)) is None


def test_format_percent_never_rounds_up_to_100():
    assert format_percent(100.0) == "100%"
    assert format_percent(99.999) == "99,99%"
    assert format_percent(99.956, "en") == "99.95%"
    assert format_percent(None) == "—"


def test_format_duration():
    assert format_duration(45) == "45 с"
    assert format_duration(8 * 60 + 28) == "8 хв 28 с"
    assert format_duration(600) == "10 хв"
    assert format_duration(2 * 3600 + 5 * 60) == "2 год 5 хв"
    assert format_duration(3 * 86400 + 4 * 3600 + 59) == "3 дн 4 год"
    assert format_duration(90, "en") == "1 min 30 s"


def test_daily_stats_buckets_by_local_day():
    # 23:30 UTC on Dec 20 is already Dec 21 in Kyiv (UTC+2)
    rows = [CheckRow(utc(2026, 12, 20, 23, 30), False, None), CheckRow(utc(2026, 12, 21, 8, 0), True, 200.0)]
    days = daily_stats(rows, [], NOW, KYIV, days=3)
    assert [d.day for d in days] == [date(2026, 12, 19), date(2026, 12, 20), date(2026, 12, 21)]
    today = days[-1]
    assert (today.total, today.ok, today.failed) == (2, 1, 1)
    assert today.uptime == 50.0
    assert today.avg_ms == 200.0  # failed checks don't count towards response time
    assert days[0].uptime is None


def test_incident_downtime_is_split_across_midnight():
    # 23:50 – 00:20 Kyiv time = 21:50 – 22:20 UTC
    incident = Incident("x", utc(2026, 12, 19, 21, 50), utc(2026, 12, 19, 22, 20), "boom")
    days = [date(2026, 12, 19), date(2026, 12, 20)]
    result = downtime_by_day([incident], days, KYIV, NOW)
    assert result == {date(2026, 12, 19): 600.0, date(2026, 12, 20): 1200.0}


def test_ongoing_incident_counts_until_now():
    incident = Incident("x", NOW - timedelta(minutes=15), None, "boom")
    result = downtime_by_day([incident], [date(2026, 12, 21)], KYIV, NOW)
    assert result[date(2026, 12, 21)] == 900.0


def test_day_severity():
    d = lambda total, ok, down=0.0: DayStat(date(2026, 12, 21), total, ok, 100.0, down)  # noqa: E731
    assert day_severity(d(0, 0)) == NODATA
    assert day_severity(d(288, 288)) == GOOD
    assert day_severity(d(288, 287)) == GOOD  # one lost check is noise
    assert day_severity(d(288, 286)) == MINOR  # 99.3%
    assert day_severity(d(288, 284, 20 * 60)) == MINOR
    assert day_severity(d(288, 279, 45 * 60)) == BAD


def test_response_series_and_percentile():
    rows = [CheckRow(NOW - timedelta(minutes=m), True, float(m)) for m in (5, 10, 40)]
    rows.append(CheckRow(NOW - timedelta(minutes=20), False, None))
    series = response_series(rows, NOW, hours=1, bucket_minutes=30)
    assert len(series) == 2
    assert series[0][1] == 40.0
    assert series[1][1] == 7.5
    assert percentile([10, 20, 30, 40], 95) == 40
    assert percentile([], 95) is None
