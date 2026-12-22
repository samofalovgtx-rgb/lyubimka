"""Dark, self-contained HTML report. Header values come from remote servers, so every one of
them goes through html.escape; the page has no external scripts (fonts only, with fallbacks)."""
from __future__ import annotations

import html
from datetime import datetime
from typing import Sequence

from . import __version__
from .core import UrlReport
from .i18n import T

FONTS = ("https://fonts.googleapis.com/css2?family=Geist+Mono:wght@400;500;600;700"
         "&family=Golos+Text:wght@400;500;600&display=swap")

ICONS = {  # 12x12, paired with a word in every place they appear
    "pass": '<path d="M2 6.4l2.6 2.6L10 3.4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    "warn": '<path d="M6 1.5v6M6 10.2v.3" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>',
    "fail": '<path d="M2.6 2.6l6.8 6.8M9.4 2.6L2.6 9.4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    "info": '<path d="M6 5.2v4.6M6 2.2v.3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
}

e = html.escape


def pill(status: str, t: T) -> str:
    return (f'<span class="st st-{status}"><svg viewBox="0 0 12 12" aria-hidden="true">{ICONS[status]}</svg>'
            f'{e(t("st_" + status))}</span>')


def _slug(i: int) -> str:
    return f"target-{i + 1}"


def _overview(i: int, r: UrlReport, t: T) -> str:
    if not r.ok:
        return (f'<a class="ov ov-err" href="#{_slug(i)}"><span class="gl gl-na" aria-hidden="true">?</span>'
                f'<span class="ov-body"><span class="ov-url">{e(r.url)}</span>'
                f'<span class="ov-meta">{e(t("unreachable"))}</span></span></a>')
    c = r.counts()
    counts = "".join(
        f'<span class="cnt cnt-{s}" title="{e(t("st_" + s))}"><svg viewBox="0 0 12 12" aria-hidden="true">{ICONS[s]}</svg>'
        f'{c[s]}<span class="vh"> {e(t("st_" + s))}</span></span>' for s in ("pass", "warn", "fail"))
    final = r.result.final_url if r.result.final_url != r.url else ""
    return (
        f'<a class="ov" href="#{_slug(i)}" aria-label="{e(r.url)}: {e(t("grade"))} {r.grade}, {r.score}/100">'
        f'<span class="gl gl-{r.grade}" aria-hidden="true">{r.grade}</span>'
        f'<span class="ov-body"><span class="ov-url">{e(r.url)}</span>'
        f'{f"<span class=ov-final>→ {e(final)}</span>" if final else ""}'
        f'<span class="meter" aria-hidden="true"><span class="fill gf-{r.grade}" style="width:{r.score}%"></span></span>'
        f'<span class="ov-meta"><b>{r.score}</b>/100 <span class="counts">{counts}</span></span></span></a>')


