"""Self-contained dark HTML report. No external scripts; only Google Fonts with system fallbacks.

Everything that comes from a log file is escaped with html.escape (attributes too) and the
chart data travels as JSON inside a <script type="application/json"> block, read with
textContent. A User-Agent such as <script>alert(1)</script> stays inert text.
"""
from __future__ import annotations

import html
import json
from datetime import datetime, timedelta
from typing import Sequence

from . import __version__
from .describe import describe, safe
from .detectors import SEV_RANK, FlaggedIP, Incident, Thresholds
from .export import ipset_blocklist, nginx_blocklist
from .i18n import T
from .parser import ParseStats
from .stats import TrafficStats

FONTS = ("https://fonts.googleapis.com/css2?family=Martian+Mono:wdth,wght@75..112.5,300..700"
         "&family=Onest:wght@400;500;600&display=swap")

SHAPES = {  # 12x12 glyphs: shape + colour + word, so severity never relies on colour alone
    "critical": '<path d="M4 0.5h4L11.5 4v4L8 11.5H4L0.5 8V4z"/>',
    "high": '<path d="M6 0.8L11.6 11H0.4z"/>',
    "medium": '<path d="M6 0.4L11.6 6 6 11.6 0.4 6z"/>',
    "low": '<circle cx="6" cy="6" r="4.4" fill="none" stroke="currentColor" stroke-width="1.8"/>',
}
SHORT = {"uk": {"ssh_bruteforce": "SSH", "http_bruteforce": "вхід", "path_scan": "сканер",
                "scanner_ua": "UA\u2011сканер", "spike": "сплеск"},
         "en": {"ssh_bruteforce": "SSH", "http_bruteforce": "login", "path_scan": "scanner",
                "scanner_ua": "UA\u00a0scanner", "spike": "spike"}}

e = html.escape


def sev_badge(sev: str, t: T) -> str:
    return (f'<span class="sev sev-{sev}"><svg viewBox="0 0 12 12" aria-hidden="true">{SHAPES[sev]}</svg>'
            f'{e(t(f"sev_{sev}"))}</span>')


def _local_ms(d: datetime) -> int:
    """Milliseconds of the log's wall-clock time, as if it were UTC (charts format with timeZone UTC)."""
    naive = d.replace(tzinfo=None)
    return int((naive - datetime(1970, 1, 1)).total_seconds() * 1000)


def _bar_rows(rows: Sequence[tuple[str, int, str]], total_max: int, t: T, mono_label: bool = True,
              label_title: bool = False) -> str:
    out = ['<ol class="bars">']
    for label, value, extra in rows:
        width = 100 * value / total_max if total_max else 0
        title = f' title="{e(label)}"' if label_title else ""
        out.append(
            f'<li><span class="bl{" mono" if mono_label else ""}"{title}>{e(safe(label, 90))}</span>'
            f'<span class="bx">{e(extra)}</span><span class="bv">{e(t.num(value))}</span>'
            f'<span class="bt" aria-hidden="true"><span style="width:{width:.2f}%"></span></span></li>')
    out.append("</ol>")
    return "".join(out)


def _incident_card(i: int, inc: Incident, t: T) -> str:
    title, lines = describe(inc, t)
    d = inc.details
    ips = "".join(f'<code class="ip">{e(ip)}</code>' for ip in inc.ips) or f'<span class="muted">{e(t("d_spike_spread"))}</span>'
    body = []
    for n, line in enumerate(lines):
        cls = "line"
        if (inc.kind == "path_scan" and line.startswith(t("d_path_exposed", paths="").split(":")[0])) or \
                (inc.kind == "ssh_bruteforce" and n == 1):
            cls = "line alert"
        body.append(f'<p class="{cls}">{e(line)}</p>')
    chips = ""
    if inc.kind == "ssh_bruteforce":
        chips = "".join(f'<span class="chip">{e(safe(u, 24))}<b>×{e(t.num(n))}</b></span>' for u, n in d["users"])
    elif inc.kind == "path_scan":
        chips = "".join(f'<span class="chip">{e(safe(p, 40))}</span>' for p, _ in d["top_paths"][:6])
        if d.get("ua"):
            chips += f'<p class="ua"><span>User-Agent</span> {e(safe(d["ua"], 140))}</p>'
    elif inc.kind == "scanner_ua":
        chips = f'<p class="ua"><span>User-Agent</span> {e(safe(d["ua"], 160))}</p>'
    elif inc.kind == "spike":
        chips = "".join(f'<span class="chip">{e(ip)}<b>{e(t.pct(share, 0))}</b></span>' for ip, _, share in d["contributors"][:4])
    return (
        f'<li class="inc inc-{inc.severity}" id="inc-{i}">'
        f'<div class="inc-head">{sev_badge(inc.severity, t)}<time>{e(t.span(inc.start, inc.end))}</time></div>'
        f'<h3>{e(title)}</h3><div class="ips">{ips}</div>{"".join(body)}'
        f'{f"<div class=chips>{chips}</div>" if chips else ""}</li>')


def _two_line_span(a: datetime | None, b: datetime | None) -> str:
    if a is None or b is None:
        return "-"
    if a.date() == b.date():
        return f'{e(a.strftime("%Y-%m-%d"))}<br>{e(a.strftime("%H:%M"))}–{e(b.strftime("%H:%M"))}'
    return f'{e(T.dt(a))}<br>– {e(T.dt(b))}'


def _share(t: T, x: float) -> str:
    return ("<" + t.pct(0.001)) if 0 < x < 0.001 else t.pct(x)


