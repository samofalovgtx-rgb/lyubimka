"""Static status page: one self-contained status.html (fonts from Google Fonts)."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from .checks import cert_days_left
from .config import Config, Service
from .i18n import TZ_NAMES, count, tr
from .state import DOWN, UP
from .stats import (
    BAD,
    GOOD,
    MINOR,
    NODATA,
    DayStat,
    daily_stats,
    format_day,
    format_duration,
    format_percent,
    percentile,
    response_series,
    uptime_percent,
    window_uptime,
)
from .storage import Incident, Storage

DAYS = 90
LONG_OUTAGE_S = 30 * 60
TEMPLATE_DIR = Path(__file__).with_name("templates")


def day_severity(day: DayStat) -> str:
    """Colour of a day in the strip, by downtime first and uptime second.

    good  - no incident and at least 99.5% of checks passed
    minor - a short incident (under 30 min) or uptime below 99.5%
    bad   - 30 min of downtime or more, or uptime below 97%
    """
    up = day.uptime
    if up is None:
        return NODATA
    if day.downtime_s >= LONG_OUTAGE_S or up < 97.0:
        return BAD
    if day.downtime_s > 0 or up < 99.5:
        return MINOR
    return GOOD


@dataclass
class ServiceView:
    service: Service
    status: str
    down_since: datetime | None
    last_error: str | None
    days: list[DayStat]
    up24: float | None
    up7: float | None
    up90: float | None
    series: list[tuple[datetime, float | None]]
    last_ms: float | None
    avg_ms: float | None
    p95_ms: float | None
    cert_expires: datetime | None
    incidents: list[Incident]


def collect(cfg: Config, storage: Storage, now: datetime) -> list[ServiceView]:
    tz = cfg.tz()
    first_day = now.astimezone(tz).date() - timedelta(days=DAYS - 1)
    start = datetime.combine(first_day, time.min, tzinfo=tz)
    incidents = storage.incidents_since(start)
    views = []
    for service in cfg.services:
        rows = storage.checks_between(service.name, start, now)
        own = [i for i in incidents if i.service == service.name]
        days = daily_stats(rows, own, now, tz, DAYS)
        last24 = [r.response_ms for r in rows if r.ok and r.response_ms is not None
                  and r.checked_at >= now - timedelta(hours=24)]
        state = storage.load_state(service.name)
        last = storage.last_check(service.name)
        views.append(
            ServiceView(
                service=service,
                status=state.status if rows else "unknown",
                down_since=state.down_since,
                last_error=state.last_error,
                days=days,
                up24=window_uptime(rows, now, timedelta(hours=24)),
                up7=window_uptime(rows, now, timedelta(days=7)),
                up90=uptime_percent(sum(r.ok for r in rows), len(rows)),
                series=response_series(rows, now, 24, 30),
                last_ms=last.response_ms if last and last.ok else None,
                avg_ms=(sum(last24) / len(last24)) if last24 else None,
                p95_ms=percentile(last24, 95),
                cert_expires=storage.load_cert(service.name).expires if service.is_https else None,
                incidents=own,
            )
        )
    return views


# --- rendering ---------------------------------------------------------------

e = html.escape


def _ms(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f}"


def _host(url: str) -> str:
    parts = urlsplit(url)
    return (parts.netloc + parts.path).rstrip("/") or url


ICONS = {
    UP: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 8.4l2.6 2.6L12 5.4"/></svg>',
    DOWN: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 5l6 6M11 5l-6 6"/></svg>',
    "unknown": '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 8h6"/></svg>',
    "warn": '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 4.5v4.5M8 11.2v.3"/></svg>',
}


def _state_text(view: ServiceView, cfg: Config) -> str:
    lang = cfg.lang
    if view.status == DOWN:
        since = ""
        if view.down_since:
            since = " " + tr(lang, "page_down_since", since=view.down_since.astimezone(cfg.tz()).strftime("%H:%M"))
        return tr(lang, "page_state_down") + since
    if view.status == UP:
        return tr(lang, "page_state_up")
    return tr(lang, "page_state_unknown")


def _sparkline(view: ServiceView, cfg: Config) -> tuple[str, list[list[object]]]:
    points = view.series
    values = [v for _, v in points if v is not None]
    width, height = 600.0, 44.0
    top = max(values) * 1.12 if values else 1.0
    n = len(points)
    coords: list[tuple[float, float] | None] = []
    for i, (_, value) in enumerate(points):
        if value is None:
            coords.append(None)
            continue
        x = width * i / max(1, n - 1)
        y = height - (value / top) * (height - 4) - 1
        coords.append((round(x, 1), round(y, 1)))
    line_parts, area_parts, run = [], [], []
    for c in coords + [None]:
        if c is None:
            if run:
                line_parts.append("M" + " L".join(f"{x},{y}" for x, y in run))
                if len(run) > 1:
                    area_parts.append(
                        f"M{run[0][0]},{height} L" + " L".join(f"{x},{y}" for x, y in run)
                        + f" L{run[-1][0]},{height} Z"
                    )
                run = []
        else:
            run.append(c)
    tz = cfg.tz()
    data = [
        [ts.astimezone(tz).strftime("%H:%M"), None if v is None else round(v),
         None if c is None else round(c[0] / width * 100, 2), None if c is None else round(c[1] / height * 100, 2)]
        for (ts, v), c in zip(points, coords)
    ]
    last = next((c for c in reversed(coords) if c is not None), None)
    dot = ""
    if last:
        dot = f'<span class="spark-end" style="left:{last[0] / width * 100:.2f}%;top:{last[1] / height * 100:.2f}%"></span>'
    svg = (
        f'<svg class="spark-svg" viewBox="0 0 {width:.0f} {height:.0f}" preserveAspectRatio="none" aria-hidden="true">'
        f'<line class="spark-base" x1="0" y1="{height - 0.5}" x2="{width:.0f}" y2="{height - 0.5}"/>'
        + "".join(f'<path class="spark-area" d="{d}"/>' for d in area_parts)
        + "".join(f'<path class="spark-line" d="{d}"/>' for d in line_parts)
        + "</svg>"
    )
    return svg + dot, data


def _day_payload(day: DayStat, severity: str, lang: str) -> list[object]:
    up = day.uptime
    return [
        format_day(day.day, lang) + f" {day.day.year}",
        severity,
        format_percent(up, lang) if up is not None else None,
        day.total,
        day.failed,
        format_duration(day.downtime_s, lang) if day.downtime_s else None,
        None if day.avg_ms is None else round(day.avg_ms),
    ]


def _overall(views: list[ServiceView], cfg: Config, now: datetime) -> str:
    lang = cfg.lang
    down = [v for v in views if v.status == DOWN]
    known = [v for v in views if v.status in (UP, DOWN)]
    up_count = sum(1 for v in views if v.status == UP)
    ups = [v.up90 for v in views if v.up90 is not None]
    avg90 = sum(ups) / len(ups) if ups else None
    if down:
        state, icon = "down", ICONS[DOWN]
        title = tr(lang, "page_some_down", names=", ".join(v.service.name for v in down))
    elif known:
        state, icon = "up", ICONS[UP]
        title = tr(lang, "page_all_up")
    else:
        state, icon = "unknown", ICONS["unknown"]
        title = tr(lang, "page_unknown")
    notices = []
    tz = cfg.tz()
    for v in views:
        if v.cert_expires is None:
            continue
        days_left = cert_days_left(v.cert_expires, now)
        if days_left <= v.service.cert_warn_days:
            when = v.cert_expires.astimezone(tz).strftime("%d.%m.%Y")
            key = "page_cert_expired" if days_left < 0 else "page_cert_soon"
            notices.append(tr(lang, key, name=v.service.name, days=days_left, date=when))
    facts = [count(lang, "page_online", up_count, total=len(views))]
    if avg90 is not None:
        facts.append(tr(lang, "page_90d", pct=format_percent(avg90, lang)))
    notice_html = "".join(
        f'<p class="notice"><span class="glyph glyph-warn">{ICONS["warn"]}</span>{e(text)}</p>' for text in notices
    )
    facts_html = "".join(f"<span>{e(f)}</span>" for f in facts)
    return (
        f'<section class="overall overall-{state}" aria-live="polite">'
        f'<div class="overall-main"><span class="glyph glyph-{state} glyph-lg">{icon}</span>'
        f'<h1>{e(title)}</h1></div>'
        f'<p class="overall-facts">{facts_html}</p>{notice_html}</section>'
    )


def _legend(lang: str) -> str:
    items = [
        (GOOD, tr(lang, "page_legend_good")),
        (MINOR, tr(lang, "page_legend_minor")),
        (BAD, tr(lang, "page_legend_bad")),
        (NODATA, tr(lang, "page_legend_none")),
    ]
    body = "".join(f'<li><span class="key key-{k}"></span>{e(label)}</li>' for k, label in items)
    return f'<div class="legend"><span class="legend-title">{e(tr(lang, "page_legend_title"))}</span><ul>{body}</ul></div>'


def _service_html(index: int, view: ServiceView, cfg: Config) -> tuple[str, dict[str, object]]:
    lang = cfg.lang
    s = view.service
    severities = [day_severity(d) for d in view.days]
    bars = "".join(
        f'<span class="d d-{sev}" data-i="{i}"></span>' for i, sev in enumerate(severities)
    )
    spark_svg, spark_data = _sparkline(view, cfg)
    status = view.status if view.status in (UP, DOWN) else "unknown"
    rows = []
    for day, sev in zip(reversed(view.days), reversed(severities)):
        rows.append(
            "<tr>"
            f"<td>{e(format_day(day.day, lang))}</td>"
            f'<td><span class="key key-{sev}"></span>{e(format_percent(day.uptime, lang))}</td>'
            f"<td>{day.total}</td><td>{day.failed}</td>"
            f"<td>{e(format_duration(day.downtime_s, lang)) if day.downtime_s else '—'}</td>"
            f"<td>{_ms(day.avg_ms)}</td>"
            "</tr>"
        )
    table = (
        f'<details class="table-view"><summary>{e(tr(lang, "page_table"))}</summary>'
        '<div class="table-wrap"><table>'
        f'<thead><tr><th>{e(tr(lang, "page_col_day"))}</th><th>{e(tr(lang, "page_col_uptime"))}</th>'
        f'<th>{e(tr(lang, "page_col_checks"))}</th><th>{e(tr(lang, "page_col_failed"))}</th>'
        f'<th>{e(tr(lang, "page_col_down"))}</th><th>{e(tr(lang, "page_col_avg"))}, {e(tr(lang, "page_ms"))}</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></details>'
    )
    figures = "".join(
        f'<div class="fig"><dt>{e(label)}</dt><dd>{e(format_percent(value, lang))}</dd></div>'
        for label, value in (
            (tr(lang, "page_h24"), view.up24),
            (tr(lang, "page_d7"), view.up7),
            (tr(lang, "page_d90"), view.up90),
        )
    )
    ms = tr(lang, "page_ms")
    resp = "".join(
        f'<div class="fig"><dt>{e(label)}</dt><dd>{_ms(value)}<small> {e(ms)}</small></dd></div>'
        for label, value in (
            (tr(lang, "page_resp_now"), view.last_ms),
            (tr(lang, "page_resp_avg"), view.avg_ms),
            (tr(lang, "page_resp_p95"), view.p95_ms),
        )
    )
    error = ""
    if view.status == DOWN and view.last_error:
        error = f'<p class="svc-error">{e(view.last_error)}</p>'
    strip_label = tr(lang, "page_strip_label", name=s.name, days=DAYS)
    spark_label = tr(lang, "page_spark_label", name=s.name, avg=_ms(view.avg_ms))
    block = f"""
