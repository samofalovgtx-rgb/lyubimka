"""Commands and buttons through the fake Telegram: owner lock, settings, statistics."""

from __future__ import annotations

import json
import re

import pytest

from freelance_bot.config import Secrets
from freelance_bot.i18n import LOCALES_DIR, Translator
from freelance_bot.telegram.handlers import COMMANDS, _split_command, parse_money

from conftest import OWNER, STRANGER, TOKEN, StubSource, make_job


# --- owner lock -------------------------------------------------------------------------------------


def test_first_start_claims_the_bot_and_shows_the_chat_id(make_harness):
    harness = make_harness(owner=None)
    assert harness.say("/help", chat_id=STRANGER) == ""                    # nothing before /start
    assert harness.say("/start", chat_id=-100500, chat_type="group") == ""  # groups cannot claim it
    reply = harness.say("/start", chat_id=OWNER)
    assert harness.state.owner_chat_id == OWNER
    assert f"<code>{OWNER}</code>" in reply and "TELEGRAM_CHAT_ID" in reply
    assert harness.tg.commands and len(harness.tg.commands) == len(COMMANDS) - 1

    assert harness.say("/start", chat_id=STRANGER) == ""                   # the lock holds
    assert harness.say("/status", chat_id=STRANGER) == "" and harness.state.owner_chat_id == OWNER
    assert harness.press("j:ap:1", chat_id=STRANGER) is None
    assert all(m["chat_id"] == OWNER for m in harness.tg.sent)
    assert str(OWNER) not in harness.logs and str(STRANGER) not in harness.logs


def test_chat_id_secret_wins_over_the_saved_owner(make_harness):
    harness = make_harness(owner=STRANGER, secrets=Secrets(bot_token=TOKEN, chat_id=OWNER))
    assert harness.say("/status", chat_id=STRANGER) == ""
    reply = harness.say("/start", chat_id=OWNER)
    assert reply and str(OWNER) not in reply                                # already saved: no need to show it


# --- every command answers with valid markup ----------------------------------------------------------


ALL_COMMANDS = [
    "/start", "/help", "/status", "/stats", "/earned", "/earned 500 грн", "/earned 20 usd лендинг <b>",
    "/earned undo", "/goal", "/goal 300", "/goal 12000 грн", "/saved", "/saved clear", "/pause", "/resume",
    "/minbudget", "/minbudget 800 грн", "/minbudget 20 usd", "/minbudget 0", "/threshold", "/threshold 70",
    "/threshold 500", "/quiet 23-8", "/quiet", "/quiet off", "/digest 9", "/digest", "/digest off",
    "/keywords", "/keywords sites", "/keywords add bots вебхук <x>", "/keywords remove bots вебхук <x>",
    "/keywords add nope word", "/stop_words", "/stop_words add битрикс24", "/stop_words remove битрикс24",
    "/stop_words remove нет-такого", "/sources", "/sources off stub", "/sources on stub", "/lang", "/lang uk",
    "/lang ru", "/unknown", "просто текст", "/STATUS@some_bot",
]


@pytest.mark.parametrize("lang", ["ru", "uk"])
def test_every_command_replies_with_valid_html(make_harness, now, lang):
    harness = make_harness(sources=[StubSource("stub", [make_job(1, now)])])
    harness.cycle()
    harness.say(f"/lang {lang}")
    for command in ALL_COMMANDS:
        if command.startswith("/lang"):
            continue
        reply = harness.say(command)
        assert reply.strip(), command
        assert "{" not in reply, (command, reply)                           # no unfilled placeholders
    harness.assert_messages_valid()


def test_settings_commands_change_the_filters(harness):
    assert "70" in harness.say("/threshold 70") and harness.ctx.settings.score_threshold == 70
    harness.say("/threshold 500")
    assert harness.ctx.settings.score_threshold == 70                       # out of range: unchanged

    harness.cycle()                                                         # loads the NBU rate (42.46)
    harness.say("/minbudget 800 грн")
    assert (harness.ctx.settings.min_budget_uah, harness.ctx.settings.min_budget_usd) == (800.0, 19.0)
    harness.say("/minbudget 20 usd")
    assert (harness.ctx.settings.min_budget_uah, harness.ctx.settings.min_budget_usd) == (850.0, 20.0)
    harness.say("/minbudget 0")
    assert harness.ctx.settings.min_budget_uah == 0 and harness.ctx.settings.min_budget_usd == 0

    harness.say("/quiet 23-8")
    assert harness.ctx.settings.quiet_hours == "23-8"
    harness.say("/quiet off")
    assert harness.ctx.settings.quiet_hours == ""
    harness.say("/goal 450")
    assert harness.ctx.settings.weekly_goal_usd == 450
    harness.say("/pause")
    assert harness.ctx.settings.paused and harness.ctx.tr.t("mode_paused") in harness.say("/status")
    harness.say("/resume")
    assert not harness.ctx.settings.paused
    harness.say("/lang uk")
    assert harness.ctx.tr.lang == "uk" and harness.tg.last_text() == Translator("uk").t("lang_ok")


