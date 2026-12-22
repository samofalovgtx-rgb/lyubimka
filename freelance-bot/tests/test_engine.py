"""The cycle: first run, de-duplication, the queue and its cap, source failures, quiet logs."""

from __future__ import annotations

from datetime import timedelta

from freelance_bot.net import HttpError
from freelance_bot.sources import SourceError, SourceUnavailable
from freelance_bot.engine import TokenRejected, summary_lines

from conftest import OWNER, STRANGER, TOKEN, FH_TOKEN, StubSource, make_job

import pytest


def jobs(count, now, start=0, **overrides):
    return [make_job(start + i, now, **overrides) for i in range(count)]


# --- first run ------------------------------------------------------------------------------------


def test_first_run_sends_hello_and_only_the_best_five(harness):
    report = harness.cycle()
    assert report.ran and report.bootstrap and report.rates_origin == "nbu"
    assert (report.fetched, report.new, report.matched, report.sent, report.queue_left) == (27, 26, 17, 5, 0)
    assert [s.status for s in report.sources] == ["ok", "ok", "ok"]
    assert len(harness.cards) == 5 and len(harness.tg.sent) == 6          # hello + five jobs
    assert harness.tg.sent[0]["text"].startswith(harness.ctx.tr.t("hello_header"))
    scores = [harness.state.sent[harness.sid_of(m)]["score"] for m in harness.cards]
    assert scores == sorted(scores, reverse=True) and scores[0] >= 90
    assert {harness.state.sent[harness.sid_of(m)]["category"] for m in harness.cards} >= {"sites", "bots", "data"}
    harness.assert_messages_valid()
    assert all(m["chat_id"] == OWNER for m in harness.tg.sent)


def test_second_run_is_silent_when_nothing_is_new(harness):
    harness.cycle()
    sent = len(harness.tg.sent)
    harness.advance(minutes=10)
    report = harness.cycle()
    assert (report.new, report.matched, report.sent) == (0, 0, 0) and len(harness.tg.sent) == sent
    assert report.fetched > 0 and not report.bootstrap


def test_the_same_job_on_two_sites_is_sent_once(harness):
    harness.cycle()
    harness.state.data["queue"].clear()
    titles = [harness.state.sent[sid]["title"] for sid in harness.state.sent]
    # "Нужен Telegram-бот для записи клиентов в салон" is on Freelancehunt and on Freelance.ua
    assert titles.count("Нужен Telegram-бот для записи клиентов в салон") <= 1
    seen = harness.state.data["seen"]
    assert sum(1 for uid in seen if uid.startswith("freelance_ua:")) == 6      # both copies are remembered


def test_nobody_is_written_to_before_start(make_harness):
    harness = make_harness(owner=None)
    report = harness.cycle()
    assert not report.ran and report.reason == "no_owner" and harness.tg.sent == []
    assert harness.http.requests_made == 0 and "send /start" in harness.logs
    assert "waiting for its owner" in "\n".join(summary_lines(report))


# --- queue, cap, de-duplication with controlled jobs ------------------------------------------------


def primed(make_harness, now, source):
    """A harness whose first run is already behind it."""
    harness = make_harness(sources=[source])
    harness.cycle()
    harness.tg.sent.clear()
    return harness