<article class="svc svc-{status}" id="svc-{index}">
  <header class="svc-head">
    <div class="svc-id">
      <span class="glyph glyph-{status}">{ICONS[status]}</span>
      <div>
        <h2>{e(s.name)}</h2>
        <p class="svc-meta"><span class="svc-state">{e(_state_text(view, cfg))}</span><span class="svc-url">{e(_host(s.url))}</span></p>
      </div>
    </div>
    <dl class="figs">{figures}</dl>
  </header>
  {error}
  <div class="strip" tabindex="0" role="img" aria-label="{e(strip_label)}" data-svc="{index}">{bars}</div>
  <div class="strip-axis"><span class="ax-90">{e(tr(lang, "page_days_ago", n=90))}</span><span class="ax-60">{e(tr(lang, "page_days_ago", n=60))}</span><span class="ax-30">{e(tr(lang, "page_days_ago", n=30))}</span><span>{e(tr(lang, "page_today"))}</span></div>
  <div class="resp">
    <p class="resp-title">{e(tr(lang, "page_resp_title"))}</p>
    <div class="spark" tabindex="0" role="img" aria-label="{e(spark_label)}" data-svc="{index}">{spark_svg}<span class="spark-cross" hidden></span><span class="spark-dot" hidden></span></div>
    <dl class="figs figs-resp">{resp}</dl>
  </div>
  {table}