def test_keywords_and_stop_words_can_be_edited(harness):
    words = harness.state.data["keywords"]
    assert "вебсокет" in harness.say("/keywords add bots Вебсокет*")
    assert words["add"]["bots"] == ["вебсокет*"]
    assert "<b>вебсокет*</b>" in harness.say("/keywords bots")
    harness.say("/keywords add bots вебсокет*")                             # twice: still one
    assert words["add"]["bots"] == ["вебсокет*"]
    harness.say("/keywords remove bots вебсокет*")
    assert words["add"]["bots"] == []

    harness.say("/stop_words remove casino")                                # the owner may allow such sites
    assert words["remove"]["stop"] == ["casino"] and "casino," not in harness.say("/stop_words")
    harness.say("/stop_words add casino")
    assert words["remove"]["stop"] == [] and words["add"].get("stop", []) == []
    harness.say("/stop_words add " + "x" * 80)
    harness.say("/stop_words add !!!")
    assert words["add"].get("stop", []) == []


def test_earnings_goal_and_statistics(harness):
    harness.cycle()
    reply = harness.say("/earned 500 грн")
    assert "500 грн" in reply and "≈ $11.8" in reply and "/earned undo" in reply
    harness.say("/earned 20 usd лендинг для кафе")
    earnings = harness.state.data["earnings"]
    assert [(e["amount"], e["currency"]) for e in earnings] == [(500.0, "UAH"), (20.0, "USD")]
    assert earnings[1]["note"] == "лендинг для кафе" and earnings[0]["usd"] == pytest.approx(11.78, abs=0.01)

    stats = harness.say("/stats")
    assert "$31.8" in stats and "$300" in stats and "11%" in stats and "▰" in stats
    assert Translator("ru").t("stats_sent", n=5) in stats
    assert "500 грн" in harness.say("/earned") and "лендинг для кафе" in harness.say("/earned")
    harness.say("/earned undo")
    assert len(earnings) == 1
    harness.say("/goal 10")
    assert Translator("ru").t("stats_goal_done") in harness.say("/stats")


@pytest.mark.parametrize("text, expected", [
    ("500 грн", (500.0, "UAH", "")), ("20 usd", (20.0, "USD", "")), ("$15.5 landing fix", (15.5, "USD", "landing fix")),
    ("1 500,50 грн", (1500.5, "UAH", "")), ("300", (300.0, "UAH", "")), ("40€", (40.0, "EUR", "")),
    ("25 долларов за бота", (25.0, "USD", "за бота")), ("700 сайт", (700.0, "UAH", "сайт")),
])
def test_parse_money(text, expected):
    assert parse_money(text) == expected


@pytest.mark.parametrize("text", ["", "много", "-5", "0", "грн 500", "99999999999"])
def test_parse_money_rejects_nonsense(text):
    assert parse_money(text) is None


def test_split_command():
    assert _split_command("/Earned@my_bot 500 грн") == ("earned", "500 грн")
    assert _split_command("  /help  ") == ("help", "")
    assert _split_command("hello /help") == ("", "hello /help")
    assert _split_command("/stop_words\nadd x") == ("stop_words", "add x")


# --- buttons ------------------------------------------------------------------------------------------


@pytest.fixture
def with_card(make_harness, now):
    harness = make_harness(sources=[StubSource("stub", [make_job(1, now)])])
    harness.cycle()
    card = harness.cards[0]
    return harness, card, harness.sid_of(card)