def render(stats: TrafficStats, pstats: ParseStats, astats: ParseStats | None, incidents: Sequence[Incident],
           flagged: Sequence[FlaggedIP], th: Thresholds, t: T, now: datetime,
           block: Sequence[FlaggedIP] = (), block_min: str = "high", site: str = "", command: str = "",
           block_skipped: Sequence[str] = (), sample: bool = False) -> str:
    lang = t.lang
    files = [f.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for f in pstats.files]
    auth_files = [f.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for f in (astats.files if astats else [])]
    period = t.span(stats.start, stats.end) if stats.start else "-"
    sev_counts = {s: sum(1 for i in incidents if i.severity == s) for s in ("critical", "high", "medium", "low")}

    # ---------- chart data (JSON, read by the inline script) ----------
    data = {
        "lang": "uk-UA" if lang == "uk" else "en-GB",
        "hourly": {"start": _local_ms(stats.hourly_start) if stats.hourly_start else 0,
                   "values": stats.hourly, "errors": stats.hourly_errors},
        "incidents": [{"id": f"inc-{n}", "sev": inc.severity, "kind": inc.kind, "short": SHORT[lang][inc.kind],
                       "start": _local_ms(inc.start), "end": _local_ms(inc.end), "title": describe(inc, t)[0],
                       "ips": inc.ips[:3]} for n, inc in enumerate(incidents)],
        "spike": None,
        "t": {"requests": t("requests_word"), "perMin": t("per_min"), "baseline": t("baseline"), "errors": "4xx/5xx",
              "sev": {s: t(f"sev_{s}") for s in ("critical", "high", "medium", "low")}},
    }
    spikes = [i for i in incidents if i.kind == "spike"]
    if spikes:
        s = spikes[0]
        data["spike"] = {"start": _local_ms(s.details["series_start"]), "values": s.details["series"],
                         "base": [round(b, 1) for b in s.details["series_base"]],
                         "from": _local_ms(s.start), "to": _local_ms(s.end)}
    data_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

    # ---------- sections ----------
    kpis = [
        (t.num(stats.total), t("kpi_requests")),
        (t.num(stats.unique_ips), t("kpi_ips")),
        (t.bytes(stats.bytes), t("kpi_bytes")),
        (t.pct(stats.error_share), t("kpi_errors")),
    ]
    kpi_html = "".join(f'<div class="kpi"><dd>{e(v)}</dd><dt>{e(k)}</dt></div>' for v, k in kpis)
    sev_line = "".join(
        f'<span class="mini m-{s}" title="{e(t(f"sev_{s}"))}"><svg viewBox="0 0 12 12" aria-hidden="true">{SHAPES[s]}</svg>'
        f'{n}<span class="vh"> {e(t(f"sev_{s}"))}</span></span>'
        for s, n in sev_counts.items() if n)
    kpi_html += (f'<div class="kpi kpi-inc"><dd>{len(incidents)} <span class="sevline">{sev_line}</span></dd>'
                 f'<dt>{e(t("kpi_incidents"))}</dt></div>')
    kpi_html += f'<div class="kpi"><dd>{len(flagged)}</dd><dt>{e(t("kpi_flagged"))}</dt></div>'

    if incidents:
        inc_html = '<ol class="incs">' + "".join(_incident_card(n, inc, t) for n, inc in enumerate(incidents)) + "</ol>"
    elif not stats.total and not (astats and astats.parsed):
        inc_html = f'<p class="empty caution">{e(t("no_data"))}</p>'  # an empty or foreign file is not a clean result
    else:
        inc_html = f'<p class="empty">{e(t("none_found"))}</p>'

    # flagged IPs table
    reason_short = SHORT[lang]
    rows = []
    for f in flagged:
        rows.append(
            f'<tr><td><code class="ip">{e(f.ip)}</code></td><td>{sev_badge(f.severity, t)}</td>'
            f'<td class="r">{e(", ".join(reason_short.get(r, r) for r in f.reasons))}</td>'
            f'<td class="n">{e(t.num(f.requests))}</td><td class="n">{e(t.num(f.ssh_failures))}</td>'
            f'<td class="n">{e(t.num(f.sensitive_404))}</td>'
            f'<td class="t">{_two_line_span(f.first_seen, f.last_seen)}</td></tr>')
    flagged_html = (
        '<div class="tablewrap"><table class="grid"><thead><tr>'
        f'<th scope="col">{e(t("col_ip"))}</th><th scope="col">{e(t("col_sev"))}</th><th scope="col">{e(t("col_reasons"))}</th>'
        f'<th scope="col" class="n">{e(t("col_requests"))}</th><th scope="col" class="n">{e(t("col_ssh"))}</th>'
        f'<th scope="col" class="n">{e(t("col_404"))}</th><th scope="col">{e(t("col_when"))}</th>'
        f'</tr></thead><tbody>' + "".join(rows) + "</tbody></table></div>"
    ) if flagged else f'<p class="empty">{e(t("none_found"))}</p>'

    warn_icon = f'<svg viewBox="0 0 12 12" aria-hidden="true">{SHAPES["medium"]}</svg>'
    skipped_html = (f'<p class="note warn">{warn_icon}{e(t("block_internal", ips=", ".join(block_skipped)))}</p>'
                    if block_skipped else "")
    if block:
        nginx_txt, ipset_txt = nginx_blocklist(block, now, block_skipped), ipset_blocklist(block, now, block_skipped)
        block_html = skipped_html + (
            '<div class="tabs" data-tabs>'
            '<div class="tablist" role="tablist">'
            f'<button role="tab" aria-selected="true" aria-controls="bl-nginx" id="tab-nginx">{e(t("nginx_tab"))}</button>'
            f'<button role="tab" aria-selected="false" aria-controls="bl-ipset" id="tab-ipset" tabindex="-1">{e(t("ipset_tab"))}</button>'
            f'<button class="copy" type="button" data-copy data-label="{e(t("copy"))}" data-done="{e(t("copied"))}" '
            f'data-manual="{e(t("copy_manual"))}">{e(t("copy"))}</button>'
            '</div>'
            f'<pre role="tabpanel" id="bl-nginx" aria-labelledby="tab-nginx" tabindex="0"><code>{e(nginx_txt)}</code></pre>'
            f'<pre role="tabpanel" id="bl-ipset" aria-labelledby="tab-ipset" tabindex="0" hidden><code>{e(ipset_txt)}</code></pre>'
            '</div>')
    else:
        block_html = skipped_html + f'<p class="empty">{e(t("no_flagged", level=t(f"sev_{block_min}")))}</p>'

    # general stats
    total = stats.total or 1
    status_rows = [(str(code), n, _share(t, n / total)) for code, n in sorted(stats.status.items(), key=lambda x: -x[1])][:10]
    paths_rows = [(p, n, _share(t, n / total)) for p, n in stats.top_paths]
    p404_rows = [(p, n, "") for p, n in stats.top_404]
    ip_rows = [(ip, n, t.bytes(b)) for ip, n, b, err in stats.top_ips]
    ua_rows = [(ua, n, _share(t, n / total)) for ua, n in stats.top_uas[:8]]
    day_rows = [(day, b, "") for day, b in stats.daily_bytes]
    day_max = max((b for _, b, _ in day_rows), default=1)
    day_html = '<ol class="bars">' + "".join(
        f'<li><span class="bl mono">{e(day)}</span><span class="bx"></span><span class="bv">{e(t.bytes(b))}</span>'
        f'<span class="bt" aria-hidden="true"><span style="width:{100 * b / day_max:.2f}%"></span></span></li>'
        for day, b, _ in day_rows) + "</ol>"

    def maxv(rows):
        return max((r[1] for r in rows), default=1)

    hourly_table = "".join(
        f'<tr><td class="t">{e(T.dt(stats.hourly_start + timedelta(hours=h)))}</td>'
        f'<td class="n">{e(t.num(v))}</td><td class="n">{e(t.num(stats.hourly_errors[h]))}</td></tr>'
        for h, v in enumerate(stats.hourly)) if stats.hourly_start else ""

    samples = pstats.samples + (astats.samples if astats else [])
    malformed_total = pstats.malformed + (astats.malformed if astats else 0)
    if malformed_total:
        sample_txt = "\n".join(f"{f}:{no}  {safe(text, 140)}" for f, no, text in samples)
        parse_html = (f'<p class="note">{e(t("parse_note"))}</p><pre class="code"><code>{e(sample_txt)}</code></pre>')
    else:
        parse_html = f'<p class="note">{e(t("parse_clean"))}</p>'
    parse_rows = f'<li><span>{e(", ".join(files))}</span> {e(t("lines_val", parsed=t.num(pstats.parsed), bad=t.num(pstats.malformed)))}</li>'
    if astats and astats.files:
        parse_rows += f'<li><span>{e(", ".join(auth_files))}</span> {e(t("auth_lines_val", parsed=t.num(astats.parsed), bad=t.num(astats.malformed)))}</li>'
    for name, n in pstats.damaged + (astats.damaged if astats else []):
        parse_rows += f'<li class="caution">{e(t("damaged_val", file=safe(name, 60), n=t.num(n)))}</li>'

    th_rows = "".join(f"<li>{e(x)}</li>" for x in (
        t("th_ssh", n=th.ssh_threshold, w=t.num(th.ssh_window / 60)),
        t("th_login", n=th.login_threshold, w=t.num(th.login_window / 60)),
        t("th_scan", n=th.scan_threshold),
        t("th_spike", n=th.spike_min, f=t.num(th.spike_factor, 0 if th.spike_factor.is_integer() else 1), b=th.spike_baseline),
    ))

    spike_section = ""
    if spikes:
        spike_section = (
            f'<section class="panel" aria-labelledby="h-spike"><h2 id="h-spike">{e(t("sec_spike"))}</h2>'
            f'<p class="note">{e(t("spike_note", n=th.spike_baseline))}</p>'
            f'<div class="chart chart-spike" id="chart-spike" role="img" aria-label="{e(describe(spikes[0], t)[1][0])}"></div></section>')

    all_files = ", ".join(files + auth_files)
    lead = t("html_lead", files=all_files, period=period)
    chart_label = t("chart_label", start=T.dt(stats.start), end=T.dt(stats.end), max=t.num(max(stats.hourly or [0])))
    cmd = command or ("python analyze.py " + " ".join(files) + (" --auth " + " --auth ".join(auth_files) if auth_files else ""))

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="generator" content="logsift {__version__}">
<title>{e(t("html_title"))}: {e(site or all_files)}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style>
</head>
<body>
<header class="top">
  <div class="wrap top-row">
    <span class="brand">logsift<span class="cursor" aria-hidden="true"></span></span>
    <span class="ver">{e(__version__)}</span>
    {f'<span class="host">{e(site)}</span>' if site else ''}
    {f'<span class="demo">{e(t("demo_chip"))}</span>' if sample else ''}
    <span class="gen">{e(t("generated", when=now.strftime("%Y-%m-%d %H:%M"), ver=__version__))}</span>
  </div>
  <div class="wrap"><pre class="cmd"><span class="prompt" aria-hidden="true">$ </span>{e(cmd)}</pre></div>
