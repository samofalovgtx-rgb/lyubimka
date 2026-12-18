"""Разбор HAR из DevTools: где у сайта лента (WS или XHR) и как она выглядит.

Chrome: F12 → Network → обновить страницу → подождать 30–60 с →
правый клик по списку → «Save all as HAR (sanitized)». В HAR от Chrome
есть и сообщения WebSocket (_webSocketMessages).

Печатаются только адреса и вычищенные образцы сообщений: cookies и
заголовки не выводятся и никуда не сохраняются.
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .scrub import Scrubber
from .sources.replay import open_text

_DROPISH = re.compile(r'"(price|cost|amount)"\s*:', re.I)
_ITEMISH = re.compile(r'"(item|skin|weapon|market_hash_name|market_name|asset|drop|winner_item)', re.I)


@dataclass
class WSConn:
    url: str
    sent: list[str] = field(default_factory=list)
    received: list[tuple[float, str]] = field(default_factory=list)

    @property
    def dropish(self) -> int:
        return sum(1 for _, d in self.received if _DROPISH.search(d) and _ITEMISH.search(d))


@dataclass
class XHR:
    url: str
    method: str
    status: int
    size: int
    sample: str


def _safe_url(url: str) -> str:
    """Адрес без query-параметров с токенами."""
    u = urlsplit(url)
    q = "&".join(p for p in u.query.split("&") if p and not re.search(r"(token|key|auth|sign|session|sid)=", p, re.I))
    return f"{u.scheme}://{u.netloc}{u.path}" + (f"?{q}" if q else "")


def load_har(path: str | Path) -> tuple[list[WSConn], list[XHR]]:
    with open_text(path) as f:
        har = json.load(f)
    ws: list[WSConn] = []
    xhr: list[XHR] = []
    for e in har.get("log", {}).get("entries", []):
        req, resp = e.get("request", {}), e.get("response", {})
        url = req.get("url", "")
        rtype = e.get("_resourceType", "")
        msgs = e.get("_webSocketMessages")
        if msgs is not None or url.startswith(("ws://", "wss://")):
            c = WSConn(_safe_url(url))
            for m in msgs or []:
                data = m.get("data", "")
                if m.get("opcode") == 2:
                    data = "b64:" + data
                if m.get("type") == "send":
                    c.sent.append(data)
                else:
                    c.received.append((float(m.get("time", 0)), data))
            ws.append(c)
            continue
        content = resp.get("content", {}) or {}
        mime = content.get("mimeType", "") or ""
        if rtype in ("xhr", "fetch") or "json" in mime:
            text = content.get("text") or ""
            if content.get("encoding") == "base64":
                try:
                    text = base64.b64decode(text).decode("utf-8", "replace")
                except ValueError:
                    text = ""
            xhr.append(XHR(_safe_url(url), req.get("method", "GET"), int(resp.get("status", 0)),
                           int(content.get("size", len(text)) or 0), text))
    return ws, xhr


def summarize(path: str | Path, cfg: dict, console) -> None:
    scrub = Scrubber(cfg)
    ws, xhr = load_har(path)
    console.rule("WebSocket")
    if not ws:
        console.print("WS-соединений нет (или HAR сохранён не из Chrome)")
    for c in sorted(ws, key=lambda c: -c.dropish):
        console.print(f"[bold]{c.url}[/]  получено {len(c.received)}, отправлено {len(c.sent)}, "
                      f"[green]похожих на дропы {c.dropish}[/]")
        for s in c.sent[:6]:
            console.print(f"  [cyan]→[/] {scrub.scrub_text(s)[:300]}")
        shown = 0
        for _, d in c.received:
            if _DROPISH.search(d) and _ITEMISH.search(d) and shown < 2:
                console.print(f"  [yellow]←[/] {scrub.scrub_text(d)[:700]}")
                shown += 1
        if not shown:
            for _, d in c.received[:2]:
                console.print(f"  [dim]← {scrub.scrub_text(d)[:300]}[/]")
    console.rule("XHR / fetch с похожими на дропы ответами")
    hits = [x for x in xhr if _DROPISH.search(x.sample) and _ITEMISH.search(x.sample)]
    if not hits:
        console.print("нет")
    for x in hits[:15]:
        console.print(f"[bold]{x.method} {x.url}[/]  HTTP {x.status}, {x.size} Б\n  [dim]{scrub.scrub_text(x.sample)[:500]}[/]")


def to_fixture(path: str | Path, cfg: dict, url_part: str, out: str | Path) -> int:
    scrub = Scrubber(cfg)
    ws, _ = load_har(path)
    conns = [c for c in ws if url_part in c.url]
    if not conns:
        raise SystemExit(f"в HAR нет WS с '{url_part}' в адресе")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open_text(out, "wt") as f:
        f.write(json.dumps({"meta": {"site": cfg["name"], "source_type": "ws", "url": conns[0].url,
                                     "from": "har", "scrubbed": True}}, ensure_ascii=False) + "\n")
        for c in conns:
            for t, d in c.received:
                f.write(json.dumps({"t": round(t, 3), "d": scrub.scrub_text(d)}, ensure_ascii=False) + "\n")
                n += 1
    return n
