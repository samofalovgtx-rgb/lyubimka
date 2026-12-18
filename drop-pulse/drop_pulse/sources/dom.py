"""DOM-режим (крайний случай): Playwright открывает страницу и следит за блоком ленты.

По умолчанию браузер видимый (headless: false). Если сайт показывает проверку
(Cloudflare и т.п.), программа её не обходит: пройти её может только сам
пользователь в открытом окне, как при обычном заходе на сайт.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncIterator

from ..model import RawMessage
from .base import Backoff, SourceError, log

OBSERVER_JS = """
(cfg) => {
  const root = document.querySelector(cfg.container);
  if (!root) return false;
  const pick = (el, spec) => {
    if (!spec) return null;
    const [sel, attr] = spec.split('@');
    const t = sel ? el.querySelector(sel) : el;
    if (!t) return null;
    if (attr) return t.getAttribute(attr);
    return (t.textContent || '').trim();
  };
  const emit = (el) => {
    const data = {};
    for (const [k, spec] of Object.entries(cfg.fields)) data[k] = pick(el, spec);
    window.__dp_emit(JSON.stringify({event: 'dom', data}));
  };
  const obs = new MutationObserver((muts) => {
    for (const m of muts) for (const n of m.addedNodes) {
      if (n.nodeType !== 1) continue;
      if (!cfg.item || n.matches(cfg.item)) emit(n);
      else n.querySelectorAll(cfg.item).forEach(emit);
    }
  });
  obs.observe(root, {childList: true, subtree: !!cfg.subtree});
  return true;
}
"""


class DOMSource:
    def __init__(self, cfg: dict):
        s = cfg["source"]
        self.url = s.get("url") or cfg.get("url")
        if not self.url or not s.get("container"):
            raise SourceError("для dom нужны source.url и source.container")
        self.js_cfg = {
            "container": s["container"],
            "item": s.get("item"),
            "fields": dict(s.get("fields") or {}),
            "subtree": bool(s.get("subtree", False)),
        }
        self.headless = bool(s.get("headless", False))
        self.executable_path = s.get("executable_path")
        self.reload_every = float(s.get("reload_every", 3600))
        self.connected = False
        self.reconnects = 0
        self.last_message_at: float | None = None

    async def messages(self) -> AsyncIterator[RawMessage]:
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:  # pragma: no cover
            raise SourceError("DOM-режим требует: pip install playwright && playwright install chromium") from e
        q: asyncio.Queue[str] = asyncio.Queue()
        backoff = Backoff(start=5, cap=120)
        async with async_playwright() as p:
            kw = {"headless": self.headless}
            if self.executable_path:
                kw["executable_path"] = self.executable_path
            browser = await p.chromium.launch(**kw)
            try:
                while True:
                    page = await browser.new_page()
                    try:
                        await page.expose_function("__dp_emit", q.put_nowait)
                        await page.goto(self.url, wait_until="domcontentloaded", timeout=60_000)
                        await page.wait_for_selector(self.js_cfg["container"], timeout=120_000)
                        if not await page.evaluate(OBSERVER_JS, self.js_cfg):
                            raise SourceError("блок ленты не найден")
                        self.connected = True
                        backoff.reset()
                        opened = time.monotonic()
                        while time.monotonic() - opened < self.reload_every:
                            try:
                                text = await asyncio.wait_for(q.get(), timeout=30)
                            except asyncio.TimeoutError:
                                if page.is_closed():
                                    break
                                continue
                            self.last_message_at = time.time()
                            yield RawMessage(self.last_message_at, text)
                    except Exception as e:  # noqa: BLE001 — страница упала, переоткрываем
                        log.warning("dom: %r", e)
                        await asyncio.sleep(backoff.next())
                    finally:
                        self.connected = False
                        self.reconnects += 1
                        if not page.is_closed():
                            await page.close()
            finally:
                await browser.close()


def dom_message(data: dict) -> str:
    """Формат сообщения DOM-адаптера (для тестов и fixtures)."""
    return json.dumps({"event": "dom", "data": data}, ensure_ascii=False)
