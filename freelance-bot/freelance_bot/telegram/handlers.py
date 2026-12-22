"""Commands and buttons. All texts come from the locale files."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any, Callable

from .. import __version__
from ..config import CATEGORIES, effective_keywords, in_quiet_hours, parse_quiet_hours
from ..context import Context
from ..currency import money
from ..sources import Source, SourceUnavailable, source_enabled
from ..state import parse_iso
from ..textutil import esc, fmt_amount, fmt_int, one_line, truncate
from .api import TelegramError
from .render import job_keyboard, progress_bar, render_draft_message, time_ago

COMMANDS = (
    "start", "help", "status", "stats", "earned", "goal", "saved", "pause", "resume",
    "minbudget", "threshold", "quiet", "digest", "keywords", "stop_words", "sources", "lang",
)
STATUS_COUNTERS = {"applied": "applied", "saved": "saved", "dismissed": "dismissed"}
MAX_KEYWORD_LEN = 60

_CATEGORY_ALIASES = {
    "sites": "sites", "site": "sites", "сайты": "sites", "сайти": "sites", "сайт": "sites", "1": "sites",
    "bots": "bots", "bot": "bots", "боты": "bots", "боти": "bots", "бот": "bots", "2": "bots",
    "data": "data", "данные": "data", "дані": "data", "парсинг": "data", "таблицы": "data",
    "таблиці": "data", "3": "data",
    "manual": "manual", "ручные": "manual", "ручні": "manual", "ручное": "manual", "4": "manual",
}
_ADD_WORDS = {"add", "+", "добавить", "додати", "добавь"}
_REMOVE_WORDS = {"remove", "rm", "del", "delete", "-", "убрать", "удалить", "прибрати", "видалити"}
_OFF_WORDS = {"off", "выкл", "вимк", "нет", "ні", "0", "stop", "none"}
_ON_WORDS = {"on", "вкл", "увімк", "да", "так", "1"}

_MONEY_RE = re.compile(
    r"^\s*(?P<pre>[$€₴])?\s*(?P<num>\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*"
    r"(?P<cur>[$€₴]|[a-zа-яіїєґ.]+)?\s*(?P<rest>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_CURRENCIES = {
    "$": "USD", "usd": "USD", "дол": "USD", "долл": "USD", "доллар": "USD", "бакс": "USD", "у.е": "USD",
    "€": "EUR", "eur": "EUR", "евро": "EUR", "євро": "EUR",
    "₴": "UAH", "uah": "UAH", "грн": "UAH", "грив": "UAH", "гривен": "UAH", "гривень": "UAH",
}


def parse_money(text: str, default_currency: str = "UAH") -> tuple[float, str, str] | None:
    """'500 грн' / '20 usd' / '$15.5 landing fix' -> (amount, currency, note)."""
    match = _MONEY_RE.match(text or "")
    if not match:
        return None
    number = re.sub(r"[ \u00a0\u202f]", "", match.group("num")).replace(",", ".")
    try:
        amount = float(number)
    except ValueError:
        return None
    if not (0 < amount < 10_000_000):
        return None
    currency = None
    note = (match.group("rest") or "").strip()
    raw = (match.group("cur") or match.group("pre") or "").lower().strip(".")
    if match.group("pre"):
        currency = _CURRENCIES.get(match.group("pre"))
        if match.group("cur"):                       # "$20 fix" -> "fix" is a note
            note = f"{match.group('cur')} {note}".strip()
    elif raw:
        for key, code in _CURRENCIES.items():
            if raw == key or (len(key) >= 3 and raw.startswith(key)):
                currency = code
                break
        if currency is None:                         # the word was a note, not a currency
            note = f"{match.group('cur')} {note}".strip()
    return amount, currency or default_currency, one_line(note)[:80]


class Handlers:
    def __init__(self, ctx: Context, sources: list[Source] | None = None):
        self.ctx = ctx
        self.sources = sources or []
        self.handled = 0
        self.ignored = 0
        self._commands: dict[str, Callable[[str], None]] = {
            "start": self.cmd_start, "help": self.cmd_help, "status": self.cmd_status,
            "stats": self.cmd_stats, "earned": self.cmd_earned, "goal": self.cmd_goal,
            "saved": self.cmd_saved, "pause": self.cmd_pause, "resume": self.cmd_resume,
            "minbudget": self.cmd_minbudget, "threshold": self.cmd_threshold,
            "quiet": self.cmd_quiet, "digest": self.cmd_digest, "keywords": self.cmd_keywords,
            "stop_words": self.cmd_stop_words, "stopwords": self.cmd_stop_words,
            "sources": self.cmd_sources, "lang": self.cmd_lang,
        }

    # ------------------------------------------------------------------------------------------
    # plumbing
    # ------------------------------------------------------------------------------------------
    @property
    def tr(self):
        return self.ctx.tr

    def say(self, text: str, markup: dict[str, Any] | None = None, reply_to: int | None = None) -> dict[str, Any]:
        """Send a message to the owner. Telegram problems are logged by code, never raised."""
        owner = self.ctx.owner
        if owner is None:
            return {}
        try:
            return self.ctx.tg.send_message(owner, text, reply_markup=markup, reply_to=reply_to)
        except TelegramError as exc:
            if exc.bad_markup:
                plain = re.sub(r"<[^>]+>", "", text)
                try:
                    return self.ctx.tg.send_message(owner, plain, reply_markup=markup, parse_mode=None)
                except TelegramError as again:
                    exc = again
            self.ctx.log.info(f"telegram: sendMessage failed (code {exc.code})")
            return {}

    def handle_update(self, update: dict[str, Any]) -> bool:
        """Process one update. Returns True when it came from the owner and was handled."""
        try:
            if isinstance(update.get("message"), dict):
                return self._on_message(update["message"])
            if isinstance(update.get("callback_query"), dict):
                return self._on_callback(update["callback_query"])
        except TelegramError as exc:
            self.ctx.log.info(f"telegram: {exc.method} failed while handling an update (code {exc.code})")
        return False

    def _is_owner_chat(self, chat_id: Any) -> bool:
        owner = self.ctx.owner
        return owner is not None and chat_id == owner

    def _on_message(self, message: dict[str, Any]) -> bool:
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        chat_id = chat.get("id")
        text = message.get("text") if isinstance(message.get("text"), str) else ""
        command, args = _split_command(text)

        if self.ctx.owner is None:
            # Owner lock: the first private chat that sends /start becomes the owner.
            if chat.get("type") == "private" and command == "start" and isinstance(chat_id, int):
                self.ctx.state.owner_chat_id = chat_id
                self.ctx.log.add_secret(chat_id)
                self.ctx.state.markers["owner_claimed_at"] = self.ctx.now().isoformat()
            else:
                self.ignored += 1
                return False
        if not self._is_owner_chat(chat_id):
            self.ignored += 1
            return False

        self.handled += 1
        handler = self._commands.get(command)
        if handler is not None:
            handler(args)
        elif command:
            self.say(self.tr.t("unknown_command"))
        elif text.strip():
            self.say(self.tr.t("free_text_hint"))
        return True

    # ------------------------------------------------------------------------------------------
    # commands
    # ------------------------------------------------------------------------------------------
    def cmd_start(self, args: str) -> None:
        tr = self.tr
        chat_id = self.ctx.owner
        lines = [tr.t("start_hello"), "", tr.t("start_what_next")]
        if self.ctx.secrets.chat_id is None:
            lines += ["", tr.t("start_chat_id", chat_id=chat_id), tr.t("start_chat_id_tip")]
        else:
            lines += ["", tr.t("start_chat_id_saved")]
        lines += ["", tr.t("start_help_hint")]
        self.say("\n".join(lines))
        self.ensure_command_menu(force=True)

    def cmd_help(self, args: str) -> None:
        self.say(self.tr.t("help_text"))

    def cmd_pause(self, args: str) -> None:
        self.ctx.set_override("paused", True)
        self.say(self.tr.t("paused_ok"))

    def cmd_resume(self, args: str) -> None:
        self.ctx.set_override("paused", False)
        self.say(self.tr.t("resumed_ok", queue=len(self.ctx.state.queue)))

    def cmd_lang(self, args: str) -> None:
        choice = args.strip().lower()[:2]
        if choice in ("ua",):
            choice = "uk"
        if choice not in ("ru", "uk"):
            self.say(self.tr.t("lang_usage", lang=self.ctx.settings.language))
            return
        self.ctx.set_override("language", choice)
        self.say(self.tr.t("lang_ok"))
        self.ensure_command_menu(force=True)

    def cmd_threshold(self, args: str) -> None:
        value = _first_int(args)
        if value is None or not 0 <= value <= 100:
            self.say(self.tr.t("threshold_usage", value=self.ctx.settings.score_threshold))
            return
        self.ctx.set_override("score_threshold", value)
        self.say(self.tr.t("threshold_ok", value=value))

    def cmd_minbudget(self, args: str) -> None:
        settings = self.ctx.settings
        rates = self.ctx.rates
        if not args.strip():
            self.say(self.tr.t(
                "minbudget_usage", uah=fmt_int(settings.min_budget_uah), usd=fmt_amount(settings.min_budget_usd)
            ))
            return
        if args.strip() in ("0", "off", "нет", "ні"):
            self.ctx.set_override("min_budget_uah", 0)
            self.ctx.set_override("min_budget_usd", 0)
            self.say(self.tr.t("minbudget_off"))
            return
        parsed = parse_money(args, "UAH")
        if parsed is None or parsed[1] not in ("UAH", "USD"):
            self.say(self.tr.t(
                "minbudget_usage", uah=fmt_int(settings.min_budget_uah), usd=fmt_amount(settings.min_budget_usd)
            ))
            return
        amount, currency, _ = parsed
        if currency == "UAH":
            uah = amount
            usd = rates.to_usd(amount, "UAH")
            usd = round(usd) if usd else settings.min_budget_usd
        else:
            usd = amount
            uah = rates.to_uah(amount, "USD")
            uah = round(uah / 10.0) * 10 if uah else settings.min_budget_uah
        self.ctx.set_override("min_budget_uah", float(uah))
        self.ctx.set_override("min_budget_usd", float(usd))
        self.say(self.tr.t("minbudget_ok", uah=fmt_int(uah), usd=fmt_amount(usd)))

    def cmd_quiet(self, args: str) -> None:
        value = args.strip().lower()
        if value in _OFF_WORDS:
            self.ctx.set_override("quiet_hours", "")
            self.say(self.tr.t("quiet_off"))
            return
        span = parse_quiet_hours(value)
        if span is None:
            current = self.ctx.settings.quiet_hours or self.tr.t("word_off")
            self.say(self.tr.t("quiet_usage", value=esc(current)))
            return
        self.ctx.set_override("quiet_hours", f"{span[0]}-{span[1]}")
        self.say(self.tr.t("quiet_ok", start=span[0], end=span[1]))

    def cmd_digest(self, args: str) -> None:
        value = args.strip().lower()
        if value in _OFF_WORDS - {"0"}:
            self.ctx.set_override("digest_hour", -1)
            self.say(self.tr.t("digest_off"))
            return
        hour = _first_int(value)
        if hour is None or not 0 <= hour <= 23:
            current = self.ctx.settings.digest_hour
            shown = f"{current}:00" if current >= 0 else self.tr.t("word_off")
            self.say(self.tr.t("digest_usage", value=shown))
            return
        self.ctx.set_override("digest_hour", hour)
        self.say(self.tr.t("digest_ok", hour=hour))

    def cmd_goal(self, args: str) -> None:
        if not args.strip():
            self.say(self.tr.t("goal_usage", value=fmt_amount(self.ctx.settings.weekly_goal_usd)))
            return
        parsed = parse_money(args, "USD")
        if parsed is None:
            self.say(self.tr.t("goal_usage", value=fmt_amount(self.ctx.settings.weekly_goal_usd)))
            return
        amount, currency, _ = parsed
        usd = self.ctx.rates.to_usd(amount, currency)
        if usd is None or usd <= 0:
            self.say(self.tr.t("goal_usage", value=fmt_amount(self.ctx.settings.weekly_goal_usd)))
            return
        self.ctx.set_override("weekly_goal_usd", round(usd, 2))
        self.say(self.tr.t("goal_ok", value=fmt_amount(round(usd))))

    def cmd_earned(self, args: str) -> None:
        tr = self.tr
        earnings = self.ctx.state.data["earnings"]
        value = args.strip()
        if value.lower() in ("undo", "отмена", "скасувати", "отменить"):
            if earnings:
                entry = earnings.pop()
                self.say(tr.t("earned_undone", amount=esc(money(entry.get("amount"), None, entry.get("currency")))))
            else:
                self.say(tr.t("earned_empty"))
            return
        parsed = parse_money(value, "UAH")
        if parsed is None:
            lines = [tr.t("earned_usage")]
            for entry in earnings[-5:][::-1]:
                when = parse_iso(entry.get("ts"))
                date = when.astimezone(self.ctx.tz).strftime("%d.%m") if when else "?"
                line = f"• {date}: {esc(money(entry.get('amount'), None, entry.get('currency')))}"
                if entry.get("note"):
                    line += f" ({esc(entry['note'])})"
                lines.append(line)
            self.say("\n".join(lines))
            return
        amount, currency, note = parsed
        rates = self.ctx.rates
        usd = rates.to_usd(amount, currency)
        uah = rates.to_uah(amount, currency)
        earnings.append({
            "ts": self.ctx.now().isoformat(), "amount": amount, "currency": currency,
            "usd": round(usd, 2) if usd is not None else None,
            "uah": round(uah, 2) if uah is not None else None, "note": note,
        })
        approx = ""
        if currency != "USD" and usd is not None:
            approx = f" (≈ ${fmt_amount(round(usd, 1))})"
        elif currency == "USD" and uah is not None:
            approx = f" (≈ {fmt_int(uah)} {tr.t('uah')})"
        lines = [tr.t("earned_ok", amount=esc(money(amount, None, currency)), approx=approx)]
        if usd is None:
            lines.append(tr.t("earned_no_rate"))
        lines += self._goal_lines(self.ctx.local_now())
        lines.append(tr.t("earned_undo_hint"))
        self.say("\n".join(lines))

    def cmd_saved(self, args: str) -> None:
        tr = self.tr
        saved = [(sid, r) for sid, r in self.ctx.state.sent.items() if r.get("status") == "saved"]
        saved.sort(key=lambda item: int(item[1].get("ts") or 0), reverse=True)
        if args.strip().lower() in ("clear", "очистить", "очистити"):
            for _, record in saved:
                record["status"] = "archived"
            self.say(tr.t("saved_cleared", n=len(saved)))
            return
        if not saved:
            self.say(tr.t("saved_empty"))
            return
        lines = [tr.t("saved_header", n=len(saved))]
        for index, (_, record) in enumerate(saved[:15], 1):
            title = esc(truncate(one_line(str(record.get("title") or "?")), 80))
            url = str(record.get("url") or "")
            label = esc(str(record.get("label") or ""))
            link = f'<a href="{esc(url).replace(chr(34), "&quot;")}">{title}</a>' if url.startswith("http") else title
            lines.append(f"{index}. {link} · {label}")
        if len(saved) > 15:
            lines.append(tr.t("saved_more", n=len(saved) - 15))
        lines.append(tr.t("saved_hint"))
        self.say("\n".join(lines))

    # -- keywords ------------------------------------------------------------------------------
    def cmd_keywords(self, args: str) -> None:
        tr = self.tr
        parts = args.split(None, 2)
        lists = effective_keywords(self.ctx.config, self.ctx.state.data["keywords"])
        if not parts:
            lines = [tr.t("keywords_header")]
            for name in CATEGORIES:
                lines.append(f"• <code>{name}</code> — {esc(tr.t('cat_' + name))}: {len(lists[name])}")
            lines.append(tr.t("keywords_usage"))
            self.say("\n".join(lines))
            return
        first = parts[0].lower()
        if first in _ADD_WORDS | _REMOVE_WORDS:
            category = _CATEGORY_ALIASES.get(parts[1].lower()) if len(parts) > 1 else None
            word = parts[2] if len(parts) > 2 else ""
            if category is None or not word.strip():
                self.say(tr.t("keywords_usage"))
                return
            self._edit_list(category, word, add=first in _ADD_WORDS, label=tr.t("cat_" + category))
            return
        category = _CATEGORY_ALIASES.get(first)
        if category is None:
            self.say(tr.t("keywords_usage"))
            return
        self._show_list(category, lists[category], tr.t("cat_" + category))

    def cmd_stop_words(self, args: str) -> None:
        tr = self.tr
        parts = args.split(None, 1)
        lists = effective_keywords(self.ctx.config, self.ctx.state.data["keywords"])
        if not parts:
            self._show_list("stop", lists["stop"], tr.t("stop_title"), usage_key="stop_usage")
            return
        first = parts[0].lower()
        word = parts[1] if len(parts) > 1 else ""
        if first not in _ADD_WORDS | _REMOVE_WORDS or not word.strip():
            self.say(tr.t("stop_usage"))
            return
        self._edit_list("stop", word, add=first in _ADD_WORDS, label=tr.t("stop_title"))

    def _show_list(self, name: str, words: list[str], label: str, usage_key: str = "keywords_usage") -> None:
        tr = self.tr
        added = {str(w).lower() for w in (self.ctx.state.data["keywords"].get("add") or {}).get(name, [])}
        shown, used = [], 0
        for word in sorted(words, key=lambda w: (w.lower() not in added, w.lower())):
            piece = f"<b>{esc(word)}</b>" if word.lower() in added else esc(word)
            if used + len(word) + 2 > 2800:
                shown.append("…")
                break
            shown.append(piece)
            used += len(word) + 2
        lines = [tr.t("list_header", label=esc(label), n=len(words)), ", ".join(shown)]
        if added:
            lines.append(tr.t("list_bold_note"))
        lines.append(tr.t(usage_key))
        self.say("\n".join(lines))

    def _edit_list(self, name: str, word: str, *, add: bool, label: str) -> None:
        tr = self.tr
        word = one_line(word).lower()
        if not word or len(word) > MAX_KEYWORD_LEN or not re.search(r"\w", word):
            self.say(tr.t("word_invalid", limit=MAX_KEYWORD_LEN))
            return
        overrides = self.ctx.state.data["keywords"]
        added = overrides.setdefault("add", {}).setdefault(name, [])
        removed = overrides.setdefault("remove", {}).setdefault(name, [])
        current = {w.lower() for w in effective_keywords(self.ctx.config, overrides)[name]}
        if add:
            if word in current:
                self.say(tr.t("word_exists", word=esc(word), label=esc(label)))
                return
            if word in removed:
                removed.remove(word)
            if word not in {w.lower() for w in effective_keywords(self.ctx.config, overrides)[name]}:
                added.append(word)
            self.say(tr.t("word_added", word=esc(word), label=esc(label)))
        else:
            if word not in current:
                self.say(tr.t("word_missing", word=esc(word), label=esc(label)))
                return
            if word in added:
                added.remove(word)
            if word in {w.lower() for w in effective_keywords(self.ctx.config, overrides)[name]}:
                removed.append(word)
            self.say(tr.t("word_removed", word=esc(word), label=esc(label)))

    # -- sources -------------------------------------------------------------------------------
    def cmd_sources(self, args: str) -> None:
        parts = args.lower().split()
        if len(parts) == 2 and parts[0] in _ON_WORDS | _OFF_WORDS and parts[1] in self.ctx.config.sources:
            self.ctx.state.data["sources_toggle"][parts[1]] = parts[0] in _ON_WORDS
        text, markup = self._sources_view()
        self.say(text, markup)

    def _source_line(self, name: str, now: datetime) -> tuple[str, bool]:
        tr = self.tr
        cfg = self.ctx.config.sources.get(name, {})
        label = esc(str(cfg.get("label") or name))
        enabled = source_enabled(name, cfg, self.ctx.state.data["sources_toggle"])
        health = self.ctx.state.health(name)
        if not enabled:
            return f"⏸ <b>{label}</b>: {tr.t('source_off')}", enabled
        source = next((s for s in self.sources if s.name == name), None)
        hint = str(health.get("unavailable") or "")
        if source is not None:
            try:
                source.check_available()
                hint = ""
            except SourceUnavailable as exc:
                hint = exc.hint
        if hint:
            return f"⚪ <b>{label}</b>: {tr.t(hint)}", enabled
        streak = int(health.get("fail_streak") or 0)
        if streak:
            error = esc(truncate(one_line(str(health.get("last_error") or "?")), 120))
            return f"🔴 <b>{label}</b>: {tr.t('source_failing', n=streak, error=error)}", enabled
        last = parse_iso(health.get("last_success"))
        if last is None:
            return f"🟡 <b>{label}</b>: {tr.t('source_not_yet')}", enabled
        empty = int(health.get("empty_streak") or 0)
        if empty >= 6:
            return f"🟡 <b>{label}</b>: {tr.t('source_empty', n=empty)}", enabled
        line = tr.t("source_ok", ago=esc(time_ago(last, now, tr)), n=int(health.get("items_last") or 0))
        return f"🟢 <b>{label}</b>: {line}", enabled

    def _sources_view(self) -> tuple[str, dict[str, Any]]:
        tr = self.tr
        now = self.ctx.now()
        lines = [tr.t("sources_header")]
        rows = []
        for name, cfg in self.ctx.config.sources.items():
            line, enabled = self._source_line(name, now)
            lines.append(line)
            label = str(cfg.get("label") or name)
            button = tr.t("btn_source_off" if enabled else "btn_source_on", label=label)
            rows.append([{"text": button, "callback_data": f"s:{'off' if enabled else 'on'}:{name}"[:64]}])
        lines.append(tr.t("sources_hint"))
        return "\n".join(lines), {"inline_keyboard": rows}

    # -- status and statistics -----------------------------------------------------------------
    def cmd_status(self, args: str) -> None:
        tr = self.tr
        ctx = self.ctx
        settings = ctx.settings
        now = ctx.now()
        local = ctx.local_now()
        if settings.paused:
            mode = tr.t("mode_paused")
        elif in_quiet_hours(settings.quiet_hours, local.hour):
            mode = tr.t("mode_quiet", hours=esc(settings.quiet_hours))
        else:
            mode = tr.t("mode_running")
        lines = [tr.t("status_header"), tr.t("status_mode", mode=mode)]

        last = ctx.state.data.get("last_cycle") or {}
        last_at = parse_iso(last.get("at"))
        if last_at is not None:
            lines.append(tr.t(
                "status_last_cycle", ago=esc(time_ago(last_at, now, tr)),
                fetched=int(last.get("fetched") or 0), new=int(last.get("new") or 0),
                matched=int(last.get("matched") or 0), sent=int(last.get("sent") or 0),
            ))
        else:
            lines.append(tr.t("status_no_cycle"))
        lines.append(tr.t("status_queue", n=len(ctx.state.queue)))
        lines.append(tr.t(
            "status_filters", threshold=settings.score_threshold,
            uah=fmt_int(settings.min_budget_uah), usd=fmt_amount(settings.min_budget_usd),
        ))
        quiet = settings.quiet_hours or tr.t("word_off")
        digest = f"{settings.digest_hour}:00" if settings.digest_hour >= 0 else tr.t("word_off")
        lines.append(tr.t("status_schedule", quiet=esc(quiet), digest=digest))

        rates = ctx.rates
        if rates.usd:
            origin = tr.t("rate_origin_nbu") if rates.origin == "nbu" else tr.t("rate_origin_fallback")
            if rates.fetched_at:
                origin = f"{origin}, {rates.fetched_at.astimezone(ctx.tz).strftime('%d.%m')}"
            lines.append(tr.t("status_rate", rate=f"{rates.usd:.2f}", origin=origin))
        else:
            lines.append(tr.t("status_rate_none"))

        drafter = ctx.drafter
        ai_status = drafter.status() if drafter is not None else "off"
        if ai_status == "on":
            lines.append(tr.t("status_ai_on", model=esc(drafter.model)))
        elif ai_status == "off":
            lines.append(tr.t("status_ai_off"))
        else:
            lines.append(tr.t(f"status_ai_{ai_status}"))

        lines += ["", tr.t("sources_header")]
        for name in ctx.config.sources:
            lines.append(self._source_line(name, now)[0])
        lines += ["", tr.t("status_version", version=__version__)]
        self.say("\n".join(lines))

    def _week_bounds(self, local_now: datetime) -> tuple[datetime, datetime]:
        start = (local_now - timedelta(days=local_now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7)

    def earned_between(self, start: datetime, end: datetime) -> tuple[float, int]:
        """USD earned in [start, end) and the number of entries."""
        total, count = 0.0, 0
        for entry in self.ctx.state.data["earnings"]:
            when = parse_iso(entry.get("ts"))
            if when is None or not (start <= when < end):
                continue
            usd = entry.get("usd")
            if usd is None:
                usd = self.ctx.rates.to_usd(float(entry.get("amount") or 0), entry.get("currency"))
            if usd:
                total += float(usd)
                count += 1
        return total, count

    def average_order_usd(self) -> tuple[float, bool]:
        """Average income per logged order; the second value is True when it is real data."""
        values = [float(e["usd"]) for e in self.ctx.state.data["earnings"][-30:] if e.get("usd")]
        if len(values) >= 2:
            return sum(values) / len(values), True
        return float(self.ctx.settings.assumed_avg_order_usd), False

    def _goal_lines(self, local_now: datetime, start: datetime | None = None, end: datetime | None = None) -> list[str]:
        tr = self.tr
        if start is None or end is None:
            start, end = self._week_bounds(local_now)
        goal = float(self.ctx.settings.weekly_goal_usd)
        earned, _ = self.earned_between(start, end)
        lines = [tr.t("stats_earned", earned=fmt_amount(round(earned, 1)), goal=fmt_amount(goal))]
        if goal > 0:
            share = earned / goal
            lines.append(f"{progress_bar(share)} {int(round(min(share, 9.99) * 100))}%")
            remaining = goal - earned
            if remaining > 0:
                average, real = self.average_order_usd()
                orders = max(1, math.ceil(remaining / max(average, 1.0)))
                key = "stats_need_real" if real else "stats_need_assumed"
                lines.append(tr.t(
                    key, remaining=fmt_amount(round(remaining)),
                    orders=tr.count("orders_forms", orders), average=fmt_amount(round(average)),
                ))
            else:
                lines.append(tr.t("stats_goal_done"))
        return lines

    def stats_text(self, local_now: datetime, *, previous_week: bool = False) -> str:
        tr = self.tr
        anchor = local_now - timedelta(days=7) if previous_week else local_now
        start, end = self._week_bounds(anchor)
        week = self.ctx.state.week_stats(self.ctx.state.week_key(anchor))
        last_day = end - timedelta(days=1)
        header_key = "summary_header" if previous_week else "stats_header"
        lines = [
            tr.t(header_key, start=start.strftime("%d.%m"), end=last_day.strftime("%d.%m")),
            tr.t("stats_sent", n=week["sent"]),
            tr.t("stats_saved", n=week["saved"]),
            tr.t("stats_applied", n=week["applied"]),
        ]
        if week["sent"] and not week["applied"] and previous_week:
            lines.append(tr.t("summary_no_applies"))
        lines += self._goal_lines(anchor, start, end)
        if not previous_week:
            lines.append(tr.t("stats_hint"))
        return "\n".join(lines)

    def cmd_stats(self, args: str) -> None:
        self.say(self.stats_text(self.ctx.local_now()))

    # ------------------------------------------------------------------------------------------
    # buttons
    # ------------------------------------------------------------------------------------------
    def _on_callback(self, callback: dict[str, Any]) -> bool:
        ctx, tr = self.ctx, self.tr
        sender = callback.get("from") if isinstance(callback.get("from"), dict) else {}
        message = callback.get("message") if isinstance(callback.get("message"), dict) else {}
        chat = message.get("chat") if isinstance(message.get("chat"), dict) else {}
        if not self._is_owner_chat(sender.get("id")) or (chat and not self._is_owner_chat(chat.get("id"))):
            self.ignored += 1
            return False
        self.handled += 1
        data = str(callback.get("data") or "")
        parts = data.split(":", 2)
        note: str | None = None
        if len(parts) == 3 and parts[0] == "j":
            note = self._job_action(parts[1], parts[2], message)
        elif len(parts) == 3 and parts[0] == "s":
            note = self._source_action(parts[1], parts[2], message)
        else:
            note = tr.t("cb_stale")
        # Answer last: in the cloud the press may be minutes old and Telegram then refuses the
        # answer ("query is too old"). That is expected and stays quiet.
        try:
            ctx.tg.answer_callback(str(callback.get("id") or ""), note)
        except TelegramError as exc:
            if not exc.query_too_old and not exc.is_network:
                ctx.log.info(f"telegram: answerCallbackQuery failed (code {exc.code})")
        return True

    def _job_action(self, action: str, sid: str, message: dict[str, Any]) -> str:
        ctx, tr = self.ctx, self.tr
        record = ctx.state.sent.get(sid)
        if not isinstance(record, dict):
            return tr.t("cb_stale")
        if action == "dr":
            draft = str(record.get("draft") or "")
            if not draft:
                return tr.t("cb_no_draft")
            self.say(
                render_draft_message(str(record.get("title") or ""), draft, tr),
                reply_to=message.get("message_id") or record.get("msg_id"),
            )
            return tr.t("cb_draft_sent")

        new_status = {"ap": "applied", "sv": "saved", "no": "dismissed", "un": "new"}.get(action)
        if new_status is None:
            return tr.t("cb_stale")
        old_status = str(record.get("status") or "new")
        if old_status != new_status:
            local = ctx.local_now()
            if old_status in STATUS_COUNTERS:
                ctx.state.bump(STATUS_COUNTERS[old_status], local, -1)
            if new_status in STATUS_COUNTERS:
                ctx.state.bump(STATUS_COUNTERS[new_status], local, +1)
            record["status"] = new_status
            record["status_at"] = ctx.now().isoformat()

        message_id = message.get("message_id") or record.get("msg_id")
        chat_id = (message.get("chat") or {}).get("id") or ctx.owner
        if message_id and chat_id:
            markup = job_keyboard(sid, str(record.get("url") or ""), new_status, tr, bool(record.get("draft")))
            try:
                ctx.tg.edit_reply_markup(chat_id, int(message_id), markup)
            except TelegramError as exc:
                if not (exc.not_modified or exc.message_gone):
                    ctx.log.info(f"telegram: editMessageReplyMarkup failed (code {exc.code})")
        return tr.t(f"cb_{new_status}")

    def _source_action(self, action: str, name: str, message: dict[str, Any]) -> str:
        ctx, tr = self.ctx, self.tr
        if name not in ctx.config.sources or action not in ("on", "off"):
            return tr.t("cb_stale")
        ctx.state.data["sources_toggle"][name] = action == "on"
        text, markup = self._sources_view()
        message_id = message.get("message_id")
        if message_id and ctx.owner is not None:
            try:
                ctx.tg.edit_text(ctx.owner, int(message_id), text, reply_markup=markup)
            except TelegramError as exc:
                if not (exc.not_modified or exc.message_gone):
                    ctx.log.info(f"telegram: editMessageText failed (code {exc.code})")
        return tr.t("cb_source_on" if action == "on" else "cb_source_off")

    # ------------------------------------------------------------------------------------------
    # command menu (the "/" list in Telegram)
    # ------------------------------------------------------------------------------------------
    def ensure_command_menu(self, force: bool = False) -> None:
        marker = f"{__version__}:{self.ctx.settings.language}"
        if not force and self.ctx.state.markers.get("commands") == marker:
            return
        commands = [
            {"command": name, "description": self.tr.t(f"cmd_{name}")[:256]}
            for name in COMMANDS
            if name != "start"
        ]
        try:
            self.ctx.tg.set_my_commands(commands)
            self.ctx.state.markers["commands"] = marker
        except TelegramError as exc:
            self.ctx.log.info(f"telegram: setMyCommands failed (code {exc.code})")


def _split_command(text: str) -> tuple[str, str]:
    """'/Earned@my_bot 500 грн' -> ('earned', '500 грн'); plain text -> ('', text)."""
    text = (text or "").strip()
    if not text.startswith("/"):
        return "", text
    head, _, rest = text.partition(" ")
    if "\n" in head:
        head, _, tail = head.partition("\n")
        rest = f"{tail} {rest}".strip()
    name = head[1:].split("@", 1)[0].lower()
    return name, rest.strip()


def _first_int(text: str) -> int | None:
    match = re.search(r"-?\d+", text or "")
    return int(match.group(0)) if match else None
