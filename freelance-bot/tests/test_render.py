"""Messages: valid Telegram HTML whatever the site sends, and always under the length limit."""

from __future__ import annotations

import json

import pytest

from freelance_bot.currency import Rates, parse_nbu
from freelance_bot.demo import fixture_bytes
from freelance_bot.drafts import build_draft
from freelance_bot.i18n import Translator
from freelance_bot.scoring import Scorer
from freelance_bot.telegram.htmlcheck import telegram_html_problems
from freelance_bot.telegram.render import (
    budget_line, job_keyboard, progress_bar, render_draft_message, render_job, render_job_plain,
    time_ago, visible_length,
)

from conftest import make_job

HOSTILE = [
    '<b>bold</b> & <script>alert(1)</script> "quotes" <a href="http://x.test">link</a>',
    "a < b > c && d &amp; e &lt;tag&gt; </blockquote></b><pre>",
    "🚀🔥💰 emoji title 🇺🇦 with ‍zero‍width and \u202eRTL override",
    "<blockquote expandable>fake quote</blockquote> <tg-spoiler>x</tg-spoiler>",
    "& " * 400,
    "",
]


@pytest.fixture
def rates(now):
    return Rates(uah_per=parse_nbu(json.loads(fixture_bytes("nbu_exchange.json"))), origin="nbu", fetched_at=now)


def card(config, rates, now, lang="ru", **overrides):
    job = make_job(1, now, **overrides)
    scorer = Scorer(config, config.settings({"score_threshold": 0}), rates)
    score = scorer.score(job, now)
    if score.category is None:                  # hostile text has no keywords: render it anyway
        score.category, score.rejected = "sites", None
    draft = build_draft(job, score.category, config)
    return job, score, draft, render_job(job, score, draft, Translator(lang), rates, now)


@pytest.mark.parametrize("text", HOSTILE)
@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_hostile_text_cannot_break_the_markup(config, rates, now, text, lang):
    _, _, _, message = card(config, rates, now, lang, title=text or "x", description=text,
                            skills=[text[:40] or "x", "<i>", "a&b"], source_label=text[:30] or "x")
    assert telegram_html_problems(message) == []
    assert "<script" not in message and "<a href" not in message and "<i>" not in message
    assert visible_length(message) <= 4096


def test_card_shows_everything_the_owner_needs(config, rates, now):
    job, score, draft, message = card(config, rates, now, budget_min=30, budget_max=250, bids=4)
    assert "🌐 <b>Сайты и вёрстка</b> · Stub site" in message
    assert f"<b>{job.title}</b>" in message
    assert "$30–250" in message and "≈ 1\u202f250–10\u202f600 грн" in message       # original + approximate UAH
    assert "4 отклика" in message and "10 мин назад" in message and "HTML, CSS" in message
    assert "Почему подходит" in message and f"{score.score}/100" in message
    assert message.count("<blockquote expandable>") == 1 and message.endswith("</blockquote>")
    assert "Hello" in message                                                           # an English draft for an English job


def test_budget_line_variants(rates, now):
    tr = Translator("ru")
    assert budget_line(make_job(1, now, budget_min=None, budget_max=None), rates, tr) == tr.t("budget_none")
    uah = budget_line(make_job(1, now, budget_min=3000, budget_max=3000, currency="UAH"), rates, tr)
    assert uah == "3\u202f000 грн · ≈ $71"
    hourly = budget_line(make_job(1, now, budget_min=8, budget_max=15, job_type="hourly"), rates, tr)
    assert hourly.startswith("$8–15 " + tr.t("per_hour")) and "≈ 340–640 грн" in hourly
    inr = budget_line(make_job(1, now, budget_min=1500, budget_max=12500, currency="INR", usd_rate=0.012), rates, tr)
    assert inr.startswith("₹1\u202f500–12\u202f500 · ≈ ") and "≈ $18–150" in inr
    unknown = budget_line(make_job(1, now, budget_min=100, budget_max=100, currency="XYZ"), rates, tr)
    assert unknown == "100 XYZ · " + tr.t("rate_unknown")                             # no invented numbers
    no_rates = budget_line(make_job(1, now, budget_min=50, budget_max=50), Rates(), tr)
    assert no_rates == "$50"


