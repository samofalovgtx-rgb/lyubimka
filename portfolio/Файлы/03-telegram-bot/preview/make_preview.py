"""Генерує preview/chat.html: прев'ю розмови з ботом.

Розмова не намальована вручну. Скрипт проганяє справжні обробники бота
через імітацію Telegram (tests/fake_telegram.py) і бере звідти тексти
й кнопки рівно такими, якими їх надсилає бот.

Запуск із папки 03-telegram-bot:  python preview/make_preview.py
Результат: preview/chat.html. Скріншоти цієї сторінки лежать поза проєктом,
у ../../Скрины/Скриншоты проектов/03-telegram-bot/ (шлях від папки 03-telegram-bot).
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from barbershop import catalog, texts  # noqa: E402
from barbershop.db import Database  # noqa: E402
from barbershop.reminders import send_due_reminders  # noqa: E402
from fake_telegram import FakeTelegram  # noqa: E402

USER = 555
MONDAY = datetime(2026, 12, 21)
TUESDAY = datetime(2026, 12, 22)


def at(day: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m)


async def scenario(tg: FakeTelegram, db: Database) -> None:
    steps = [
        ("11:20", lambda: tg.send(USER, "/start")),
        ("11:20", lambda: tg.press(USER, texts.BTN_BOOK)),
        ("11:21", lambda: tg.press(USER, "Стрижка + борода · 650 грн · 75 хв")),
        ("11:21", lambda: tg.press(USER, "Андрій — класичні стрижки й фейди")),
        ("11:21", lambda: tg.press(USER, "Завтра, 22.12")),
        ("11:22", lambda: tg.press(USER, "13:30")),
        ("11:22", lambda: tg.press(USER, texts.BTN_CONFIRM)),
    ]
    for hhmm, action in steps:
        tg.config.set_now(at(MONDAY, hhmm))
        await action()
    # Наступного дня о 11:30 фонове завдання надсилає нагадування.
    tg.config.set_now(at(TUESDAY, "11:30"))
    await send_due_reminders(tg.bot, db, tg.config.now())


def build_messages() -> list:
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(str(Path(tmp) / "preview.db"))
        db.init()
        # Уже зайнятий час Андрія на вівторок (вигадані записи інших клієнтів).
        for hhmm, service in [("10:00", "haircut"), ("11:00", "combo"), ("15:00", "haircut"), ("19:30", "beard")]:
            db.create_booking(user_id=1, user_name="демо", service_code=service, master_code="andrii",
                              start=at(TUESDAY, hhmm), now=at(MONDAY, "09:00"))
        tg = FakeTelegram(db=db, now=at(MONDAY, "11:20"), admin_id=None)
        asyncio.run(scenario(tg, db))
        return tg.chat(USER)


CHECKS = (
    '<svg class="ticks" viewBox="0 0 18 11" aria-hidden="true"><path d="M1 6l3.2 3.2L10.5 2.5" />'
    '<path d="M7.2 9.2l.8.8L16.5 1.5" /></svg>'
)


def render_message(m) -> str:
    edited = '<span class="edited">змінено</span>' if m.edited else ""
    meta = f'<span class="meta">{edited}{m.sent_at:%H:%M}{CHECKS if m.sender == "user" else ""}</span>'
    if m.sender == "user":
        return f'<div class="row out"><div class="bubble user">{escape(m.text)}{meta}</div></div>'
    keyboard = ""
    if m.markup:
        rows = "".join(
            '<div class="kb-row">'
            + "".join(f'<div class="kb-btn"><span>{escape(b.text)}</span></div>' for b in row)
            + "</div>"
            for row in m.markup.inline_keyboard
        )
        keyboard = f'<div class="kb">{rows}</div>'
    wide = " wide" if m.markup else ""
    # Текст бота вже в HTML-розмітці Telegram (<b>), тому вставляємо як є.
    return (
        f'<div class="row in"><div class="msg{wide}"><div class="bubble bot">{m.text}{meta}</div>'
        f"{keyboard}</div></div>"
    )


def render_page(messages) -> str:
    body, last_day = [], None
    for m in messages:
        if m.sent_at.date() != last_day:
            last_day = m.sent_at.date()
            label = f"{last_day.day} {texts.MONTHS_GEN[last_day.month - 1]}"
            body.append(f'<div class="day"><span>{label}</span></div>')
        body.append(render_message(m))
    return TEMPLATE.replace("{{MESSAGES}}", "\n".join(body)).replace("{{SHOP}}", catalog.SHOP_NAME)


TEMPLATE = """<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Прев'ю: бот запису «{{SHOP}}» (демо)</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Noto+Color+Emoji&display=swap" rel="stylesheet">
<style>
  /* Темна тема прев'ю, у тон темному портфоліо. Розмітка й тексти не змінюються. */
  :root {
    --accent: #93501a;
    --accent-text: #f2a766;
    --chat-bg: #0f1218;
    --bar-bg: #161a22;
    --bubble: #1c212b;
    --button: #242b37;
    --ink: #eceff4;
    --muted: #8f99a8;
    --line: rgba(255,255,255,.07);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; }
  body {
    font-family: "Inter", "Noto Color Emoji", system-ui, sans-serif;
    color: var(--ink);
    background: #07090d;
    color-scheme: dark;
    -webkit-font-smoothing: antialiased;
  }
  .phone {
    width: 100%; max-width: 390px; height: 844px; max-height: 100vh; margin: 0 auto;
    display: flex; flex-direction: column; overflow: hidden;
    background: var(--chat-bg);
  }
  header {
    flex: none; height: 54px; display: flex; align-items: center; gap: 10px;
    padding: 0 12px 0 6px; background: var(--bar-bg);
    border-bottom: 1px solid var(--line);
  }
  header .back { width: 28px; height: 28px; stroke: var(--accent-text); fill: none; stroke-width: 2.4;
    stroke-linecap: round; stroke-linejoin: round; }
  .avatar {
    width: 40px; height: 40px; border-radius: 50%; flex: none;
    display: grid; place-items: center; color: #fff; font-weight: 700; font-size: 15px; letter-spacing: .5px;
    background: linear-gradient(135deg, #c27a3c, #6e3a10);
  }
  .title { flex: 1; min-width: 0; line-height: 1.25; }
  .title b { display: block; font-size: 16px; font-weight: 600; }
  .title small { font-size: 13px; color: var(--muted); }
  header .more { width: 22px; height: 22px; fill: var(--muted); }
  .demo {
    flex: none; padding: 3px 8px; border-radius: 7px; border: 1px solid rgba(242,167,102,.45);
    color: var(--accent-text); font-size: 11px; font-weight: 700; letter-spacing: .8px; text-transform: uppercase;
  }
  .chat {
    flex: 1; overflow-y: auto; padding: 2px 8px 8px;
    background-color: var(--chat-bg);
    background-image: radial-gradient(rgba(255,255,255,.045) 1px, transparent 1.2px);
    background-size: 18px 18px;
    scrollbar-width: none;
  }
  .chat::-webkit-scrollbar { display: none; }
  .chat:focus-visible { outline: 2px solid var(--accent-text); outline-offset: -2px; }
  .day { text-align: center; margin: 6px 0 4px; }
  .day span {
    display: inline-block; padding: 3px 10px; border-radius: 11px;
    background: rgba(28,33,43,.92); color: #b4bcc8; font-size: 12.5px; font-weight: 500;
  }
  .row { display: flex; margin: 4px 0; }
  .row.out { justify-content: flex-end; }
  .msg { display: flex; flex-direction: column; max-width: 86%; }
  .msg.wide { width: 86%; }
  .bubble {
    position: relative; padding: 7px 10px 7px 11px; border-radius: 15px;
    font-size: 14.5px; line-height: 1.36; white-space: pre-wrap; overflow-wrap: anywhere;
    box-shadow: 0 1px 1px rgba(0,0,0,.35);
  }
  .bubble b { font-weight: 600; color: #fff; }
  .bubble.bot { background: var(--bubble); border-bottom-left-radius: 5px; }
  .bubble.user { background: var(--accent); color: #fff; border-bottom-right-radius: 5px; max-width: 78%; }
  .meta {
    float: right; margin: 6px 0 -4px 10px; font-size: 11.5px; color: var(--muted);
    display: inline-flex; align-items: center; gap: 3px; white-space: nowrap; line-height: 1;
  }
  .bubble.user .meta { color: #f6e2cf; }
  .edited { margin-right: 2px; }
  .ticks { width: 16px; height: 10px; fill: none; stroke: currentColor; stroke-width: 1.6;
    stroke-linecap: round; stroke-linejoin: round; }
  .kb { display: flex; flex-direction: column; gap: 4px; margin-top: 4px; }
  .kb-row { display: flex; gap: 4px; }
  .kb-btn {
    flex: 1 1 0; min-width: 0; min-height: 36px; padding: 0 8px; border-radius: 10px;
    display: flex; align-items: center; justify-content: center;
    background: var(--button); color: var(--accent-text);
    border: 1px solid rgba(242,167,102,.18);
    font-size: 13.5px; font-weight: 600; text-align: center;
  }
  .kb-btn span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  footer {
    flex: none; height: 52px; display: flex; align-items: center; gap: 10px; padding: 0 10px;
    background: var(--bar-bg); border-top: 1px solid var(--line);
  }
  footer .menu {
    height: 34px; padding: 0 12px; border-radius: 17px; display: flex; align-items: center; gap: 6px;
    background: var(--accent); color: #fff; font-size: 14px; font-weight: 600;
  }
  footer .menu svg { width: 16px; height: 16px; stroke: #fff; stroke-width: 2.2; fill: none; stroke-linecap: round; }
  footer .input {
    flex: 1; height: 38px; border-radius: 19px; background: #232934; color: #8b94a3;
    display: flex; align-items: center; padding: 0 14px; font-size: 15px;
  }
  footer .mic { width: 24px; height: 24px; stroke: var(--muted); stroke-width: 2; fill: none; stroke-linecap: round; }
  @media (max-width: 380px) {
    /* вузький екран: ширші повідомлення, щоб чотири кнопки з часом вміщалися в ряд */
    .msg { max-width: 94%; }
    .msg.wide { width: 94%; }
    .kb-btn { padding: 0 4px; }
  }
</style>
</head>
<body>
<div class="phone">
  <header>
    <svg class="back" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>
    <div class="avatar">ГК</div>
    <div class="title"><b>{{SHOP}} · запис</b><small>бот</small></div>
    <span class="demo" title="Демо-проєкт: барбершоп вигаданий">демо</span>
    <svg class="more" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/></svg>
  </header>
  <main class="chat" id="chat" tabindex="0" aria-label="Розмова з ботом (демо)">
{{MESSAGES}}
  </main>
  <footer>
    <div class="menu"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>Меню</div>
    <div class="input">Повідомлення</div>
    <svg class="mic" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>
  </footer>
</div>
</body>
</html>
"""


def main() -> None:
    out = Path(__file__).resolve().parent / "chat.html"
    # newline="\n": файл виходить однаковим у Windows і Linux.
    out.write_text(render_page(build_messages()), encoding="utf-8", newline="\n")
    if hasattr(sys.stdout, "reconfigure"):
        # У Windows вивід у файл чи конвеєр іде в кодуванні консолі (cp1251, cp866),
        # де може не бути якоїсь літери зі шляху. Тоді замість помилки буде «?».
        sys.stdout.reconfigure(errors="replace")
    print(f"Записано {out}")


if __name__ == "__main__":
    main()