</header>
<main class="wrap">
  <div class="intro">
    <h1>{e(t("html_title"))}</h1>
    <p class="period"><time>{e(period)}</time></p>
    <p class="lead">{e(lead)}</p>
    {f'<p class="note warn">{warn_icon}{e(t("demo_note"))}</p>' if sample else ''}
  </div>
  <dl class="kpis">{kpi_html}</dl>

  <div class="split">
    <div class="col-main">
      <section class="panel" aria-labelledby="h-timeline">
        <h2 id="h-timeline">{e(t("sec_timeline"))}</h2>
        <p class="note">{e(t("timeline_note"))}</p>
        <div class="chart chart-timeline" id="chart-timeline" role="img" aria-label="{e(chart_label)}"></div>
        <details class="tableview"><summary>{e(t("show_table"))}</summary>
          <div class="tablewrap scroll"><table class="grid"><thead><tr><th scope="col">{e(t("col_hour"))}</th>
          <th scope="col" class="n">{e(t("col_requests"))}</th><th scope="col" class="n">4xx/5xx</th></tr></thead>
          <tbody>{hourly_table}</tbody></table></div></details>
      </section>
      {spike_section}
      <section class="panel" aria-labelledby="h-flagged">
        <h2 id="h-flagged">{e(t("sec_flagged"))} <span class="count">{len(flagged)}</span></h2>
        <p class="note">{e(t("flagged_note"))}</p>
        {flagged_html}
      </section>

      <section class="panel" aria-labelledby="h-block">
        <h2 id="h-block">{e(t("sec_blocklist"))}</h2>
        <p class="note warn">{warn_icon}{e(t("blocklist_note"))}</p>
        {block_html}
      </section>

    </div>
    <section class="col-side" aria-labelledby="h-inc">
      <h2 id="h-inc">{e(t("sec_incidents"))} <span class="count">{len(incidents)}</span></h2>
      <p class="note">{e(t("incidents_note"))}</p>
      {inc_html}
    </section>
  </div>

  <div class="stats">
    <section class="panel" aria-labelledby="h-status"><h2 id="h-status">{e(t("sec_status"))}</h2>{_bar_rows(status_rows, maxv(status_rows), t)}</section>
    <section class="panel" aria-labelledby="h-bw"><h2 id="h-bw">{e(t("sec_bandwidth"))}</h2>{day_html}</section>
    <section class="panel" aria-labelledby="h-paths"><h2 id="h-paths">{e(t("sec_paths"))}</h2>{_bar_rows(paths_rows, maxv(paths_rows), t, label_title=True)}</section>
    <section class="panel" aria-labelledby="h-ips"><h2 id="h-ips">{e(t("sec_ips"))}</h2>{_bar_rows(ip_rows, maxv(ip_rows), t)}</section>
    <section class="panel" aria-labelledby="h-ua"><h2 id="h-ua">{e(t("sec_uas"))}</h2>{_bar_rows(ua_rows, maxv(ua_rows), t, mono_label=True, label_title=True)}</section>
    <section class="panel" aria-labelledby="h-th"><h2 id="h-th">{e(t("sec_settings"))}</h2><ul class="plain">{th_rows}</ul></section>
    <section class="panel" aria-labelledby="h-404"><h2 id="h-404">{e(t("sec_404"))}</h2>{_bar_rows(p404_rows, maxv(p404_rows), t, label_title=True)}</section>
    <section class="panel" aria-labelledby="h-parse"><h2 id="h-parse">{e(t("sec_parse"))}</h2>
      <ul class="plain">{parse_rows}</ul>{parse_html}</section>
  </div>
