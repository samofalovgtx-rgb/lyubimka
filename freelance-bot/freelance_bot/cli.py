"""Command line: ``python -m freelance_bot <command>``.

run-once   one cycle and exit (GitHub Actions runs this on a schedule)
serve      keep running on your own PC: instant answers, a cycle every few minutes
setup      ask for the bot token once and save it to ``.env`` (used by start.bat)
selftest   live check of the public sources, reported as GitHub annotations
preview    build the picture-ready HTML with example messages
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .ai import AiDrafter
from .config import (
    ENV_FH_TOKEN,
    ENV_TOKEN,
    PROJECT_DIR,
    ConfigError,
    Secrets,
    data_dir,
    load_config,
    load_dotenv,
    looks_like_bot_token,
)
from .context import Context
from .engine import CycleReport, Engine, TokenRejected, summary_lines
from .i18n import Translator
from .logsafe import SafeLog, annotation, in_github, redact, write_summary
from .net import HttpClient
from .state import STATE_FILE, State, load_state, save_state
from .telegram.api import TelegramAPI, TelegramError
from .telegram.fake import FakeTelegram

ENV_LINGER = "FREELANCE_BOT_LINGER_SECONDS"
MAX_LINGER = 540
DRY_RUN_CHAT = 111


def _safe_streams() -> None:
    """Never crash on a console that cannot show an emoji (old Windows code pages)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass


def _where(exc: BaseException) -> str:
    """Where an unexpected error happened: file names and line numbers only, no values."""
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if "freelance_bot" in f.filename]
    return " > ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames[-4:]) or "?"


def _linger_seconds(value: Any) -> float:
    raw = value if value is not None else os.environ.get(ENV_LINGER, "0")
    try:
        seconds = float(str(raw).strip() or 0)
    except ValueError:
        return 0.0
    return max(0.0, min(float(MAX_LINGER), seconds))


def _console_translator() -> Translator:
    try:
        return Translator(str(load_config().general.get("language") or "ru"))
    except ConfigError:
        return Translator("ru")


# --- run-once ---------------------------------------------------------------------------------


def cmd_run_once(args: argparse.Namespace) -> int:
    if args.dry_run:
        return _dry_run(args)
    load_dotenv()
    secrets = Secrets.from_env()
    log = SafeLog(secrets.values())
    if not secrets.bot_token:
        # Not an error: the owner simply has not finished the setup yet.
        message = (
            f"{ENV_TOKEN} is not set yet, so the bot did nothing. Add it: repository Settings -> "
            "Secrets and variables -> Actions -> New repository secret."
        )
        log.notice(message)
        write_summary(["### Freelance bot", "", message])
        return 0
    if not looks_like_bot_token(secrets.bot_token):
        log.error(f"{ENV_TOKEN} does not look like a bot token (expected digits, a colon and a long code). Copy it again from @BotFather.")
        return 1
    try:
        config = load_config()
    except ConfigError as exc:
        log.error(f"configuration problem: {exc}")
        return 1

    state_path = data_dir() / STATE_FILE
    state = load_state(state_path, secrets.bot_token)
    if state.origin in ("undecryptable", "corrupt"):
        log.notice("the saved state could not be read (new token or damaged file): starting from a clean state")
    log.info(f"freelance-bot {__version__}: state {state.origin}")

    ctx = Context(config, secrets, state, TelegramAPI(secrets.bot_token), HttpClient.from_config(config.http), log)
    ctx.drafter = AiDrafter(config.ai, secrets, state.data["ai"], log=log.info)
    engine = Engine(ctx)

    def save() -> None:
        save_state(state_path, secrets.bot_token, state)

    try:
        report = engine.run_once(linger=_linger_seconds(args.linger), save=save)
    except TokenRejected:
        log.error("Telegram rejected the bot token. Copy a fresh one from @BotFather and update the TELEGRAM_BOT_TOKEN secret.")
        return 1
    except Exception as exc:  # noqa: BLE001 - report the kind and the place, never the values
        try:
            save()
        except Exception:  # noqa: BLE001
            pass
        log.error(f"the run failed: {type(exc).__name__} at {_where(exc)}")
        return 1
    save()
    write_summary(summary_lines(report), secrets.values())
    return 0


# --- dry run ----------------------------------------------------------------------------------