def test_buttons_change_status_statistics_and_the_keyboard(with_card):
    harness, card, sid = with_card
    tr, week = harness.ctx.tr, harness.state.week_key(harness.ctx.local_now())
    record = harness.state.sent[sid]

    assert harness.press(f"j:sv:{sid}", message_id=card["message_id"]) == tr.t("cb_saved")
    assert record["status"] == "saved" and harness.state.week_stats(week)["saved"] == 1
    edit = harness.tg.edits[-1]
    assert edit["message_id"] == card["message_id"] and edit["chat_id"] == OWNER
    assert tr.t("btn_saved_done") in json.dumps(edit["reply_markup"], ensure_ascii=False)
    assert record["title"] in harness.say("/saved")

    assert harness.press(f"j:ap:{sid}", message_id=card["message_id"]) == tr.t("cb_applied")
    stats = harness.state.week_stats(week)
    assert (stats["saved"], stats["applied"], record["status"]) == (0, 1, "applied")
    harness.press(f"j:ap:{sid}", message_id=card["message_id"])               # pressed twice: counted once
    assert harness.state.week_stats(week)["applied"] == 1

    assert harness.press(f"j:un:{sid}", message_id=card["message_id"]) == tr.t("cb_new")
    assert harness.press(f"j:no:{sid}", message_id=card["message_id"]) == tr.t("cb_dismissed")
    stats = harness.state.week_stats(week)
    assert (stats["applied"], stats["dismissed"], record["status"]) == (0, 1, "dismissed")
    assert harness.say("/saved") == tr.t("saved_empty")


def test_draft_button_sends_a_copyable_draft(with_card):
    harness, card, sid = with_card
    assert harness.press(f"j:dr:{sid}", message_id=card["message_id"]) == harness.ctx.tr.t("cb_draft_sent")
    draft = harness.tg.sent[-1]
    assert "<pre>" in draft["text"] and draft["reply_to"] == card["message_id"]
    harness.assert_messages_valid()


def test_old_or_broken_buttons_are_handled_quietly(with_card):
    harness, card, sid = with_card
    tr = harness.ctx.tr
    for data in ("j:ap:zzzz", "j:xx:" + sid, "garbage", "", "s:on:nope", "j:ap"):
        assert harness.press(data) == tr.t("cb_stale"), data
    before = harness.logs
    harness.tg.fail_next("answerCallbackQuery", 400, "Bad Request: query is too old and response timeout expired")
    harness.tg.fail_next("editMessageReplyMarkup", 400, "Bad Request: message is not modified")
    assert harness.press(f"j:sv:{sid}", message_id=card["message_id"]) is None
    assert harness.state.sent[sid]["status"] == "saved" and harness.logs == before    # done, and no noise


def test_source_buttons_toggle_and_redraw(with_card):
    harness, _, _ = with_card
    harness.say("/sources")
    view = harness.tg.sent[-1]
    assert view["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "s:off:stub"
    assert harness.press("s:off:stub", message_id=view["message_id"]) == harness.ctx.tr.t("cb_source_off")
    assert harness.state.data["sources_toggle"] == {"stub": False}
    assert harness.tg.edits[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "s:on:stub"
    assert "⏸" in harness.tg.edits[-1]["text"]


def test_status_lists_sources_and_the_freelancehunt_hint(make_harness):
    harness = make_harness(secrets=Secrets(bot_token=TOKEN))                  # no Freelancehunt token
    harness.cycle()
    status = harness.say("/status")
    assert "🟢 <b>Freelancer.com</b>" in status and "🟢 <b>Freelance.ua</b>" in status
    assert "⚪ <b>Freelancehunt</b>" in status and "freelancehunt.com/my/api2" in status
    assert "42.46" in status and "FREELANCEHUNT_TOKEN" in status
    harness.assert_messages_valid()


# --- locale files ---------------------------------------------------------------------------------------


def test_locales_have_the_same_keys_and_placeholders():
    ru = json.loads((LOCALES_DIR / "ru.json").read_text(encoding="utf-8"))
    uk = json.loads((LOCALES_DIR / "uk.json").read_text(encoding="utf-8"))
    assert set(ru) == set(uk)

    def fields(value):
        text = "\n".join(value) if isinstance(value, list) else str(value)
        return sorted(set(re.findall(r"\{(\w+)\}", text)))

    for key in ru:
        assert type(ru[key]) is type(uk[key]), key
        if not key.endswith("_forms"):
            assert fields(ru[key]) == fields(uk[key]), key
    for name in COMMANDS:
        assert f"cmd_{name}" in ru and len(ru[f"cmd_{name}"]) <= 256