def _section(i: int, r: UrlReport, t: T) -> str:
    head = f'<h2 id="{_slug(i)}-h"><span class="h-url">{e(r.url)}</span></h2>'
    if not r.ok:
        return (f'<section class="target" id="{_slug(i)}" aria-labelledby="{_slug(i)}-h">{head}'
                f'<p class="err">{e(t("error", err=t.note(r.result.error_note)))}</p></section>')
    chain = []
    for h in r.result.chain:
        chain.append(f'<li><code>{e(h.url)}</code><span class="code c{str(h.status)[0]}">{h.status}</span></li>')
    rows = []
    for c in r.checks:
        notes = "".join(f"<li>{e(n)}</li>" for n in t.notes(c))
        value = (f'<code>{e(c.value)}</code>' if c.value else f'<span class="none">{e(t("not_set"))}</span>')
        pts = f"{c.points}/{c.max_points}" if c.max_points else "–"
        rows.append(
            f'<li class="row row-{c.status}">{pill(c.status, t)}'
            f'<div class="what"><h3>{e(t("c_" + c.id))}</h3><ul class="notes">{notes}</ul></div>'
            f'<div class="val">{value}</div><div class="pts"><span class="vh">{e(t("col_points"))}: </span>{pts}</div></li>')
    tabs_id = _slug(i)
    needs_fix = any(c.status != "pass" and c.max_points for c in r.checks)
    fix = (
        f'<div class="fix"><h3 class="fix-h">{e(t("fix"))}</h3><p class="note">{e(t("fix_note"))}</p>'
        '<div class="tabs" data-tabs><div class="tablist" role="tablist">'
        f'<button role="tab" id="{tabs_id}-tn" aria-controls="{tabs_id}-pn" aria-selected="true">nginx</button>'
        f'<button role="tab" id="{tabs_id}-ta" aria-controls="{tabs_id}-pa" aria-selected="false" tabindex="-1">Apache</button>'
        f'<button class="copy" type="button" data-copy data-label="{e(t("copy"))}" data-done="{e(t("copied"))}">{e(t("copy"))}</button></div>'
        f'<pre role="tabpanel" id="{tabs_id}-pn" aria-labelledby="{tabs_id}-tn" tabindex="0"><code>{e(r.nginx)}</code></pre>'
        f'<pre role="tabpanel" id="{tabs_id}-pa" aria-labelledby="{tabs_id}-ta" tabindex="0" hidden><code>{e(r.apache)}</code></pre>'
        '</div></div>') if needs_fix else (
        f'<div class="fix"><h3 class="fix-h">{e(t("fix"))}</h3><p class="note ok-note">'
        f'<svg viewBox="0 0 12 12" aria-hidden="true">{ICONS["pass"]}</svg>{e(t("no_fix"))}</p></div>')
    c = r.counts()
    return (
        f'<section class="target" id="{_slug(i)}" aria-labelledby="{_slug(i)}-h">'
        f'<div class="t-head"><span class="gl gl-sm gl-{r.grade}" aria-hidden="true">{r.grade}</span>'
        f'<div class="t-title">{head}<p class="t-meta"><span>{e(t("grade"))} <b>{r.grade}</b></span>'
        f'<span>{e(t("score"))} <b>{r.score}</b>/100</span><span>{e(t("status"))} <b>{r.result.status}</b></span>'
        f'<span>{e(t("time"))} <b>{r.result.elapsed_ms}</b> {e(t("ms"))}</span>'
        f'<span>{e(t("counts", p=c["pass"], w=c["warn"], f=c["fail"]))}</span></p></div></div>'
        f'<div class="chain"><h3>{e(t("chain"))}</h3><ol>{"".join(chain)}</ol></div>'
        f'<h3 class="checks-h">{e(t("checks"))}</h3>'
        f'<div class="cols" aria-hidden="true"><span>{e(t("col_status"))}</span><span>{e(t("col_check"))}</span>'
        f'<span>{e(t("col_value"))}</span><span>{e(t("col_points"))}</span></div>'
        f'<ol class="rows">{"".join(rows)}</ol>{fix}</section>')