def _plain(markup: str) -> str:
    text = re.sub(r"<blockquote[^>]*>", "\n┌─ ", markup)
    text = text.replace("</blockquote>", "\n└─")
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def _print_messages(tg: FakeTelegram, raw: bool) -> None:
    for number, message in enumerate(tg.sent, 1):
        print(f"\n──────── message {number} ────────")
        print(message["text"] if raw else _plain(message["text"]))
        markup = message.get("reply_markup") or {}
        for row in markup.get("inline_keyboard") or []:
            print("  " + "  ".join(f"[ {button.get('text', '')} ]" for button in row))


def _dry_run(args: argparse.Namespace) -> int:
    """Show what the bot would send, without Telegram. Example data unless ``--live``."""
    from .demo import FixtureHttp, fixture_now

    log = SafeLog()
    try:
        config = load_config()
    except ConfigError as exc:
        log.error(f"configuration problem: {exc}")
        return 1
    if args.live:
        load_dotenv()
        now = datetime.now(timezone.utc)
        http: Any = HttpClient.from_config(config.http)
        fh_token = os.environ.get(ENV_FH_TOKEN, "").strip()
    else:
        now = fixture_now()
        http = FixtureHttp()
        fh_token = "dry-run"
    secrets = Secrets(bot_token="dry-run", chat_id=DRY_RUN_CHAT, freelancehunt_token=fh_token)
    log = SafeLog(secrets.values() if args.live else ())
    tg = FakeTelegram()
    ctx = Context(config, secrets, State(None, now), tg, http, log,
                  clock=(lambda: datetime.now(timezone.utc)) if args.live else (lambda: now),
                  sleep=lambda _seconds: None, dry_run=True)
    engine = Engine(ctx)
    for command in ("/start",) + tuple(args.say or ()):
        tg.push_message(command, chat_id=DRY_RUN_CHAT)
    report = engine.run_once()
    for command in ("/status", "/stats"):
        tg.push_message(command, chat_id=DRY_RUN_CHAT)
    engine.process_updates()

    if args.live and in_github():
        print("dry run: message texts are not printed inside GitHub Actions (public logs)")
    else:
        _print_messages(tg, args.raw)
    print()
    for line in summary_lines(report):
        print(line)
    print(f"\ndry run: {len(tg.sent)} messages would be sent; nothing left this computer"
          + ("" if args.live else " (example data, fixed date)"))
    return 0


# --- serve ------------------------------------------------------------------------------------


def cmd_serve(args: argparse.Namespace) -> int:
    load_dotenv()
    tr = _console_translator()
    secrets = Secrets.from_env()
    if not looks_like_bot_token(secrets.bot_token):
        print(tr.t("console_need_token"))
        return 2
    log = SafeLog(secrets.values())
    try:
        config = load_config()
    except ConfigError as exc:
        print(tr.t("console_config_error", error=str(exc)))
        return 1

    tg = TelegramAPI(secrets.bot_token)
    try:
        me = tg.get_me()
        print(tr.t("console_started", username=str(me.get("username") or "?")))
    except TelegramError as exc:
        if exc.code in (401, 404):
            print(tr.t("console_token_rejected"))
            return 1
        print(tr.t("console_no_network"))

    state_path = data_dir() / STATE_FILE
    state = load_state(state_path, secrets.bot_token)
    ctx = Context(config, secrets, state, tg, HttpClient.from_config(config.http), log)
    ctx.drafter = AiDrafter(config.ai, secrets, state.data["ai"], log=log.info)
    engine = Engine(ctx)
    if ctx.owner is None:
        print(tr.t("console_waiting_start"))

    def save() -> None:
        save_state(state_path, secrets.bot_token, state)

    def on_event(name: str) -> None:
        if tr.has(f"console_{name}"):
            print(tr.t(f"console_{name}"))

    try:
        engine.serve(save=save, on_event=on_event)
    except KeyboardInterrupt:
        pass
    except TokenRejected:
        save()
        print(tr.t("console_token_rejected"))
        return 1
    save()
    print(tr.t("console_stopped"))
    return 0


# --- setup ------------------------------------------------------------------------------------


