"""Builds an HTML page that shows real bot messages in a generic dark chat.

The messages are not drawn by hand: the page runs one full cycle on the example data and
shows exactly what the bot would send. ``docs/preview.png`` is a screenshot of this page.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from .config import Secrets, load_config
from .context import Context
from .demo import FixtureHttp, fixture_now
from .engine import Engine
from .logsafe import SafeLog
from .state import State
from .telegram.fake import FakeTelegram

CHAT = 111

CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; padding: 36px; background: #0b0f14; color: #e6edf3;
  font: 15px/1.45 "Segoe UI", "Noto Sans", "DejaVu Sans", Roboto, Arial, "Noto Color Emoji", sans-serif; }
h1 { font-size: 22px; font-weight: 600; margin: 0 0 6px; }
.lead { color: #8b98a5; margin: 0 0 28px; font-size: 14px; }
.board { display: flex; gap: 28px; align-items: flex-start; }
.phone { width: 440px; flex: none; background: #111820; border: 1px solid #1f2a36; border-radius: 22px; overflow: hidden; }
.bar { display: flex; align-items: center; gap: 12px; padding: 14px 18px; background: #16202b; border-bottom: 1px solid #1f2a36; }
.avatar { width: 38px; height: 38px; border-radius: 50%; background: linear-gradient(135deg, #3b82f6, #22c55e); display: grid; place-items: center; font-weight: 700; color: #fff; }
.name { font-weight: 600; } .sub { font-size: 12px; color: #8b98a5; }
.chat { padding: 16px 14px 20px; display: flex; flex-direction: column; gap: 10px; }
.msg { max-width: 94%; background: #1a2532; border-radius: 16px 16px 16px 6px; padding: 10px 13px 8px; word-wrap: break-word; overflow-wrap: anywhere; }
.msg.me { align-self: flex-end; background: #2b5278; border-radius: 16px 16px 6px 16px; }
.msg a { color: #6cb6ff; text-decoration: none; }
.msg code { background: #0f1720; padding: 1px 5px; border-radius: 5px; font-size: 13px; }
.msg pre { background: #0f1720; padding: 10px; border-radius: 8px; white-space: pre-wrap; font: 13px/1.4 "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace; margin: 6px 0 0; }
.time { text-align: right; font-size: 11px; color: #7d8b99; margin-top: 3px; }
.quote { border-left: 3px solid #4aa3ff; background: #15202c; border-radius: 6px; padding: 6px 10px; margin-top: 2px; position: relative; }
.quote.closed { max-height: 4.6em; overflow: hidden; }
.quote.closed::after { content: "⌄"; position: absolute; right: 8px; bottom: 2px; color: #8fb8e6; font-size: 16px;
  background: linear-gradient(90deg, transparent, #15202c 45%); padding-left: 26px; }
.keys { max-width: 94%; display: flex; flex-direction: column; gap: 5px; margin-top: -4px; }
.row { display: flex; gap: 5px; }
.key { flex: 1; text-align: center; background: #223044; border-radius: 9px; padding: 8px 6px; font-size: 13.5px; color: #dbe7f3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.note { color: #8b98a5; font-size: 12.5px; margin: 14px 4px 0; }
"""


def telegram_to_page(markup: str, open_quote: bool = False) -> str:
    """Telegram HTML -> HTML for the page (the text is already escaped by the bot)."""
    klass = "quote" if open_quote else "quote closed"
    text = re.sub(r"<blockquote[^>]*>", f'<div class="{klass}">', markup).replace("</blockquote>", "</div>")
    parts = re.split(r"(<pre>.*?</pre>)", text, flags=re.S)
    parts = [p if p.startswith("<pre>") else p.replace("\n", "<br>") for p in parts]
    text = "".join(parts)
    return text.replace('</div><br>', "</div>").replace('<br><div class="quote', '<div class="quote')