@pytest.mark.parametrize("size", [5_000, 60_000])
def test_very_long_text_stays_under_the_limit(config, rates, now, size):
    long_text = ("Очень длинное описание задачи со словами <b>html</b> & css. " * (size // 55))[:size]
    job, score, draft, message = card(config, rates, now, title="Заголовок " * 60, description=long_text,
                                      skills=["навык" * 30] * 12)
    assert visible_length(message) <= 4096 and len(message.encode("utf-16-le")) // 2 <= 4096 * 2
    assert telegram_html_problems(message) == []
    assert "…" in message                                                                # cut, not dropped
    plain = render_job_plain(job, score, Translator("ru"), rates, now)
    assert len(plain) <= 4096 and job.url in plain


def test_emoji_are_counted_the_way_telegram_counts(config, rates, now):
    _, _, _, message = card(config, rates, now, title="🚀" * 500, description="🔥" * 5000)
    assert visible_length(message) <= 4096 and telegram_html_problems(message) == []


def test_a_huge_draft_is_shortened_first(config, rates, now):
    from freelance_bot.drafts import Draft

    job = make_job(1, now)
    score = Scorer(config, config.settings(), rates).score(job, now)
    message = render_job(job, score, Draft(text="Слово и ещё слово. " * 2000, lang="ru"), Translator("ru"), rates, now)
    assert visible_length(message) <= 4096 and job.title in message and telegram_html_problems(message) == []


def test_draft_message_is_copyable_and_escaped():
    message = render_draft_message("Заказ <1> & Co", "Здравствуйте!\n1. <шаг> & всё", Translator("ru"))
    assert telegram_html_problems(message) == []
    assert "<pre>Здравствуйте!\n1. &lt;шаг&gt; &amp; всё</pre>" in message and "&lt;1&gt; &amp; Co" in message
    assert visible_length(render_draft_message("t", "x" * 9000, Translator("ru"))) <= 4096


@pytest.mark.parametrize("status, callbacks", [
    ("new", ["j:ap:7", "j:sv:7", "j:no:7", "j:dr:7"]),
    ("applied", ["j:un:7", "j:dr:7"]),
    ("saved", ["j:un:7", "j:ap:7", "j:dr:7"]),
    ("dismissed", ["j:un:7"]),
])
def test_keyboards(status, callbacks):
    tr = Translator("ru")
    rows = job_keyboard("7", "https://example.com/jobs/1", status, tr)["inline_keyboard"]
    assert rows[0] == [{"text": tr.t("btn_open"), "url": "https://example.com/jobs/1"}]
    assert [b["callback_data"] for row in rows[1:] for b in row] == callbacks
    assert all(len(row) <= 2 for row in rows)
    for row in rows:
        for button in row:
            assert len(button.get("callback_data", "").encode()) <= 64 and button["text"]
    if status == "new":
        texts = [b["text"] for row in rows for b in row]
        assert texts[1:4] == ["Откликнулся ✅", "Сохранить ⭐", "Не интересно 👎"]


def test_keyboard_edge_cases():
    tr = Translator("uk")
    no_url = job_keyboard("1", "javascript:alert(1)", "new", tr)["inline_keyboard"]
    assert all("url" not in b for row in no_url for b in row)
    assert all("url" not in b for row in job_keyboard("1", 'https://x.test/a b"c', "new", tr)["inline_keyboard"] for b in row)
    no_draft = job_keyboard("1", "https://x.test/job", "new", tr, has_draft=False)["inline_keyboard"]
    assert not any(b.get("callback_data", "").startswith("j:dr") for row in no_draft for b in row)
    long_sid = job_keyboard("s" * 200, "https://x.test/job", "new", tr)["inline_keyboard"]
    assert all(len(b.get("callback_data", "")) <= 64 for row in long_sid for b in row)


def test_time_ago_and_progress_bar(now):
    from datetime import timedelta

    tr = Translator("ru")
    assert time_ago(None, now, tr) == ""
    assert time_ago(now, now, tr) == tr.t("ago_now")
    assert time_ago(now - timedelta(minutes=18), now, tr) == "18 мин назад"
    assert time_ago(now - timedelta(hours=5), now, tr) == tr.t("ago_hours", n=5)
    assert time_ago(now - timedelta(days=3), now, tr) == tr.t("ago_days", n=3)
    assert time_ago(now + timedelta(hours=1), now, tr) == tr.t("ago_now")           # a clock skew is not "-60 min"
    assert progress_bar(0) == "▱" * 12 and progress_bar(1.7) == "▰" * 12
    assert progress_bar(0.01).count("▰") == 1 and progress_bar(0.5).count("▰") == 6


@pytest.mark.parametrize("text, problem", [
    ("a < b", "unescaped < or >"), ("Tom & Jerry", "unescaped &"), ("<b>open", "not closed"),
    ("<b><i>x</b></i>", "does not match"), ("<div>x</div>", "not supported"),
    ('<a onclick="x">y</a>', "not allowed"), ("<blockquote><blockquote>x</blockquote></blockquote>", "nested"),
])
def test_the_markup_checker_itself_catches_mistakes(text, problem):
    assert any(problem in found for found in telegram_html_problems(text)), telegram_html_problems(text)


def test_the_markup_checker_accepts_valid_messages():
    ok = '<b>Title</b> &amp; &lt;more&gt; <a href="https://x.test/?a=1&amp;b=2">link</a>\n<blockquote expandable><b>h</b>\ntext</blockquote><pre>x</pre>'
    assert telegram_html_problems(ok) == []