def write_env_value(path: Path, name: str, value: str) -> None:
    """Set ``NAME=value`` in a .env file, keeping every other line as it is."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    kept = [line for line in lines if not re.match(rf"\s*(export\s+)?{re.escape(name)}\s*=", line)]
    kept.append(f"{name}={value}")
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def cmd_setup(args: argparse.Namespace) -> int:
    tr = _console_translator()
    env_path = Path(args.env_file) if args.env_file else PROJECT_DIR / ".env"
    load_dotenv(env_path)
    if looks_like_bot_token(os.environ.get(ENV_TOKEN)) and not args.force:
        print(tr.t("console_setup_done"))
        return 0
    print(tr.t("console_setup_intro"))
    for _ in range(5):
        try:
            token = input(tr.t("console_token_prompt") + " ").strip().strip("\"'")
        except (EOFError, KeyboardInterrupt):
            print()
            return 2
        if looks_like_bot_token(token):
            write_env_value(env_path, ENV_TOKEN, token)
            os.environ[ENV_TOKEN] = token
            print(tr.t("console_token_saved"))
            return 0
        print(tr.t("console_token_bad"))
    return 2


# --- small helpers for CI ---------------------------------------------------------------------


def cmd_selftest(args: argparse.Namespace) -> int:
    from .selftest import run_selftest

    return run_selftest(strict=args.strict)


def cmd_preview(args: argparse.Namespace) -> int:
    from .preview import build_preview

    path = build_preview(Path(args.out))
    print(f"preview written: {path}")
    return 0


def cmd_ci_annotate(args: argparse.Namespace) -> int:
    """Turn a pytest output file into one or two GitHub annotations (the log itself is long)."""
    try:
        text = Path(args.file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        print(annotation("error", "unit tests", "no test output was produced"))
        return 0
    text = redact(re.sub(r"\x1b\[[0-9;]*m", "", text))
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    summary = next((line.strip("= ") for line in reversed(lines) if re.search(r"\b(passed|failed|error|errors)\b", line)), "no summary line")
    failed = [line for line in lines if line.startswith(("FAILED ", "ERROR "))]
    if args.exit_code == 0 and not failed:
        print(annotation("notice", "unit tests", summary))
        return 0
    details = [line for line in lines if line.startswith("E ") or re.match(r"^\S+\.py:\d+: ", line)]
    print(annotation("error", "unit tests", "\n".join([summary] + failed[:25])))
    if details:
        print(annotation("error", "unit tests: details", "\n".join(details[:40])))
    return 0


# --- entry point ------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m freelance_bot", description="Freelance job watcher for Telegram")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    once = sub.add_parser("run-once", help="one cycle and exit")
    once.add_argument("--dry-run", action="store_true", help="print what would be sent (example data, no Telegram)")
    once.add_argument("--live", action="store_true", help="with --dry-run: ask the real sites instead of example data")
    once.add_argument("--raw", action="store_true", help="with --dry-run: print the HTML as it is sent")
    once.add_argument("--say", action="append", metavar="COMMAND", help="with --dry-run: also send this command, e.g. --say '/lang uk'")
    once.add_argument("--linger", type=float, default=None, metavar="SECONDS",
                      help=f"keep answering commands for this long after the cycle (default: ${ENV_LINGER} or 0)")
    once.set_defaults(func=cmd_run_once)

    serve = sub.add_parser("serve", help="run until stopped (your own PC)")
    serve.set_defaults(func=cmd_serve)

    setup = sub.add_parser("setup", help="ask for the bot token and save it to .env")
    setup.add_argument("--force", action="store_true", help="ask even if a token is already saved")
    setup.add_argument("--env-file", default=None, help=argparse.SUPPRESS)
    setup.set_defaults(func=cmd_setup)

    selftest = sub.add_parser("selftest", help="live check of the public sources (GitHub annotations)")
    selftest.add_argument("--strict", action="store_true", help="exit with an error when a required source fails")
    selftest.set_defaults(func=cmd_selftest)

    preview = sub.add_parser("preview", help="write an HTML page with example messages")
    preview.add_argument("--out", default=str(PROJECT_DIR / "docs" / "preview.html"))
    preview.set_defaults(func=cmd_preview)

    ci = sub.add_parser("ci-annotate", help=argparse.SUPPRESS)
    ci.add_argument("file")
    ci.add_argument("exit_code", type=int)
    ci.set_defaults(func=cmd_ci_annotate)
    return parser


def main(argv: list[str] | None = None) -> int:
    _safe_streams()
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)