def _bubble(message: dict[str, Any], time: str, open_quote: bool = False) -> str:
    out = [f'<div class="msg">{telegram_to_page(message["text"], open_quote)}<div class="time">{time}</div></div>']
    rows = (message.get("reply_markup") or {}).get("inline_keyboard") or []
    if rows:
        keys = "".join(
            '<div class="row">' + "".join(f'<div class="key">{html.escape(b.get("text", ""))}</div>' for b in row) + "</div>"
            for row in rows
        )
        out.append(f'<div class="keys">{keys}</div>')
    return "\n".join(out)


def _mine(text: str, time: str) -> str:
    return f'<div class="msg me">{html.escape(text)}<div class="time">{time}</div></div>'


def _phone(title: str, subtitle: str, body: list[str]) -> str:
    return (
        '<div class="phone"><div class="bar"><div class="avatar">Ф</div><div>'
        f'<div class="name">{html.escape(title)}</div><div class="sub">{html.escape(subtitle)}</div></div></div>'
        f'<div class="chat">{"".join(body)}</div></div>'
    )


def collect_messages() -> dict[str, dict[str, Any]]:
    """Run the bot on the example data and pick the messages worth showing."""
    config = load_config()
    now = fixture_now()
    tg = FakeTelegram()
    secrets = Secrets(bot_token="preview", chat_id=CHAT, freelancehunt_token="preview")
    ctx = Context(config, secrets, State(None, now), tg, FixtureHttp(), SafeLog(stream=_Null()),
                  clock=lambda: now, sleep=lambda _s: None, dry_run=True)
    engine = Engine(ctx)
    tg.push_message("/start", chat_id=CHAT)
    engine.run_once()
    picked: dict[str, dict[str, Any]] = {"hello": tg.sent[1]}
    cards = [m for m in tg.sent if (m.get("reply_markup") or {}).get("inline_keyboard")]

    def find(fragment: str) -> dict[str, Any]:
        return next((m for m in cards if fragment in m["text"]), cards[0])

    picked["card_en"] = find("responsive layout")
    picked["card_uk"] = find("Зверстати")
    picked["card_hostile"] = find("web scraper")

    # mark one job as applied, record an income, then ask for the numbers
    sid = next(iter(ctx.state.sent))
    tg.push_callback(f"j:ap:{sid}", chat_id=CHAT)
    tg.push_message("/earned 1500 грн лендинг", chat_id=CHAT)
    engine.process_updates()
    picked["earned"] = tg.sent[-1]
    for command in ("/stats", "/status"):
        tg.push_message(command, chat_id=CHAT)
        engine.process_updates()
        picked[command.strip("/")] = tg.sent[-1]
    return picked


class _Null:
    def write(self, _text: str) -> int:
        return 0

    def flush(self) -> None:
        return None


def build_preview(out: Path) -> Path:
    m = collect_messages()
    phones = [
        _phone("Фриланс-бот", "первый запуск", [
            _mine("/start", "10:00"), _bubble(m["hello"], "10:00"), _bubble(m["card_en"], "10:00"),
        ]),
        _phone("Фриланс-бот", "задание с раскрытым черновиком", [
            _bubble(m["card_uk"], "10:01", open_quote=True),
        ]),
        _phone("Фриланс-бот", "команды", [
            _bubble(m["card_hostile"], "10:01"),
            _mine("/earned 1500 грн лендинг", "18:40"), _bubble(m["earned"], "18:40"),
            _mine("/status", "18:41"), _bubble(m["status"], "18:41"),
        ]),
    ]
    page = (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Примеры сообщений бота</title>'
        f"<style>{CSS}</style></head><body>"
        "<h1>Как выглядят сообщения бота</h1>"
        '<p class="lead">Это настоящий вывод бота на учебных данных: тексты, суммы и кнопки собраны тем же кодом, '
        "что работает в Telegram. Внешний вид чата условный.</p>"
        f'<div class="board">{"".join(phones)}</div></body></html>'
    )
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out