</main>
<footer class="wrap foot"><p>{e(t("footer"))}</p></footer>
<div class="tip" id="tip" role="status" aria-live="polite" hidden></div>
<script type="application/json" id="logsift-data">{data_json}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
:root{
  --bg:#070b0f; --panel:#0b1218; --panel-2:#0f1820; --line:#1a2731; --axis:#2b3c49;
  --ink:#e2eaf0; --ink-2:#9db0be; --ink-3:#7d93a4;
  --accent:#5ad4e6; --wash:rgba(90,212,230,.10);
  --crit:#ff6b6b; --med:#f2c14e; --low:#9db0c4;
  --mono:"Martian Mono", ui-monospace, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace;
  --sans:"Onest", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color-scheme:dark;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);
  background-image:radial-gradient(circle at 1px 1px, #111c25 1px, transparent 1.2px);background-size:24px 24px}
.wrap{max-width:1360px;margin:0 auto;padding-left:32px;padding-right:32px}
code,pre,.mono,time,.kpi dd,.n,.t{font-family:var(--mono);font-variant-numeric:tabular-nums}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:2px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

.top{border-bottom:1px solid var(--line);background:rgba(7,11,15,.92)}
.top-row{display:flex;align-items:baseline;gap:14px;padding-top:16px;padding-bottom:6px;flex-wrap:wrap}
.brand{font:700 20px/1 var(--mono);font-stretch:87.5%;letter-spacing:-.01em;color:var(--ink)}
.cursor{display:inline-block;width:.55em;height:.95em;margin-left:3px;background:var(--accent);vertical-align:-2px}
.ver{font:400 12px var(--mono);color:var(--ink-3)}
.host{font:500 13px var(--mono);color:var(--accent);padding:2px 8px;border:1px solid rgba(90,212,230,.35);border-radius:3px}
.demo{font:500 13px var(--mono);color:var(--med);padding:2px 8px;border:1px solid rgba(242,193,78,.5);border-radius:3px}
.gen{margin-left:auto;font:400 12px var(--mono);color:var(--ink-3)}
.cmd{margin:0;padding:8px 0 14px;font:400 13px/1.5 var(--mono);color:var(--ink-2);white-space:pre-wrap;overflow-wrap:anywhere}
.prompt{color:var(--accent)}

.intro{padding:30px 0 4px;max-width:78ch}
h1{margin:0;font:650 34px/1.1 var(--mono);font-stretch:87.5%;letter-spacing:-.02em}
.period{margin:10px 0 0;font:500 14px var(--mono);color:var(--accent)}
.lead{margin:10px 0 0;color:var(--ink-2);font-size:16px;max-width:70ch}

.kpis{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));margin:26px 0 28px;border-top:1px solid var(--line);border-bottom:1px solid var(--line)}
.kpi{padding:14px 18px 14px 0;margin:0}
.kpi+.kpi{padding-left:18px;border-left:1px solid var(--line)}
.kpi dd{margin:0;font-size:24px;font-weight:600;line-height:1.2;font-stretch:87.5%;font-variant-numeric:normal;white-space:nowrap}
.kpi dt{margin-top:4px;color:var(--ink-2);font-size:13px}
.sevline{display:inline-flex;gap:8px;margin-left:6px;vertical-align:4px}
.mini{display:inline-flex;align-items:center;gap:3px;font-size:13px;font-weight:500;color:var(--ink)}
.mini svg{width:11px;height:11px;fill:currentColor}
.m-critical svg,.m-high svg{color:var(--crit)} .m-medium svg{color:var(--med)} .m-low svg{color:var(--low)}

.split{display:grid;grid-template-columns:minmax(0,1.62fr) minmax(0,1fr);gap:24px;align-items:start}
.col-main{display:grid;gap:24px;min-width:0}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:4px;padding:20px 22px;min-width:0}
h2{margin:0;font:600 17px/1.3 var(--mono);font-stretch:87.5%;letter-spacing:-.01em;display:flex;align-items:center;gap:10px}
.count{font:500 12px var(--mono);color:var(--ink-2);border:1px solid var(--axis);border-radius:3px;padding:1px 7px}
.note{margin:6px 0 14px;color:var(--ink-2);font-size:14px;max-width:72ch}
.note.warn{display:flex;gap:9px;align-items:baseline;color:var(--ink)}
.note.warn svg{flex:none;width:11px;height:11px;fill:var(--med)}
.muted{color:var(--ink-3)}
.empty{color:var(--ink-2);margin:8px 0 0}
.caution{color:var(--med)}
.intro .note{margin:12px 0 0}