</article>"""
    payload = {
        "name": s.name,
        "days": [_day_payload(d, sev, lang) for d, sev in zip(view.days, severities)],
        "spark": spark_data,
    }
    return block, payload


def _incidents_html(views: list[ServiceView], cfg: Config, now: datetime) -> str:
    lang = cfg.lang
    tz = cfg.tz()
    items = sorted((i for v in views for i in v.incidents), key=lambda i: i.started_at, reverse=True)
    if not items:
        return f'<p class="muted">{e(tr(lang, "page_no_incidents"))}</p>'
    out = []
    for inc in items:
        start = inc.started_at.astimezone(tz)
        end = inc.ended_at.astimezone(tz) if inc.ended_at else None
        span = start.strftime("%H:%M") + "–" + (end.strftime("%H:%M") if end else "…")
        if end and end.date() != start.date():
            span = start.strftime("%H:%M") + "–" + format_day(end.date(), lang) + " " + end.strftime("%H:%M")
        if end:
            lasted = tr(lang, "page_lasted", duration=format_duration((inc.ended_at - inc.started_at).total_seconds(), lang))  # type: ignore[operator]
            badge = f'<span class="inc-dur">{e(lasted)}</span>'
        else:
            badge = f'<span class="inc-dur inc-ongoing">{e(tr(lang, "page_ongoing"))}</span>'
        out.append(
            '<li class="inc">'
            f'<time class="inc-day" datetime="{start.date().isoformat()}">{e(format_day(start.date(), lang))}</time>'
            f'<div class="inc-body"><p class="inc-title"><strong>{e(inc.service)}</strong>'
            f'<span class="inc-span">{e(span)}</span>{badge}</p>'
            f'<p class="inc-error">{e(inc.error or "")}</p></div></li>'
        )
    return f'<ol class="incidents">{"".join(out)}</ol>'


def render_status_page(cfg: Config, storage: Storage, now: datetime, db_label: str = "monitor.db") -> str:
    lang = cfg.lang
    tz = cfg.tz()
    views = collect(cfg, storage, now)
    blocks, payload = [], []
    for i, view in enumerate(views):
        block, data = _service_html(i, view, cfg)
        blocks.append(block)
        payload.append(data)
    local_now = now.astimezone(tz)
    tz_name = getattr(tz, "key", None) or local_now.strftime("%Z")
    template = (TEMPLATE_DIR / "status.html").read_text(encoding="utf-8")
    data_json = json.dumps(
        {"services": payload, "t": {
            "checks": tr(lang, "page_tip_checks", total="{total}", failed="{failed}"),
            "down": tr(lang, "page_tip_down", duration="{duration}"),
            "avg": tr(lang, "page_tip_avg", ms="{ms}"),
            "nodata": tr(lang, "page_tip_nodata"),
            "ms": tr(lang, "page_ms"),
        }},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    replacements = {
        "{{lang}}": tr(lang, "page_lang"),
        "{{title}}": e(cfg.title),
        "{{brand}}": e(cfg.brand or cfg.title),
        "{{subtitle}}": e(cfg.title if cfg.brand else ""),
        "{{updated_label}}": e(tr(lang, "page_updated")),
        "{{updated_iso}}": now.isoformat(timespec="seconds"),
        "{{updated}}": e(local_now.strftime("%d.%m.%Y, %H:%M")),
        "{{tz}}": e(TZ_NAMES.get(tz_name, {}).get(lang) or tr(lang, "page_tz", tz=tz_name)),
        "{{note}}": f'<p class="banner">{e(cfg.note)}</p>' if cfg.note else "",
        "{{overall}}": _overall(views, cfg, now),
        "{{legend}}": _legend(lang),
        "{{services}}": "".join(blocks),
        "{{incidents_title}}": e(tr(lang, "page_incidents")),
        "{{incidents}}": _incidents_html(views, cfg, now),
        "{{footer}}": e(tr(lang, "page_footer", db=db_label)),
        "{{data}}": data_json,
    }
    out = template
    for key, value in replacements.items():
        out = out.replace(key, value)
    return out


def write_status_page(cfg: Config, storage: Storage, out_path: str | Path, now: datetime) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = render_status_page(cfg, storage, now, db_label=storage.path.name)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(out)
    return out