def test_cap_per_cycle_and_score_ordered_queue(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(11, now, bids=3) + [make_job(50, now, bids=0, posted_at=now - timedelta(minutes=1))]
    for index, job in enumerate(source.jobs[:11]):
        job.bids = 3 + index * 6                      # more bids -> lower score

    report = harness.cycle()
    assert (report.new, report.matched, report.sent, report.queue_left) == (12, 12, 8, 4)
    sent_scores = [harness.state.sent[harness.sid_of(m)]["score"] for m in harness.cards]
    queued_scores = [q["score"]["score"] for q in harness.state.queue]
    assert sent_scores == sorted(sent_scores, reverse=True)
    assert min(sent_scores) >= max(queued_scores)                               # the best went first
    assert harness.slept == [1.1] * 7                                           # a polite pause between messages

    harness.advance(minutes=10)
    report = harness.cycle()
    assert (report.new, report.sent, report.queue_left) == (0, 4, 0) and len(harness.cards) == 12
    assert len({harness.state.sent[harness.sid_of(m)]["uid"] for m in harness.cards}) == 12


def test_duplicates_inside_one_answer_and_between_runs(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    first = make_job(1, now)
    twin_other_id = make_job(1, now, source_id="another-id")                    # same text, new id
    source.jobs = [first, first, twin_other_id, make_job(2, now)]
    report = harness.cycle()
    assert (report.fetched, report.new, report.sent) == (4, 2, 2)

    harness.advance(days=3)
    source.jobs = [make_job(1, now, source_id="repost", posted_at=harness.now), make_job(3, now, posted_at=harness.now)]
    report = harness.cycle()
    assert (report.new, report.sent) == (1, 1)                                  # a repost is not sent again


def test_a_source_connected_later_does_not_flood_the_chat(make_harness, now):
    first, late = StubSource("first"), StubSource("late", jobs(12, now, start=100))
    late.unavailable = SourceUnavailable("source_hint_fh_token")
    harness = make_harness(sources=[first, late])
    harness.cycle()
    assert "⚪ <b>Late</b>" in harness.tg.sent[0]["text"]                       # the hello explains the missing token
    harness.tg.sent.clear()
    late.unavailable = None
    report = harness.cycle()
    assert report.new == 12 and report.sent == 5 and report.queue_left == 0     # only the best five, the rest is "seen"


def test_pause_and_quiet_hours_hold_the_queue(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(3, now)
    harness.say("/pause")
    report = harness.cycle()
    assert report.held == "paused" and report.sent == 0 and report.queue_left == 3
    harness.say("/resume")
    harness.say("/quiet 11-14")                                                  # it is 12:00 in Kyiv
    assert harness.cycle().held == "quiet" and not harness.cards
    harness.say("/quiet off")
    assert harness.cycle().sent == 3


def test_a_stop_word_added_later_removes_queued_jobs(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(3, now)
    harness.say("/pause")
    harness.cycle()
    harness.say("/stop_words add landing")
    harness.say("/resume")
    report = harness.cycle()
    assert report.sent == 0 and report.dropped == 3 and report.queue_left == 0


def test_old_queue_entries_expire(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(2, now)
    harness.say("/pause")
    harness.cycle()
    source.jobs = []
    harness.say("/resume")
    harness.advance(hours=80)
    report = harness.cycle()
    assert report.sent == 0 and report.queue_left == 0


# --- source failures --------------------------------------------------------------------------------


def test_one_broken_source_does_not_stop_the_others(make_harness, now):
    good, broken, buggy = StubSource("good", jobs(2, now)), StubSource("broken"), StubSource("buggy")
    broken.error = SourceError("broken.example: HTTP 500")
    buggy.error = KeyError("secret-field")
    harness = make_harness(sources=[broken, buggy, good])
    report = harness.cycle()
    assert [s.status for s in report.sources] == ["failed", "failed", "ok"] and report.sent == 2
    assert report.sources[1].error == "internal error (KeyError)" and "secret-field" not in harness.logs
    assert harness.state.health("broken")["fail_streak"] == 1 and harness.state.bootstrapped


def test_three_failures_give_one_alert_then_silence_then_recovery(make_harness, now):
    source = StubSource("flaky", label="Flaky <site>")
    harness = primed(make_harness, now, source)
    source.error = HttpError("flaky.example: timeout")
    alerts = lambda: [t for t in harness.tg.texts if "Flaky" in t]               # noqa: E731
    for _ in range(2):
        harness.cycle()
        harness.advance(minutes=10)
    assert alerts() == []
    harness.cycle()
    assert len(alerts()) == 1 and "Flaky &lt;site&gt;" in alerts()[0] and "timeout" in alerts()[0]

    calls = source.calls
    for _ in range(40):                                                          # almost seven hours of failures
        harness.advance(minutes=10)
        harness.cycle()
    assert len(alerts()) == 1                                                    # still one message
    assert source.calls - calls < 10                                             # and the site is not hammered

    source.error = None
    harness.advance(hours=7)
    harness.cycle()
    assert len(alerts()) == 2 and harness.state.health("flaky")["fail_streak"] == 0
    harness.assert_messages_valid()


def test_rate_limit_waits_half_an_hour(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.error = SourceError("x.example: HTTP 429 (too many requests)")
    harness.cycle()
    calls = source.calls
    harness.advance(minutes=10)
    assert harness.cycle().sources[0].status == "backoff" and source.calls == calls
    harness.advance(minutes=25)
    harness.cycle()
    assert source.calls == calls + 1


def test_a_source_switched_off_is_not_asked(make_harness, now):
    source = StubSource("stub", jobs(2, now))
    harness = make_harness(sources=[source])
    harness.say("/sources off stub")
    report = harness.cycle()
    assert report.sources[0].status == "off" and source.calls == 0 and not harness.state.bootstrapped


# --- Telegram trouble while sending -------------------------------------------------------------------


def test_flood_limit_keeps_the_job_for_the_next_cycle(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(3, now)
    harness.tg.fail_next("sendMessage", 429, "Too Many Requests: retry after 120", retry_after=120)
    report = harness.cycle()
    assert report.sent == 0 and report.queue_left == 3
    assert harness.cycle().sent == 3


def test_short_flood_wait_is_honoured_and_bad_markup_falls_back_to_plain_text(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(2, now)
    harness.tg.fail_next("sendMessage", 429, "Too Many Requests: retry after 3", retry_after=3)
    assert harness.cycle().sent == 2 and 3.5 in harness.slept

    source.jobs = jobs(1, now, start=10)
    harness.tg.fail_next("sendMessage", 400, "Bad Request: can't parse entities: unsupported start tag")
    assert harness.cycle().sent == 1
    assert harness.tg.sent[-1]["parse_mode"] is None and "https://example.com/jobs/10" in harness.tg.sent[-1]["text"]


def test_blocked_bot_stops_quietly_and_a_rejected_message_is_skipped(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    source.jobs = jobs(2, now)
    harness.tg.fail_next("sendMessage", 403, "Forbidden: bot was blocked by the user")
    report = harness.cycle()
    assert report.held == "blocked" and report.sent == 0 and report.queue_left == 2
    harness.tg.fail_next("sendMessage", 400, "Bad Request: message is too long")
    report = harness.cycle()
    assert (report.sent, report.send_failed, report.queue_left) == (1, 1, 0)


# --- updates, token problems, linger ----------------------------------------------------------------


def test_rejected_token_and_second_copy(harness):
    harness.tg.fail_next("getUpdates", 401, "Unauthorized")
    with pytest.raises(TokenRejected):
        harness.engine.process_updates()
    harness.tg.fail_next("getUpdates", 409, "Conflict: terminated by other getUpdates request")
    assert harness.engine.process_updates() == 0 and harness.engine.conflict and "one place only" in harness.logs
    harness.tg.fail_next("getUpdates", 409, "Conflict: can't use getUpdates method while webhook is active")
    harness.tg.push_message("/help")
    assert harness.engine.process_updates() == 1 and ("deleteWebhook", {}) in harness.tg.calls


def test_updates_are_not_handled_twice(harness):
    harness.say("/help")
    count = len(harness.tg.sent)
    harness.engine.process_updates()
    assert len(harness.tg.sent) == count and harness.state.data["update_offset"] > 500


def test_run_once_answers_commands_then_works(make_harness, now):
    harness = make_harness(owner=None, sources=[StubSource("stub", jobs(2, now))])
    harness.tg.push_message("/start")
    saves = []
    report = harness.engine.run_once(save=lambda: saves.append(1))
    assert report.ran and report.updates == 1 and report.sent == 2 and saves == [1]
    assert harness.state.owner_chat_id == OWNER and len(harness.tg.sent) == 4    # start, hello, two jobs


def test_linger_greets_an_owner_who_arrives_during_the_run(make_harness, now):
    harness = make_harness(owner=None, sources=[StubSource("stub", jobs(1, now))])
    clock = iter(range(0, 10_000, 20))
    harness.engine.monotonic = lambda: float(next(clock))
    polls = {"n": 0}
    original = harness.tg.get_updates

    def get_updates(offset=0, timeout=0, limit=100):
        polls["n"] += 1
        if polls["n"] == 3:
            harness.tg.push_message("/start")
        return original(offset=offset, timeout=timeout, limit=limit)

    harness.tg.get_updates = get_updates
    report = harness.engine.run_once(linger=200)
    assert report.ran and report.sent == 1 and harness.state.owner_chat_id == OWNER


def test_weekly_summary_on_monday_morning_once(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    harness.state.data["created_at"] = (now - timedelta(days=30)).isoformat()
    harness.state.bump("sent", harness.ctx.local_now(), 7)                       # this (soon "last") week
    harness.advance(days=6, hours=-4)                                            # Monday 08:00 Kyiv
    harness.cycle()
    assert not any("Итоги" in t for t in harness.tg.texts)
    harness.advance(hours=1, minutes=30)                                         # Monday 09:30
    harness.cycle()
    harness.advance(minutes=10)
    harness.cycle()
    summaries = [t for t in harness.tg.texts if t.startswith(harness.ctx.tr.t("summary_header", start="21.12", end="27.12"))]
    assert len(summaries) == 1 and "7" in summaries[0]


def test_optional_morning_digest(make_harness, now):
    source = StubSource()
    harness = primed(make_harness, now, source)
    harness.say("/digest 12")
    harness.tg.sent.clear()
    harness.cycle()
    harness.cycle()
    digests = [t for t in harness.tg.texts if t.startswith(harness.ctx.tr.t("digest_header", date="22.12"))]
    assert len(digests) == 1
    harness.assert_messages_valid()


# --- nothing private in the (public) log --------------------------------------------------------------


def test_logs_and_summary_hold_counts_only(harness):
    harness.tg.push_message("/start")
    harness.tg.push_message("/earned 4321 грн тайный клиент")
    harness.tg.push_message("секретный текст сообщения")
    report = harness.engine.run_once()
    harness.say("/status")
    public = harness.logs + "\n" + harness.stream.getvalue() + "\n" + "\n".join(summary_lines(report))
    for private in (str(OWNER), TOKEN, FH_TOKEN, "4321", "тайный", "секретный", "landing page", "Telegram-бот",
                    "Зверстати", "example.com", "freelancehunt.com/project"):
        assert private not in public, private
    assert "cycle: fetched=27 new=26 matched=17 sent=5 queue=0" in public
    assert "source freelancer: ok items=12" in public
    assert "| freelancehunt | ok | 9 | 1 | 2 |" in public


def test_strangers_are_ignored_by_the_engine(harness):
    assert harness.say("/status", chat_id=STRANGER) == ""
    assert harness.press("j:ap:1", chat_id=STRANGER) is None
    assert harness.tg.sent == [] and harness.tg.answers == []
