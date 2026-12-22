"""One working cycle of the bot, and the two ways to run it: once (cloud) or as a loop (PC).

A cycle: refresh currency rates -> ask every source (each one isolated) -> drop what was
already seen -> score -> put the matches into a queue -> send the best ones -> housekeeping.

Nothing here writes job texts, message texts, chat ids or money to the log: only counts and
source health. Workflow logs of a public repository are public.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from .config import in_quiet_hours
from .context import Context
from .currency import refresh_rates
from .drafts import Draft, build_draft
from .net import HttpError
from .models import Job
from .scoring import Scorer, ScoreResult
from .sources import Source, SourceError, SourceUnavailable, build_sources, source_enabled
from .state import parse_iso, queue_sort_key
from .telegram.api import TelegramError
from .telegram.handlers import Handlers
from .telegram.render import job_keyboard, render_job, render_job_plain
from .textutil import esc, one_line, truncate

MAX_UPDATE_BATCHES = 5
MAX_BACKOFF = timedelta(hours=6)
RATE_LIMIT_BACKOFF = timedelta(minutes=30)
QUEUED_DESCRIPTION_LIMIT = 3000
DIGEST_WINDOW_HOURS = 4
# Reasons that still hold when a queued job is checked again right before sending.
HARD_REJECTIONS = ("integrity", "stop", "local", "plus_only", "language", "no_category", "budget", "no_budget")


class TokenRejected(Exception):
    """Telegram does not accept the bot token (wrong, revoked or mistyped)."""


@dataclass
class SourceReport:
    name: str
    status: str = "ok"          # ok | failed | off | not_configured | backoff
    items: int = 0
    skipped: int = 0
    requests: int = 0
    error: str = ""
    notes: str = ""


@dataclass
class CycleReport:
    ran: bool = False
    reason: str = ""            # why the cycle did not run ("no_owner")
    fetched: int = 0
    new: int = 0
    matched: int = 0
    sent: int = 0
    send_failed: int = 0
    dropped: int = 0
    queue_left: int = 0
    held: str = ""              # "paused" | "quiet" | "blocked" | ""
    bootstrap: bool = False
    rates_origin: str = ""
    ai_used: int = 0
    updates: int = 0
    rejected: Counter = field(default_factory=Counter)
    sources: list[SourceReport] = field(default_factory=list)


class Engine:
    def __init__(self, ctx: Context, sources: list[Source] | None = None):
        self.ctx = ctx
        self.sources = sources if sources is not None else build_sources(
            ctx.config, ctx.http, ctx.secrets, ctx.state.data["cursors"], ctx.settings.language
        )
        self.handlers = Handlers(ctx, self.sources)
        self.monotonic: Callable[[], float] = time.monotonic
        self.conflict = False           # another copy of the bot is polling Telegram
        self.network_trouble = False
        self._webhook_removed = False
        self._scorer: Scorer | None = None

    # ------------------------------------------------------------------------------------------
    # Telegram updates (commands and buttons)
    # ------------------------------------------------------------------------------------------
    def process_updates(self, timeout: int = 0) -> int:
        """Read and handle pending updates. Returns how many came from the owner."""
        ctx = self.ctx
        handled = 0
        self.network_trouble = False
        for _ in range(MAX_UPDATE_BATCHES):
            try:
                updates = ctx.tg.get_updates(offset=int(ctx.state.data["update_offset"] or 0), timeout=timeout)
            except TelegramError as exc:
                if exc.code in (401, 404):
                    raise TokenRejected() from None
                if exc.code == 409:
                    if "webhook" in exc.description.lower() and not self._webhook_removed:
                        self._webhook_removed = True
                        try:
                            ctx.tg.delete_webhook()
                        except TelegramError:
                            pass
                        continue
                    if not self.conflict:
                        ctx.log.warn(
                            "telegram: another copy of the bot is reading updates (409). "
                            "Run the bot in one place only: the cloud or the PC."
                        )
                    self.conflict = True
                    return handled
                self.network_trouble = True
                ctx.log.info(f"telegram: getUpdates failed (code {exc.code})")
                return handled
            self.conflict = False
            if not updates:
                break
            for update in updates:
                try:
                    if self.handlers.handle_update(update):
                        handled += 1
                except Exception as exc:  # noqa: BLE001 - one bad update must not stop the bot
                    ctx.log.info(f"update handling failed ({type(exc).__name__})")
                update_id = update.get("update_id") if isinstance(update, dict) else None
                if isinstance(update_id, int):
                    ctx.state.data["update_offset"] = update_id + 1
            timeout = 0
            if len(updates) < 100:
                break
        return handled

    # ------------------------------------------------------------------------------------------
    # the cycle
    # ------------------------------------------------------------------------------------------
    def run_cycle(self) -> CycleReport:
        ctx, state = self.ctx, self.ctx.state
        report = CycleReport()
        if ctx.owner is None:
            report.reason = "no_owner"
            ctx.log.notice("waiting for the owner: open the bot in Telegram and send /start")
            return report
        report.ran = True
        now = ctx.now()
        self.handlers.ensure_command_menu()

        rates, rates_error = refresh_rates(ctx.rates, ctx.config.currency, ctx.http, now)
        state.data["rates"] = rates.to_dict()
        report.rates_origin = rates.origin
        ctx.log.info(f"rates: {rates.origin}" + (" (NBU not reachable, using saved or fallback)" if rates_error else ""))

        settings = ctx.settings
        self._scorer = Scorer(ctx.config, settings, rates, state.data["keywords"])

        fetched = self._fetch_all(now, report)
        candidates = self._screen(fetched, now, report)
        candidates, starter_info = self._prime(candidates, report)
        self._enqueue(candidates, now)
        self._source_alerts()
        if starter_info is not None:
            self._send_hello(*starter_info)
        self._deliver(now, report)
        self._periodic(now, report)

        state.prune(now, settings.seen_ttl_days, settings.queue_ttl_hours, settings.queue_max)
        report.queue_left = len(state.queue)
        if ctx.drafter is not None:
            report.ai_used = int(getattr(ctx.drafter, "used", 0))
        state.data["last_cycle"] = {
            "at": now.isoformat(), "fetched": report.fetched, "new": report.new,
            "matched": report.matched, "sent": report.sent, "queue": report.queue_left,
        }
        local = ctx.local_now()
        for name, amount in (("fetched", report.fetched), ("new", report.new), ("matched", report.matched)):
            if amount:
                state.bump(name, local, amount)
        rejected = " ".join(f"{k}={v}" for k, v in sorted(report.rejected.items()))
        ctx.log.info(
            f"cycle: fetched={report.fetched} new={report.new} matched={report.matched} "
            f"sent={report.sent} queue={report.queue_left}"
            + (f" held={report.held}" if report.held else "")
            + (f" | filtered out: {rejected}" if rejected else "")
        )
        return report

    # -- sources -------------------------------------------------------------------------------
    def _fetch_all(self, now: datetime, report: CycleReport) -> list[tuple[Source, list[Job]]]:
        ctx, state = self.ctx, self.ctx.state
        toggles = state.data["sources_toggle"]
        out: list[tuple[Source, list[Job]]] = []
        for source in self.sources:
            health = state.health(source.name)
            entry = SourceReport(name=source.name)
            report.sources.append(entry)
            if not source_enabled(source.name, source.cfg, toggles):
                entry.status = "off"
                continue
            try:
                source.check_available()
            except SourceUnavailable as exc:
                health["unavailable"] = exc.hint
                entry.status = "not_configured"
                ctx.log.info(f"source {source.name}: not configured (skipped)")
                continue
            health["unavailable"] = ""
            until = parse_iso(health.get("backoff_until"))
            if until is not None and until > now:
                entry.status = "backoff"
                ctx.log.info(f"source {source.name}: waiting after errors (skipped this cycle)")
                continue

            before = ctx.http.requests_made
            try:
                result = source.fetch(now)
            except SourceUnavailable as exc:
                health["unavailable"] = exc.hint
                entry.status = "not_configured"
                continue
            except (SourceError, HttpError) as exc:
                entry.requests = ctx.http.requests_made - before
                self._source_failed(source, entry, one_line(str(exc))[:160], now)
                continue
            except Exception as exc:  # noqa: BLE001 - a bug in one parser must not stop the rest
                entry.requests = ctx.http.requests_made - before
                self._source_failed(source, entry, f"internal error ({type(exc).__name__})", now)
                continue

            entry.requests = ctx.http.requests_made - before
            entry.items, entry.skipped = len(result.jobs), result.skipped
            entry.notes = "; ".join(result.notes)[:200]
            recovered = bool(health.get("alerted"))
            health.update({
                "last_success": now.isoformat(), "fail_streak": 0, "last_error": "", "alerted": False,
                "items_last": entry.items, "skipped_last": entry.skipped, "notes": entry.notes,
                "backoff_until": None,
                "items_total": int(health.get("items_total") or 0) + entry.items,
                "empty_streak": 0 if entry.items else int(health.get("empty_streak") or 0) + 1,
            })
            ctx.log.info(
                f"source {source.name}: ok items={entry.items} skipped={entry.skipped} requests={entry.requests}"
                + (f" notes={entry.notes}" if entry.notes else "")
            )
            if recovered:
                self.handlers.say(ctx.tr.t("alert_source_up", label=esc(source.label)))
            out.append((source, result.jobs))
        return out

    def _source_failed(self, source: Source, entry: SourceReport, message: str, now: datetime) -> None:
        ctx = self.ctx
        health = ctx.state.health(source.name)
        streak = int(health.get("fail_streak") or 0) + 1
        health.update({"fail_streak": streak, "last_error": message, "last_error_at": now.isoformat()})
        entry.status, entry.error = "failed", message
        # Be polite to a site that is down: wait longer and longer between attempts.
        wait: timedelta | None = None
        if "429" in message:
            wait = RATE_LIMIT_BACKOFF
        elif streak >= ctx.settings.fail_alert_after:
            wait = min(MAX_BACKOFF, timedelta(minutes=10) * (2 ** min(10, streak - ctx.settings.fail_alert_after)))
        health["backoff_until"] = (now + wait).isoformat() if wait else None
        ctx.log.warn(f"source {source.name}: failed ({message}); failures in a row: {streak}")

    def _source_alerts(self) -> None:
        """After N failed cycles in a row tell the owner once; then stay silent until recovery."""
        ctx = self.ctx
        for source in self.sources:
            health = ctx.state.health(source.name)
            streak = int(health.get("fail_streak") or 0)
            if streak >= ctx.settings.fail_alert_after and not health.get("alerted"):
                error = esc(truncate(one_line(str(health.get("last_error") or "?")), 140))
                sent = self.handlers.say(ctx.tr.t("alert_source_down", label=esc(source.label), n=streak, error=error))
                if sent:
                    health["alerted"] = True

    # -- screening -----------------------------------------------------------------------------
    def _screen(
        self, fetched: list[tuple[Source, list[Job]]], now: datetime, report: CycleReport
    ) -> list[tuple[Job, ScoreResult]]:
        """Drop duplicates and already seen jobs, score the rest, keep the matches."""
        state = self.ctx.state
        assert self._scorer is not None
        batch_uids: set[str] = set()
        batch_fingerprints: set[str] = set()
        candidates: list[tuple[Job, ScoreResult]] = []
        for _source, jobs in fetched:
            for job in jobs:
                report.fetched += 1
                if job.uid in batch_uids:
                    continue
                batch_uids.add(job.uid)
                fingerprint = job.fingerprint()
                duplicate = state.is_seen(job) or (fingerprint is not None and fingerprint in batch_fingerprints)
                state.mark_seen(job, now)
                if fingerprint:
                    batch_fingerprints.add(fingerprint)
                if duplicate:
                    continue
                report.new += 1
                result = self._scorer.score(job, now)
                if not result.accepted:
                    report.rejected[result.rejected or "?"] += 1
                    continue
                report.matched += 1
                candidates.append((job, result))
        return candidates

    def _prime(
        self, candidates: list[tuple[Job, ScoreResult]], report: CycleReport
    ) -> tuple[list[tuple[Job, ScoreResult]], tuple[int, int, int] | None]:
        """First contact with a site: everything visible counts as seen, only the best is sent.

        Without this, the first run (or a source connected later) would dump every open job
        into the chat at once.
        """
        state, settings = self.ctx.state, self.ctx.settings
        ok_sources = [entry.name for entry in report.sources if entry.status == "ok"]

        def best_first(item: tuple[Job, ScoreResult]) -> tuple[float, float]:
            posted = item[0].posted_at.timestamp() if item[0].posted_at else 0.0
            return (-item[1].score, -posted)

        if not state.bootstrapped:
            if not ok_sources:
                return [], None            # nothing answered yet: try again next cycle
            starters = sorted(candidates, key=best_first)[: settings.starter_count]
            state.data["bootstrapped"] = True
            for name in ok_sources:
                state.health(name)["primed"] = True
            report.bootstrap = True
            return starters, (report.new, len(candidates), len(starters))

        unprimed = {name for name in ok_sources if not state.health(name).get("primed")}
        if unprimed:
            keep = [c for c in candidates if c[0].source not in unprimed]
            late = sorted((c for c in candidates if c[0].source in unprimed), key=best_first)
            candidates = keep + late[: settings.starter_count]
            for name in unprimed:
                state.health(name)["primed"] = True
        return candidates, None

    def _enqueue(self, candidates: list[tuple[Job, ScoreResult]], now: datetime) -> None:
        state = self.ctx.state
        stamp = int(now.timestamp())
        for job, result in candidates:
            data = job.to_dict()
            data["description"] = truncate(job.description, QUEUED_DESCRIPTION_LIMIT)
            data["client"] = {}
            state.queue.append({"job": data, "score": result.to_dict(), "queued_at": stamp})
        state.queue.sort(key=queue_sort_key)

    # -- delivery ------------------------------------------------------------------------------
    def _send_hello(self, new: int, matched: int, starters: int) -> None:
        ctx, tr = self.ctx, self.ctx.tr
        working = sum(1 for s in self.sources if not ctx.state.health(s.name).get("unavailable")
                      and source_enabled(s.name, s.cfg, ctx.state.data["sources_toggle"]))
        lines = [tr.t("hello_header"), tr.t("hello_scan", seen=new, sources=working, matched=matched)]
        lines.append(tr.t("hello_starters", n=starters) if starters else tr.t("hello_none"))
        for source in self.sources:
            hint = str(ctx.state.health(source.name).get("unavailable") or "")
            if hint and source_enabled(source.name, source.cfg, ctx.state.data["sources_toggle"]):
                lines.append(f"⚪ <b>{esc(source.label)}</b>: {tr.t(hint)}")
        lines.append(tr.t("hello_footer"))
        self.handlers.say("\n".join(lines))

    def _deliver(self, now: datetime, report: CycleReport) -> None:
        ctx, state = self.ctx, self.ctx.state
        settings = ctx.settings
        limit = now.timestamp() - settings.queue_ttl_hours * 3600
        state.data["queue"] = [q for q in state.queue if isinstance(q, dict) and int(q.get("queued_at") or 0) >= limit]
        state.queue.sort(key=queue_sort_key)
        if not state.queue:
            return
        if settings.paused:
            report.held = "paused"
            return
        if in_quiet_hours(settings.quiet_hours, ctx.local_now().hour):
            report.held = "quiet"
            return
        while state.queue and report.sent < settings.max_per_cycle:
            outcome = self._send_job(state.queue[0], now, report)
            if outcome == "stop":
                break
            state.queue.pop(0)
            if outcome == "sent":
                report.sent += 1
                if state.queue and report.sent < settings.max_per_cycle:
                    ctx.sleep(settings.send_delay_seconds)

    def _send_job(self, entry: dict[str, Any], now: datetime, report: CycleReport) -> str:
        """Send one queued job. Returns "sent", "drop" (remove from the queue) or "stop"."""
        ctx, state, tr = self.ctx, self.ctx.state, self.ctx.tr
        try:
            job = Job.from_dict(entry["job"])
            stored = ScoreResult.from_dict(entry.get("score") or {})
        except (KeyError, TypeError, ValueError):
            report.dropped += 1
            return "drop"

        # The owner may have changed the filters while the job was waiting: check again.
        score = stored
        if self._scorer is not None:
            fresh = self._scorer.score(job, now)
            if fresh.rejected in HARD_REJECTIONS:
                report.dropped += 1
                return "drop"
            if fresh.category:
                score = fresh

        draft = self._draft_for(entry, job, score, now)
        sid = state.new_sid()
        markup = job_keyboard(sid, job.url, "new", tr, has_draft=bool(draft.text))
        text = render_job(job, score, draft, tr, ctx.rates, now)
        try:
            message = self._send_with_care(text, markup, job, score, now)
        except TelegramError as exc:
            if exc.blocked:
                report.held = "blocked"
                ctx.log.warn("telegram: the chat is not available (the bot was blocked or never started)")
                return "stop"
            if exc.is_network or exc.code == 429 or exc.code >= 500:
                ctx.log.info(f"telegram: sending paused for this cycle (code {exc.code})")
                return "stop"
            report.send_failed += 1
            ctx.log.info(f"telegram: one message was rejected (code {exc.code}) and skipped")
            return "drop"

        state.sent[sid] = {
            "uid": job.uid, "title": truncate(one_line(job.title), 140), "url": job.url,
            "label": job.source_label or job.source, "source": job.source,
            "category": score.category, "score": score.score, "status": "new",
            "ts": int(now.timestamp()), "msg_id": message.get("message_id"), "draft": draft.text,
        }
        state.bump("sent", ctx.local_now())
        return "sent"

    def _draft_for(self, entry: dict[str, Any], job: Job, score: ScoreResult, now: datetime) -> Draft:
        """Template draft, improved by the Claude API when that option is set up."""
        ctx = self.ctx
        draft = build_draft(job, score.category, ctx.config)
        cached = entry.get("ai_draft")
        if isinstance(cached, str) and cached:
            return Draft(text=cached, lang=draft.lang, subtype=draft.subtype, demo=draft.demo, by_ai=True)
        if ctx.drafter is not None:
            draft = ctx.drafter.improve(job, score.category, draft, now)
            if draft.by_ai:
                entry["ai_draft"] = draft.text      # do not pay twice if sending has to be retried
        return draft

    def _send_with_care(self, text: str, markup: dict[str, Any], job: Job, score: ScoreResult, now: datetime) -> dict[str, Any]:
        ctx = self.ctx
        owner = ctx.owner
        assert owner is not None
        try:
            return ctx.tg.send_message(owner, text, reply_markup=markup)
        except TelegramError as exc:
            if exc.code == 429 and exc.retry_after is not None and exc.retry_after <= 10:
                ctx.sleep(exc.retry_after + 0.5)
                return ctx.tg.send_message(owner, text, reply_markup=markup)
            if exc.bad_markup:
                # Should not happen (everything is escaped), but a plain message beats no message.
                plain = render_job_plain(job, score, ctx.tr, ctx.rates, now)
                return ctx.tg.send_message(owner, plain, reply_markup=markup, parse_mode=None)
            raise

    # -- weekly summary and the optional daily digest -----------------------------------------
    def _periodic(self, now: datetime, report: CycleReport) -> None:
        ctx, state = self.ctx, self.ctx.state
        settings = ctx.settings
        local = ctx.local_now()
        if settings.paused or report.held == "blocked" or in_quiet_hours(settings.quiet_hours, local.hour):
            return
        created = parse_iso(state.data.get("created_at")) or now

        week = state.week_key(local)
        if settings.weekly_summary and local.weekday() == 0 and local.hour >= settings.weekly_summary_hour \
                and state.markers.get("weekly") != week:
            week_start = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            if created >= week_start:
                state.markers["weekly"] = week       # the bot did not exist last week: nothing to sum up
            elif self.handlers.say(self.handlers.stats_text(local, previous_week=True)):
                state.markers["weekly"] = week

        today = local.date().isoformat()
        hour = settings.digest_hour
        if hour >= 0 and hour <= local.hour < hour + DIGEST_WINDOW_HOURS and state.markers.get("digest") != today:
            if self.handlers.say(self.digest_text(local)):
                state.markers["digest"] = today

    def digest_text(self, local_now: datetime) -> str:
        ctx, tr = self.ctx, self.ctx.tr
        week = ctx.state.week_stats(ctx.state.week_key(local_now))
        lines = [
            tr.t("digest_header", date=local_now.strftime("%d.%m")),
            tr.t("digest_week", sent=week["sent"], applied=week["applied"], saved=week["saved"]),
            tr.t("status_queue", n=len(ctx.state.queue)),
        ]
        waiting = [r for r in ctx.state.sent.values() if isinstance(r, dict) and r.get("status") == "saved"]
        waiting.sort(key=lambda r: int(r.get("ts") or 0), reverse=True)
        if waiting:
            lines.append(tr.t("digest_saved", n=len(waiting)))
            for record in waiting[:3]:
                title = esc(truncate(one_line(str(record.get("title") or "?")), 70))
                url = str(record.get("url") or "")
                lines.append(f'• <a href="{esc(url)}">{title}</a>' if url.startswith("http") else f"• {title}")
        lines += self.handlers._goal_lines(local_now)
        return "\n".join(lines)

    # ------------------------------------------------------------------------------------------
    # ways to run
    # ------------------------------------------------------------------------------------------
    def run_once(self, linger: float = 0.0, save: Callable[[], None] | None = None) -> CycleReport:
        """Cloud mode: answer pending commands, do one cycle, optionally keep listening a bit."""
        save = save or (lambda: None)
        updates = self.process_updates()
        report = self.run_cycle()
        report.updates = updates
        save()
        deadline = self.monotonic() + max(0.0, linger)
        while linger > 0 and not self.conflict and not self.network_trouble:
            remaining = deadline - self.monotonic()
            if remaining < 2:
                break
            handled = self.process_updates(timeout=int(min(25, remaining)))
            report.updates += handled
            if handled and not report.ran and self.ctx.owner is not None:
                # the very first /start arrived while we were listening: greet right away
                first = self.run_cycle()
                first.updates = report.updates
                report = first
            if handled:
                save()
        return report

    def serve(
        self,
        save: Callable[[], None] | None = None,
        stop: Callable[[], bool] | None = None,
        on_event: Callable[[str], None] | None = None,
    ) -> None:
        """PC mode: long polling for instant answers plus a cycle every few minutes.

        ``on_event`` gets "conflict" or "network" once when such trouble starts, so the
        console can explain it in plain words.
        """
        ctx = self.ctx
        save = save or (lambda: None)
        stop = stop or (lambda: False)
        on_event = on_event or (lambda _name: None)
        next_cycle = 0.0
        failures = 0
        while not stop():
            if self.monotonic() >= next_cycle:
                had_owner = ctx.owner is not None
                try:
                    self.run_cycle()
                except Exception as exc:  # noqa: BLE001 - keep the loop alive, report the kind only
                    ctx.log.error(f"cycle failed ({type(exc).__name__}); will try again")
                save()
                interval = ctx.settings.serve_interval_minutes * 60 if had_owner else 20
                next_cycle = self.monotonic() + interval
            wait = int(max(1, min(25, next_cycle - self.monotonic())))
            had_owner = ctx.owner is not None
            handled = self.process_updates(timeout=wait)
            if handled:
                save()
                if not had_owner and ctx.owner is not None:
                    next_cycle = 0.0          # greet a new owner right away
            if self.network_trouble or self.conflict:
                if failures == 0:
                    on_event("conflict" if self.conflict else "network")
                failures += 1
                ctx.sleep(min(60.0, 5.0 * (2 ** min(failures, 4))))
            else:
                failures = 0


# --- public, counts-only reporting ------------------------------------------------------------


def summary_lines(report: CycleReport) -> list[str]:
    """Markdown for the GitHub job summary. Counts and source health only."""
    lines = ["### Freelance bot", ""]
    if not report.ran:
        lines.append("The bot is waiting for its owner: open the bot in Telegram and send `/start`.")
        return lines
    lines += [
        "| | |", "|---|---|",
        f"| Jobs fetched | {report.fetched} |",
        f"| New since last run | {report.new} |",
        f"| Matched the filters | {report.matched} |",
        f"| Messages sent | {report.sent} |",
        f"| Waiting in the queue | {report.queue_left} |",
        f"| Commands handled | {report.updates} |",
        f"| Currency rates | {report.rates_origin or '-'} |",
    ]
    if report.held:
        lines.append(f"| Sending on hold | {report.held} |")
    lines += ["", "| Source | Status | Items | Skipped | Requests | Note |", "|---|---|---|---|---|---|"]
    for entry in report.sources:
        note = entry.error or entry.notes
        note = note.replace("|", "/")
        lines.append(f"| {entry.name} | {entry.status} | {entry.items} | {entry.skipped} | {entry.requests} | {note} |")
    return lines