def render(reports: Sequence[UrlReport], t: T, now: datetime, command: str = "", demo: bool = False) -> str:
    overview = "".join(_overview(i, r, t) for i, r in enumerate(reports))
    sections = "".join(_section(i, r, t) for i, r in enumerate(reports))
    cmd = command or "python scan.py " + " ".join(r.url for r in reports)
    demo_note = f'<p class="demo"><span class="tag">{e(t("demo_tag"))}</span>{e(t("demo_note"))}</p>' if demo else ""
    return f"""<!doctype html>
<html lang="{t.lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="generator" content="hdrscan {__version__}">
<title>{e(t("html_title"))}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style>
</head>
<body>
<header class="top">
  <div class="wrap top-row">
    <span class="brand">hdrscan<span class="cursor" aria-hidden="true"></span></span>
    <span class="ver">{e(__version__)}</span>
    <span class="gen">{e(t("generated", when=now.strftime("%Y-%m-%d %H:%M"), ver=__version__))}</span>
  </div>
  <div class="wrap"><pre class="cmd"><span class="prompt" aria-hidden="true">$ </span>{e(cmd)}</pre></div>
</header>
<main class="wrap">
  <div class="intro">
    <h1>{e(t("html_title"))}</h1>
    <p class="lead">{e(t("html_lead", n=len(reports)))}</p>
    {demo_note}
    <p class="consent"><svg viewBox="0 0 12 12" aria-hidden="true">{ICONS["warn"]}</svg>{e(t("consent"))}</p>
  </div>
  <nav class="overview" aria-label="{e(t("nav"))}">{overview}</nav>
  <p class="scale">{e(t("scale"))}</p>
  {sections}
</main>
<footer class="wrap foot"><p>{e(t("consent"))}</p></footer>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
:root{
  --bg:#0b0a10; --panel:#12111a; --panel-2:#181722; --line:#24222f; --axis:#34314a;
  --ink:#eceaf5; --ink-2:#a9a5c4; --ink-3:#8a86a8; --accent:#b39dff;
  --pass:#5fd4b8; --warn:#f2b84b; --fail:#ff6b6b;
  --gA:#5fd4b8; --gB:#a5d86e; --gC:#f2b84b; --gD:#ff9a5c; --gF:#ff6b6b;
  --mono:"Geist Mono", ui-monospace, "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace;
  --sans:"Golos Text", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color-scheme:dark;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);
  background-image:linear-gradient(var(--bg),rgba(11,10,16,0) 340px),repeating-linear-gradient(0deg,rgba(179,157,255,.025) 0 1px,transparent 1px 4px)}
.wrap{max-width:1280px;margin:0 auto;padding-left:32px;padding-right:32px}
code,pre{font-family:var(--mono)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:2px}
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

.top{border-bottom:1px solid var(--line)}
.top-row{display:flex;align-items:baseline;gap:14px;padding-top:16px;padding-bottom:6px;flex-wrap:wrap}
.brand{font:700 20px/1 var(--mono);letter-spacing:-.02em}
.cursor{display:inline-block;width:.55em;height:.95em;margin-left:3px;background:var(--accent);vertical-align:-2px}
.ver{font:400 12px var(--mono);color:var(--ink-3)}
.gen{margin-left:auto;font:400 12px var(--mono);color:var(--ink-3)}
.cmd{margin:0;padding:8px 0 14px;font:400 13px/1.5 var(--mono);color:var(--ink-2);white-space:pre-wrap;overflow-wrap:anywhere}
.prompt{color:var(--accent)}

.intro{padding:30px 0 0;max-width:76ch}
h1{margin:0;font:600 34px/1.1 var(--mono);letter-spacing:-.03em}
.lead{margin:12px 0 0;color:var(--ink-2);font-size:16px}
.consent{display:flex;gap:10px;align-items:baseline;margin:14px 0 0;font-size:14px;color:var(--ink)}
.consent svg{flex:none;width:12px;height:12px;color:var(--warn);transform:translateY(1px)}
.demo{display:flex;gap:10px;align-items:baseline;margin:14px 0 0;font-size:14px;color:var(--ink-2)}
.tag{flex:none;font:600 11px/1 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--warn);
  border:1px solid rgba(242,184,75,.5);border-radius:3px;padding:4px 7px}

.overview{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px;margin-top:26px}
.ov{display:flex;gap:20px;align-items:center;padding:18px 20px;background:var(--panel);border:1px solid var(--line);
  border-radius:6px;color:inherit;text-decoration:none;min-width:0}
.ov:hover{border-color:var(--axis)}
.gl{flex:none;display:grid;place-items:center;width:92px;height:92px;border:2px solid currentColor;border-radius:6px;
  font:700 60px/1 var(--mono);letter-spacing:-.04em;background:rgba(255,255,255,.015)}
.gl-sm{width:56px;height:56px;font-size:34px;border-radius:5px}
.gl-A{color:var(--gA)} .gl-B{color:var(--gB)} .gl-C{color:var(--gC)} .gl-D{color:var(--gD)} .gl-F{color:var(--gF)} .gl-na{color:var(--ink-3)}
.ov-body{display:grid;gap:6px;min-width:0;flex:1}
.ov-url{font:500 15px var(--mono);overflow-wrap:anywhere}
.ov-final{font:400 13px var(--mono);color:var(--ink-2);overflow-wrap:anywhere}
.ov-meta{font:400 13px var(--mono);color:var(--ink-2);display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.ov-meta b{font-size:20px;font-weight:600;color:var(--ink)}
.counts{display:inline-flex;gap:12px;margin-left:auto}
.cnt{display:inline-flex;align-items:center;gap:4px;color:var(--ink)}
.cnt svg{width:12px;height:12px}
.cnt-pass svg{color:var(--pass)} .cnt-warn svg{color:var(--warn)} .cnt-fail svg{color:var(--fail)}
.meter{display:block;height:6px;border-radius:3px;background:var(--panel-2);overflow:hidden}
.fill{display:block;height:100%;border-radius:0 3px 3px 0;min-width:3px}
.gf-A{background:var(--gA)} .gf-B{background:var(--gB)} .gf-C{background:var(--gC)} .gf-D{background:var(--gD)} .gf-F{background:var(--gF)}
.scale{margin:12px 0 0;font-size:13px;color:var(--ink-3)}

.target{margin-top:36px;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:24px 26px 26px}
.t-head{display:flex;gap:18px;align-items:center}
.t-title{min-width:0}
h2{margin:0;font:600 20px/1.3 var(--mono);letter-spacing:-.02em;overflow-wrap:anywhere}
.t-meta{display:flex;flex-wrap:wrap;gap:6px 20px;margin:6px 0 0;font:400 13px var(--mono);color:var(--ink-2)}
.t-meta b{color:var(--ink);font-weight:600}
.err{color:var(--fail);font-family:var(--mono);margin:12px 0 0;overflow-wrap:anywhere}
h3{margin:0}
.chain{margin-top:20px}
.chain h3,.checks-h,.fix-h{font:600 13px var(--sans);color:var(--ink-2);letter-spacing:.01em}
.chain ol{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.chain li{display:inline-flex;align-items:center;gap:8px;font-size:13px}
.chain li+li::before{content:"→";color:var(--ink-3);margin-right:2px}
.chain code{color:var(--ink);overflow-wrap:anywhere}
.code{font:600 12px var(--mono);padding:2px 6px;border-radius:3px;border:1px solid var(--axis);color:var(--ink)}
.code.c3{color:var(--accent);border-color:rgba(179,157,255,.45)}

.checks-h{margin-top:24px}
.cols{display:grid;grid-template-columns:118px minmax(0,1fr) minmax(0,1.15fr) 56px;gap:16px;padding:8px 0;
  border-bottom:1px solid var(--axis);font:500 12px var(--sans);color:var(--ink-3)}
.cols span:last-child{text-align:right}
.rows{list-style:none;margin:0;padding:0}
.row{display:grid;grid-template-columns:118px minmax(0,1fr) minmax(0,1.15fr) 56px;gap:16px;padding:14px 0;border-bottom:1px solid var(--line);align-items:start}
.row h3{font:600 15px/1.35 var(--sans)}
.notes{margin:4px 0 0;padding:0;list-style:none;color:var(--ink-2);font-size:14px;line-height:1.5}
.notes li+li{margin-top:2px}
.val code{display:block;font-size:12.5px;line-height:1.55;color:var(--ink);background:var(--bg);border:1px solid var(--line);
  border-radius:4px;padding:6px 9px;overflow-wrap:anywhere;white-space:pre-wrap}
.val .none{font:400 12.5px var(--mono);color:var(--ink-3)}
.pts{font:500 13px var(--mono);text-align:right;padding-top:2px;font-variant-numeric:tabular-nums}
.st{display:inline-flex;align-items:center;gap:6px;font:600 12px/1 var(--mono);padding:5px 9px 5px 7px;border-radius:4px;border:1px solid;width:max-content}
.st svg{width:12px;height:12px;flex:none}
.st-pass{color:var(--pass);border-color:rgba(95,212,184,.45);background:rgba(95,212,184,.07)}
.st-warn{color:var(--warn);border-color:rgba(242,184,75,.5);background:rgba(242,184,75,.07)}
.st-fail{color:#1d0909;border-color:var(--fail);background:var(--fail)}
.st-info{color:var(--ink-2);border-color:var(--axis)}

.fix{margin-top:26px}
.note{margin:4px 0 12px;color:var(--ink-2);font-size:14px;max-width:80ch}
.ok-note{display:flex;gap:8px;align-items:center;color:var(--ink);margin-bottom:0}
.ok-note svg{width:12px;height:12px;color:var(--pass);flex:none}
.tabs{border:1px solid var(--line);border-radius:6px;background:var(--bg)}
.tablist{display:flex;gap:2px;border-bottom:1px solid var(--line);padding:6px 6px 0}
.tablist button{font:500 13px var(--mono);background:none;border:0;color:var(--ink-2);padding:8px 12px;border-bottom:2px solid transparent;cursor:pointer}
.tablist button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent)}
.tablist .copy{margin-left:auto;border:1px solid var(--axis);border-radius:4px;margin-bottom:6px;padding:6px 12px;color:var(--ink)}
.tablist .copy:hover{border-color:var(--accent)}
.tabs pre{margin:0;padding:14px 16px;overflow-x:auto;font:400 12.5px/1.65 var(--mono);color:var(--ink);white-space:pre-wrap;overflow-wrap:anywhere}

.foot{padding-top:28px;padding-bottom:40px;color:var(--ink-3);font-size:13px}

@media (max-width:900px){
  .cols{display:none}
  .row{grid-template-columns:minmax(0,1fr) auto;grid-template-areas:"st pts" "what what" "val val";gap:8px}
  .row>.st{grid-area:st} .row>.pts{grid-area:pts} .row>.what{grid-area:what} .row>.val{grid-area:val}
}
@media (max-width:640px){
  .wrap{padding-left:16px;padding-right:16px}
  .top-row{gap:10px;padding-top:14px}
  .gen{margin-left:0;flex-basis:100%;font-size:11px}
  .cmd{font-size:12px;padding-bottom:12px}
  h1{font-size:26px}
  .intro{padding-top:24px}
  .lead{font-size:15px}
  .overview{grid-template-columns:minmax(0,1fr)}
  .ov{gap:14px;padding:14px}
  .gl{width:68px;height:68px;font-size:44px}
  .counts{margin-left:14px}
  .target{padding:18px 14px 20px;margin-top:28px}
  .gl-sm{width:46px;height:46px;font-size:28px}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
@media (forced-colors:active){.fill,.cursor{background:CanvasText}.st,.gl{border-color:CanvasText}}
"""

JS = r"""
(function(){
'use strict';
document.querySelectorAll('[data-tabs]').forEach(function(root){
  var btns = root.querySelectorAll('[role=tab]');
  function select(i){
    btns.forEach(function(b, j){
      b.setAttribute('aria-selected', String(i === j)); b.tabIndex = i === j ? 0 : -1;
      document.getElementById(b.getAttribute('aria-controls')).hidden = i !== j;
    });
  }
  btns.forEach(function(b, i){
    b.addEventListener('click', function(){ select(i); });
    b.addEventListener('keydown', function(ev){
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft'){
        var j = (i + (ev.key === 'ArrowRight' ? 1 : btns.length - 1)) % btns.length; select(j); btns[j].focus();
      }
    });
  });
  var copy = root.querySelector('[data-copy]');
  if (copy) copy.addEventListener('click', function(){
    var pane = root.querySelector('[role=tabpanel]:not([hidden])');
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(pane.textContent).then(function(){
      copy.textContent = copy.dataset.done;
      setTimeout(function(){ copy.textContent = copy.dataset.label; }, 1600);
    }, function(){});
  });
});
})();
"""
