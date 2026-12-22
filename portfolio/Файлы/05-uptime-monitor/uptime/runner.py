"""Runs checks (once or in a loop), stores results and sends alerts."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, TextIO

import aiohttp

from .alerts import Notifier, format_event
from .checks import CheckResult, cert_days_left, cert_expiry_for, cert_needs_warning, check_service, utcnow
from .config import Config, Service
from .i18n import tr
from .state import DOWN, CertEvent, DownEvent, Event, RecoveryEvent, ServiceState, apply_check
from .statuspage import write_status_page
from .storage import Storage

CERT_RECHECK = timedelta(hours=12)


class Console:
    """One line per check. Colours only when the output is a terminal (or forced)."""

    COLORS = {"ok": "32", "fail": "31", "down": "31;1", "dim": "90", "warn": "33"}

    def __init__(self, cfg: Config, stream: TextIO | None = None, color: bool = False, quiet: bool = False):
        self.cfg = cfg
        self.stream = stream or sys.stdout
        self.color = color
        self.quiet = quiet
        self.width = max((len(s.name) for s in cfg.services), default=10)

    def paint(self, text: str, kind: str) -> str:
        return f"\033[{self.COLORS[kind]}m{text}\033[0m" if self.color else text

    def line(self, text: str = "") -> None:
        print(text, file=self.stream, flush=True)

    def check(self, service: Service, result: CheckResult, state: ServiceState, tls_days: int | None) -> None:
        if self.quiet:
            return
        lang = self.cfg.lang
        clock = result.checked_at.astimezone(self.cfg.tz()).strftime("%H:%M:%S")
        if result.ok:
            mark = self.paint("ok  ", "ok")
        elif state.status == DOWN:
            mark = self.paint("DOWN", "down")
        else:
            mark = self.paint("FAIL", "fail")
        code = str(result.status_code) if result.status_code is not None else "---"
        unit = tr(lang, "page_ms")
        ms = f"{result.response_ms:5.0f} {unit}" if result.response_ms is not None else "    —" + " " * (len(unit) + 1)
        parts = [self.paint(clock, "dim"), mark, service.name.ljust(self.width), code.rjust(3), ms]
        if result.error:
            parts.append(result.error)
            if state.status != DOWN:
                parts.append(self.paint(tr(lang, "con_streak", n=state.fail_streak, k=service.fail_threshold), "dim"))
        if tls_days is not None:
            text = tr(lang, "con_tls_days", days=tls_days)
            parts.append(self.paint(text, "warn" if tls_days <= service.cert_warn_days else "dim"))
        self.line("  ".join(parts))


class Monitor:
    def __init__(
        self,
        cfg: Config,
        storage: Storage,
        notifier: Notifier,
        console: Console,
        status_page: Path | None = None,
        clock: Callable[[], datetime] = utcnow,
    ):
        self.cfg = cfg
        self.storage = storage
        self.notifier = notifier
        self.console = console
        self.status_page = status_page
        self.clock = clock
        self.tz = cfg.tz()
        self.page_written = False

    # --- one check ----------------------------------------------------------

    async def check_one(self, session: aiohttp.ClientSession, service: Service) -> CheckResult:
        result = await check_service(session, service, self.cfg.lang)
        cert_event, tls_days = None, None
        if service.is_https and result.ok:
            cert_event, tls_days = await self.cert_status(service)
        await self.handle_result(service, result, tls_days)
        if cert_event:
            await self.alert(cert_event)
        return result

    async def handle_result(self, service: Service, result: CheckResult, tls_days: int | None = None) -> Event | None:
        self.storage.add_check(result)
        state = self.storage.load_state(service.name)
        new_state, event = apply_check(state, service, result)
        if isinstance(event, DownEvent):
            self.storage.open_incident(service.name, event.since, event.error)
        elif isinstance(event, RecoveryEvent):
            self.storage.close_incident(service.name, event.recovered_at)
        self.storage.save_state(service.name, new_state, result.checked_at)
        self.console.check(service, result, new_state, tls_days)
        if event:
            await self.alert(event)
        return event

    async def cert_status(self, service: Service) -> tuple[CertEvent | None, int | None]:
        now = self.clock()
        info = self.storage.load_cert(service.name)
        expires = info.expires
        if expires is None or info.checked_at is None or now - info.checked_at >= CERT_RECHECK:
            try:
                expires = await cert_expiry_for(service)
            except (OSError, ValueError, asyncio.TimeoutError):
                return None, None
            checked_at = now
        else:
            checked_at = info.checked_at
        days_left = cert_days_left(expires, now)
        today = now.astimezone(self.tz).date().isoformat()
        event = None
        warned_on = info.warned_on
        if cert_needs_warning(days_left, service.cert_warn_days) and warned_on != today:
            event = CertEvent(service.name, service.url, expires, days_left)
            warned_on = today
        self.storage.save_cert(service.name, expires, checked_at, warned_on)
        return event, days_left

    async def alert(self, event: Event) -> None:
        await self.notifier.send(format_event(event, self.tz, self.cfg.lang))

    # --- modes ----------------------------------------------------------------

    def _session(self) -> aiohttp.ClientSession:
        # force_close: every check opens a fresh connection, like a real visitor would
        return aiohttp.ClientSession(connector=aiohttp.TCPConnector(force_close=True))

    def write_page(self) -> bool:
        """Rebuild the status page. A failed write is reported and must not stop the checks."""
        if not self.status_page:
            return False
        try:
            write_status_page(self.cfg, self.storage, self.status_page, self.clock())
        except OSError as exc:  # e.g. the file is held open by another program on Windows
            self.console.line(tr(self.cfg.lang, "con_page_failed", detail=exc))
            return False
        return True

    async def run_once(self) -> list[CheckResult]:
        """Check every service once, concurrently (for cron / Task Scheduler)."""
        async with self._session() as session:
            results = await asyncio.gather(*(self.check_one(session, s) for s in self.cfg.services))
        self.page_written = self.write_page()
        return list(results)

    async def run_forever(self, page_every: float = 60.0) -> None:
        """Each service is checked on its own interval; the status page is rebuilt periodically."""
        async with self._session() as session:

            async def loop(service: Service) -> None:
                while True:
                    started = asyncio.get_running_loop().time()
                    try:
                        await self.check_one(session, service)
                    except Exception as exc:  # one odd failure must not stop the checks of every service
                        self.console.line(f"{service.name}: {exc.__class__.__name__}: {exc}")
                    elapsed = asyncio.get_running_loop().time() - started
                    await asyncio.sleep(max(0.0, service.interval - elapsed))

            async def pages() -> None:
                while True:
                    await asyncio.sleep(page_every)
                    self.write_page()

            tasks = [loop(s) for s in self.cfg.services]
            if self.status_page:
                tasks.append(pages())
            await asyncio.gather(*tasks)