.chart{position:relative;width:100%;min-height:120px}
.chart-timeline{height:300px}
.chart-spike{height:220px}
.chart svg{display:block;width:100%;height:100%;overflow:visible}
.chart text{font-family:var(--mono);font-size:11px;fill:var(--ink-3);font-variant-numeric:tabular-nums}
.chart .grid line{stroke:var(--line);stroke-width:1}
.chart .base{stroke:var(--axis);stroke-width:1}
.chart .area{fill:var(--wash)}
.chart .lineS{fill:none;stroke:var(--accent);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.chart .band{opacity:.16}
.chart .mk text{font-size:11px;fill:var(--ink)}
.chart .mk-hit{fill:transparent;cursor:pointer}
.chart .mk:focus-visible{outline:none}
.chart .mk:focus-visible .mk-hit{stroke:var(--accent);stroke-width:1.5}
.chart .xh{stroke:var(--ink-2);stroke-width:1}
.chart .dot{fill:var(--accent);stroke:var(--panel);stroke-width:2}
.chart .ref{stroke:var(--ink-2);stroke-width:1.5;stroke-dasharray:6 4;fill:none}
.chart .col{fill:#2c4250}
.chart .col.hot{fill:var(--accent)}
.chart .col.on{fill:#d6f6fb}
.sev-fill-critical,.sev-fill-high{fill:var(--crit);color:var(--crit)}
.sev-fill-medium{fill:var(--med);color:var(--med)} .sev-fill-low{fill:var(--low);color:var(--low)}

.tableview{margin-top:10px}
.tableview summary{cursor:pointer;color:var(--ink-2);font-size:13px;width:max-content;max-width:100%}
.tablewrap{overflow-x:auto;max-width:100%}
.tablewrap.scroll{max-height:260px;overflow-y:auto;margin-top:8px}
table.grid{border-collapse:collapse;width:100%;font-size:13px}
.grid th{text-align:left;font:500 12px/1.3 var(--sans);color:var(--ink-2);padding:8px 12px 8px 0;border-bottom:1px solid var(--axis);vertical-align:bottom}
.grid td{padding:9px 12px 9px 0;border-bottom:1px solid var(--line);vertical-align:middle}
.grid td.r{min-width:9ch}
.grid .n{text-align:right}
.grid td.t{color:var(--ink-2);white-space:nowrap;font-size:12px;line-height:1.45}
code.ip{font-size:13px;color:var(--accent);white-space:nowrap}

.sev{display:inline-flex;align-items:center;gap:6px;font:600 11.5px/1 var(--mono);padding:4px 8px 4px 7px;border-radius:3px;border:1px solid;white-space:nowrap}
.sev svg{width:11px;height:11px;fill:currentColor;flex:none}
.sev-critical{background:var(--crit);border-color:var(--crit);color:#1c0707}
.sev-high{color:var(--crit);border-color:rgba(255,107,107,.55);background:rgba(255,107,107,.08)}
.sev-medium{color:var(--med);border-color:rgba(242,193,78,.5);background:rgba(242,193,78,.07)}
.sev-low{color:var(--low);border-color:rgba(157,176,196,.45)}

.col-side{min-width:0}
.col-side>h2{margin-top:2px}
.incs{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.inc{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--low);border-radius:4px;padding:14px 16px}
.inc-critical,.inc-high{border-left-color:var(--crit)} .inc-medium{border-left-color:var(--med)}
.inc:target{outline:1px solid var(--accent)}
.inc-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.inc-head time{font-size:12px;color:var(--ink-2)}
.inc h3{margin:10px 0 4px;font:600 15px/1.35 var(--sans)}
.ips{display:flex;flex-wrap:wrap;gap:4px 12px;margin-bottom:4px}
.inc .line{margin:4px 0 0;color:var(--ink-2);font-size:14px;line-height:1.5;overflow-wrap:anywhere}
.inc .line.alert{color:var(--ink);font-weight:500}
.inc .line.alert::before{content:"";display:inline-block;width:8px;height:8px;background:var(--crit);margin-right:7px;vertical-align:1px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chip{font:400 12px/1.2 var(--mono);color:var(--ink);background:var(--panel-2);border:1px solid var(--line);border-radius:3px;padding:4px 7px;overflow-wrap:anywhere}
.chip b{font-weight:500;color:var(--ink-3);margin-left:6px}
.ua{flex-basis:100%;margin:4px 0 0;font:400 12px/1.5 var(--mono);color:var(--ink-2);overflow-wrap:anywhere}
.ua span{font-family:var(--sans);color:var(--ink-3);margin-right:6px}

.tabs{border:1px solid var(--line);border-radius:4px;background:var(--bg)}
.tablist{display:flex;gap:2px;border-bottom:1px solid var(--line);padding:6px 6px 0}
.tablist button{font:500 13px var(--mono);background:none;border:0;color:var(--ink-2);padding:8px 12px;border-bottom:2px solid transparent;cursor:pointer}
.tablist button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent)}
.tablist .copy{margin-left:auto;border:1px solid var(--axis);border-radius:3px;margin-bottom:6px;padding:6px 12px;color:var(--ink)}
.tablist .copy:hover{border-color:var(--accent)}
.tabs pre,pre.code{margin:0;padding:14px 16px;overflow-x:auto;font:400 12.5px/1.65 var(--mono);color:var(--ink)}
pre.code{background:var(--bg);border:1px solid var(--line);border-radius:4px;color:var(--ink-2);white-space:pre-wrap;overflow-wrap:anywhere}

/* columns, not a grid: panels of different height stack without holes between them */
.stats{margin-top:24px;columns:3;column-gap:24px}
.stats .panel{break-inside:avoid;margin-bottom:24px}
.stats .panel h2{margin-bottom:14px}
.bars{list-style:none;margin:0;padding:0;display:grid;gap:9px}
.bars li{display:grid;grid-template-columns:minmax(0,1fr) auto auto;grid-template-areas:"l x v" "b b b";column-gap:10px;row-gap:5px;align-items:baseline}
.bl{grid-area:l;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:13px}
.bl.mono{font-family:var(--mono);font-size:12.5px}
.bv{grid-area:v;font:500 12.5px var(--mono);font-variant-numeric:tabular-nums;text-align:right}
.bx{grid-area:x;font:400 11.5px var(--mono);color:var(--ink-3);text-align:right;white-space:nowrap}
.bt{grid-area:b;height:6px;background:var(--panel-2);border-radius:2px;overflow:hidden}
.bt span{display:block;height:100%;background:var(--accent);border-radius:0 2px 2px 0;min-width:2px}
ul.plain{margin:0;padding:0 0 0 18px;color:var(--ink-2);font-size:14px}
ul.plain li{margin:4px 0}
ul.plain li span{font-family:var(--mono);font-size:12.5px;color:var(--ink);margin-right:4px}

.foot{padding-top:4px;padding-bottom:40px;color:var(--ink-3);font-size:13px}
.tip{position:fixed;z-index:10;pointer-events:none;background:#121e27;border:1px solid var(--axis);border-radius:4px;
  padding:8px 10px;font:400 12px/1.45 var(--mono);color:var(--ink-2);max-width:280px;box-shadow:0 6px 20px rgba(0,0,0,.45)}
.tip b{display:block;font-size:15px;font-weight:600;color:var(--ink)}
.tip .k{display:inline-block;width:12px;height:2px;background:var(--accent);vertical-align:3px;margin-right:6px}

@media (max-width:1180px){
  .split{grid-template-columns:minmax(0,1fr)}
  .col-side{order:-1}
  .kpis{grid-template-columns:repeat(3,minmax(0,1fr))}
  .kpi:nth-child(4){border-left:0;padding-left:0}
  .kpi:nth-child(n+4){border-top:1px solid var(--line)}
  .stats{columns:2}
}
@media (max-width:720px){
  .wrap{padding-left:16px;padding-right:16px}
  .gen{margin-left:0;flex-basis:100%;font-size:11px}
  .top-row{gap:10px;padding-top:14px}
  .host{font-size:12px;padding:1px 6px}
  .cmd{font-size:12px;padding-bottom:12px}
  h1{font-size:26px}
  .intro{padding-top:24px}
  .lead{font-size:15px}
  .kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
  .kpi,.kpi+.kpi{padding:12px 10px 12px 0;border-left:0}
  .kpi:nth-child(even){padding-left:14px;border-left:1px solid var(--line)}
  .kpi:nth-child(n+3){border-top:1px solid var(--line)}
  .kpi:nth-child(4){padding-left:14px;border-left:1px solid var(--line)}
  .kpi dd{font-size:20px}
  .panel{padding:16px 14px}
  .stats{columns:1}
  .demo{font-size:12px;padding:1px 6px}
  .chart-timeline{height:240px}
  .grid th,.grid td{padding-right:10px}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
@media (forced-colors:active){.bt span,.cursor{background:CanvasText}.sev{border-color:CanvasText}}
@media print{body{background:#fff;color:#000}.panel,.inc{border-color:#999}}
"""

JS = r"""
(function(){
'use strict';
var D = JSON.parse(document.getElementById('logsift-data').textContent);
var NS = 'http://www.w3.org/2000/svg';
var tip = document.getElementById('tip');
var fmtN = new Intl.NumberFormat(D.lang);
var fmtDay = new Intl.DateTimeFormat(D.lang, {weekday:'short', day:'2-digit', month:'2-digit', timeZone:'UTC'});
var fmtDT = new Intl.DateTimeFormat(D.lang, {weekday:'short', day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit', timeZone:'UTC'});
var fmtHM = new Intl.DateTimeFormat(D.lang, {hour:'2-digit', minute:'2-digit', timeZone:'UTC'});
var HOUR = 3600e3, MIN = 60e3;
var SHAPES = {
  critical:'M4 0.5h4L11.5 4v4L8 11.5H4L0.5 8V4z', high:'M6 0.8L11.6 11H0.4z',
  medium:'M6 0.4L11.6 6 6 11.6 0.4 6z', low:'M6 1.6a4.4 4.4 0 1 0 0.01 0z'
};

function el(name, attrs, parent){
  var n = document.createElementNS(NS, name);
  for (var k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}
function txt(parent, x, y, s, attrs){
  var n = el('text', Object.assign({x:x, y:y}, attrs || {}), parent);
  n.textContent = s;
  return n;
}
function niceStep(max, ticks){
  var raw = max / ticks, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
}
function compact(v){ return v >= 10000 ? fmtN.format(Math.round(v/1000)) + 'K' : fmtN.format(v); }

function showTip(lines, x, y){
  tip.textContent = '';
  lines.forEach(function(l, i){
    var n = document.createElement(i === 0 ? 'b' : 'div');
    if (l.key){ var k = document.createElement('span'); k.className = 'k'; n.appendChild(k); }
    n.appendChild(document.createTextNode(l.text));
    tip.appendChild(n);
  });
  tip.hidden = false;
  var w = tip.offsetWidth, h = tip.offsetHeight;
  var left = x + 14, top = y - h - 12;
  if (left + w > window.innerWidth - 8) left = x - w - 14;
  if (left < 8) left = 8;
  if (top < 8) top = y + 16;
  tip.style.left = left + 'px'; tip.style.top = top + 'px';
}
function hideTip(){ tip.hidden = true; }

function axisY(g, max, x0, x1, y, h){
  var step = niceStep(max, 4), top = Math.ceil(max / step) * step;
  var grid = el('g', {'class':'grid'}, g);
  for (var v = 0; v <= top + 1e-9; v += step){
    var yy = y + h - v / top * h;
    if (v > 0) el('line', {x1:x0, x2:x1, y1:yy, y2:yy}, grid);
    txt(g, x0 - 8, yy + 4, compact(v), {'text-anchor':'end'});
  }
  el('line', {'class':'base', x1:x0, x2:x1, y1:y + h, y2:y + h}, g);
  return top;
}

function timeline(){
  var box = document.getElementById('chart-timeline');
  if (!box || !D.hourly.values.length) return;
  var W = box.clientWidth, H = box.clientHeight;
  box.textContent = '';
  var svg = el('svg', {viewBox:'0 0 ' + W + ' ' + H, 'aria-hidden':'true'}, box);
  var vals = D.hourly.values, n = vals.length, t0 = D.hourly.start, t1 = t0 + n * HOUR;
  var narrow = W < 520;
  var incs = D.incidents.slice().sort(function(a, b){ return a.start - b.start; });
  var L = narrow ? 44 : 56, R = 12, B = 30;
  // marker rows above the plot; overlapping markers move to the next row
  var rowsEnd = [], markers = [];
  var plotW = W - L - R;
  function X(ms){ return L + (ms - t0) / (t1 - t0) * plotW; }
  incs.forEach(function(inc){
    var x = X(inc.start), label = inc.short, wEst = 18 + label.length * 7.2;
    var flip = x + wEst > W - 2;            // no room on the right: label goes left of the glyph
    var x0 = flip ? x - wEst + 12 : x - 4, x1 = flip ? x + 14 : x + wEst;
    var row = 0;
    while (rowsEnd[row] !== undefined && rowsEnd[row] > x0) row++;
    rowsEnd[row] = x1 + 4;
    markers.push({inc:inc, x:x, row:row, w:wEst, flip:flip});
  });
  var rows = Math.max(1, rowsEnd.length), T = 10 + rows * 22;
  var h = H - T - B;
  var max = Math.max.apply(null, vals) || 1;
  var g = el('g', {}, svg);
  var top = axisY(g, max, L, W - R, T, h);
  function Y(v){ return T + h - v / top * h; }
  // incident bands (behind the data)
  markers.forEach(function(m){
    var xa = X(m.inc.start), xb = Math.max(xa + 3, X(m.inc.end));
    el('rect', {'class':'band sev-fill-' + m.inc.sev, x:xa, y:T, width:xb - xa, height:h}, g);
  });
  // day ticks
  var firstDay = Math.ceil(t0 / (24 * HOUR)) * 24 * HOUR;
  var everyN = narrow ? 2 : 1;
  for (var d = firstDay, k = 0; d <= t1; d += 24 * HOUR, k++){
    var xd = X(d);
    el('line', {'class':'base', x1:xd, x2:xd, y1:T + h, y2:T + h + 5}, g);
    if (k % everyN === 0 && xd < W - 40) txt(g, xd + 4, T + h + 19, fmtDay.format(new Date(d)));
  }
  // area + line, one point per hour (centre of the hour)
  var pts = vals.map(function(v, i){ return [X(t0 + (i + 0.5) * HOUR), Y(v)]; });
  var dLine = pts.map(function(p, i){ return (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1); }).join('');
  el('path', {'class':'area', d: dLine + 'L' + pts[n-1][0].toFixed(1) + ' ' + (T + h) + 'L' + pts[0][0].toFixed(1) + ' ' + (T + h) + 'Z'}, g);
  el('path', {'class':'lineS', d:dLine}, g);
  // peak label (one selective direct label)
  var pi = vals.indexOf(max);
  var lx = pts[pi][0], anchor = lx > W - 120 ? 'end' : 'start';
  txt(g, lx + (anchor === 'end' ? -8 : 8), pts[pi][1] + 4, fmtN.format(max), {'text-anchor':anchor, style:'fill:var(--ink)'});
  // markers
  markers.forEach(function(m){
    var y = 8 + m.row * 22;
    var a = el('g', {'class':'mk', tabindex:'0', role:'link', 'aria-label': m.inc.title + ', ' + D.t.sev[m.inc.sev]}, svg);
    el('rect', {'class':'mk-hit', x:m.flip ? m.x - m.w + 10 : m.x - 4, y:y - 4, width:m.w + 6, height:20, rx:3}, a);
    el('path', {d:SHAPES[m.inc.sev], 'class':'sev-fill-' + m.inc.sev, transform:'translate(' + m.x + ',' + y + ')'}, a);
    if (m.flip) txt(a, m.x - 4, y + 10, m.inc.short, {'text-anchor':'end'});
    else txt(a, m.x + 16, y + 10, m.inc.short);
    el('line', {x1:m.x + 6, x2:m.x + 6, y1:y + 13, y2:T, stroke:'var(--axis)', 'stroke-width':1}, a);
    function on(ev){
      var r = box.getBoundingClientRect();
      var cx = ev && ev.clientX ? ev.clientX : r.left + m.x, cy = ev && ev.clientY ? ev.clientY : r.top + y;
      showTip([{text:m.inc.title}, {text:D.t.sev[m.inc.sev]}, {text:fmtDT.format(new Date(m.inc.start)) + '–' + fmtHM.format(new Date(m.inc.end))}]
        .concat(m.inc.ips.length ? [{text:m.inc.ips.join(', ')}] : []), cx, cy);
    }
    a.addEventListener('pointerenter', on); a.addEventListener('pointermove', on);
    a.addEventListener('pointerleave', hideTip); a.addEventListener('focus', function(){ on(); }); a.addEventListener('blur', hideTip);
    a.addEventListener('click', function(){ location.hash = m.inc.id; });
    a.addEventListener('keydown', function(ev){ if (ev.key === 'Enter') location.hash = m.inc.id; });
  });
  // crosshair layer
  var xh = el('line', {'class':'xh', y1:T, y2:T + h, visibility:'hidden'}, svg);
  var dot = el('circle', {'class':'dot', r:4.5, visibility:'hidden'}, svg);
  var hit = el('rect', {x:L, y:T, width:plotW, height:h, fill:'transparent'}, svg);
  function move(ev){
    var r = svg.getBoundingClientRect(), x = ev.clientX - r.left;
    var i = Math.max(0, Math.min(n - 1, Math.floor((x - L) / plotW * n)));
    var p = pts[i];
    xh.setAttribute('x1', p[0]); xh.setAttribute('x2', p[0]); xh.setAttribute('visibility', 'visible');
    dot.setAttribute('cx', p[0]); dot.setAttribute('cy', p[1]); dot.setAttribute('visibility', 'visible');
    var ts = t0 + i * HOUR;
    showTip([{text:fmtN.format(vals[i]) + ' ' + D.t.requests}, {text:fmtDT.format(new Date(ts)) + '–' + fmtHM.format(new Date(ts + HOUR))},
             {text:D.t.errors + ': ' + fmtN.format(D.hourly.errors[i])}], ev.clientX, ev.clientY);
  }
  hit.addEventListener('pointermove', move);
  hit.addEventListener('pointerleave', function(){ xh.setAttribute('visibility','hidden'); dot.setAttribute('visibility','hidden'); hideTip(); });
}

function spike(){
  var box = document.getElementById('chart-spike');
  if (!box || !D.spike) return;
  var W = box.clientWidth, H = box.clientHeight;
  box.textContent = '';
  var svg = el('svg', {viewBox:'0 0 ' + W + ' ' + H, 'aria-hidden':'true'}, box);
  var S = D.spike, vals = S.values, n = vals.length, narrow = W < 520;
  var L = narrow ? 44 : 56, R = narrow ? 12 : 120, T = 14, B = 30, h = H - T - B, plotW = W - L - R;
  var g = el('g', {}, svg);
  var max = Math.max.apply(null, vals) || 1;
  var top = axisY(g, max, L, W - R, T, h);
  function Y(v){ return T + h - v / top * h; }
  var slot = plotW / n, bw = Math.max(1, Math.min(24, slot - 2));
  var bars = [];
  vals.forEach(function(v, i){
    var ms = S.start + i * MIN, hot = ms >= S.from && ms < S.to;
    var x = L + i * slot + (slot - bw) / 2, y = Y(v), hh = T + h - y;
    var r = Math.min(4, bw / 2, hh);
    var d = 'M' + x + ' ' + (T + h) + 'V' + (y + r) + 'Q' + x + ' ' + y + ' ' + (x + r) + ' ' + y + 'H' + (x + bw - r) +
            'Q' + (x + bw) + ' ' + y + ' ' + (x + bw) + ' ' + (y + r) + 'V' + (T + h) + 'Z';
    bars.push(el('path', {'class':'col' + (hot ? ' hot' : ''), d: v > 0 ? d : ''}, g));
  });
  // baseline reference (rolling median), dashed, named at its end
  var dRef = S.base.map(function(b, i){ return (i ? 'L' : 'M') + (L + (i + 0.5) * slot).toFixed(1) + ' ' + Y(b).toFixed(1); }).join('');
  el('path', {'class':'ref', d:dRef}, g);
  var lastB = S.base[S.base.length - 1];
  if (!narrow) txt(g, W - R + 8, Y(lastB) + 4, D.t.baseline + ' ' + fmtN.format(Math.round(lastB)));
  // time ticks every 15 minutes
  for (var i = 0; i < n; i++){
    var ms = S.start + i * MIN;
    if (new Date(ms).getUTCMinutes() % (narrow ? 30 : 15) === 0){
      var x = L + (i + 0.5) * slot;
      el('line', {'class':'base', x1:x, x2:x, y1:T + h, y2:T + h + 5}, g);
      txt(g, x, T + h + 19, fmtHM.format(new Date(ms)), {'text-anchor':'middle'});
    }
  }
  var pi = vals.indexOf(max);
  txt(g, L + (pi + 0.5) * slot + bw / 2 + 6, Y(max) + 10, fmtN.format(max) + D.t.perMin, {style:'fill:var(--ink)'});
  var hit = el('rect', {x:L, y:T, width:plotW, height:h, fill:'transparent'}, svg);
  var prev = null;
  hit.addEventListener('pointermove', function(ev){
    var r = svg.getBoundingClientRect(), i = Math.max(0, Math.min(n - 1, Math.floor((ev.clientX - r.left - L) / slot)));
    if (prev) prev.classList.remove('on');
    prev = bars[i]; prev.classList.add('on');
    var ms = S.start + i * MIN;
    showTip([{text:fmtN.format(vals[i]) + ' ' + D.t.requests}, {text:fmtDT.format(new Date(ms))},
             {text:D.t.baseline + ': ' + fmtN.format(S.base[i])}], ev.clientX, ev.clientY);
  });
  hit.addEventListener('pointerleave', function(){ if (prev) prev.classList.remove('on'); hideTip(); });
}

function tabs(){
  document.querySelectorAll('[data-tabs]').forEach(function(root){
    var btns = root.querySelectorAll('[role=tab]');
    btns.forEach(function(b, i){
      b.addEventListener('click', function(){ select(i); });
      b.addEventListener('keydown', function(ev){
        if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft'){
          var j = (i + (ev.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length; select(j); btns[j].focus();
        }
      });
    });
    function select(i){
      btns.forEach(function(b, j){
        b.setAttribute('aria-selected', String(i === j)); b.tabIndex = i === j ? 0 : -1;
        document.getElementById(b.getAttribute('aria-controls')).hidden = i !== j;
      });
    }
    var copy = root.querySelector('[data-copy]');
    if (copy) copy.addEventListener('click', function(){
      var pane = root.querySelector('[role=tabpanel]:not([hidden])');
      var flash = function(text){ copy.textContent = text; setTimeout(function(){ copy.textContent = copy.dataset.label; }, 1600); };
      var manual = function(){   // no clipboard access (old browser, blocked permission): select the text instead
        var range = document.createRange(); range.selectNodeContents(pane);
        var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range);
        flash(copy.dataset.manual);
      };
      if (navigator.clipboard) navigator.clipboard.writeText(pane.textContent).then(function(){ flash(copy.dataset.done); }, manual);
      else manual();
    });
  });
}

function draw(){ timeline(); spike(); }
draw(); tabs();
var raf;
window.addEventListener('resize', function(){ cancelAnimationFrame(raf); raf = requestAnimationFrame(draw); });
if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw);
})();
"""
