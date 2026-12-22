"""Scoring: four kinds of simple work in UA/RU/EN, stop-lists, the budget rule, the score."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from freelance_bot.config import Secrets
from freelance_bot.currency import Rates, parse_nbu
from freelance_bot.demo import FixtureHttp, fixture_bytes
from freelance_bot.scoring import Scorer, ScoreResult, distinct
from freelance_bot.sources import build_sources

from conftest import make_job


@pytest.fixture
def rates(now):
    return Rates(uah_per=parse_nbu(json.loads(fixture_bytes("nbu_exchange.json"))), origin="nbu", fetched_at=now)


@pytest.fixture
def scorer(config, rates):
    return Scorer(config, config.settings(), rates)


def scored_fixtures(config, rates, now):
    scorer = Scorer(config, config.settings(), rates)
    out = {}
    for source in build_sources(config, FixtureHttp(), Secrets(freelancehunt_token="x"), {}):
        for job in source.fetch(now).jobs:
            out[job.title] = scorer.score(job, now)
    return out


# The example files hold one typical job of every kind in each language.
EXPECTED = {
    "Fix responsive layout on my landing page (HTML/CSS)": "sites",
    "WordPress: contact form is not sending emails": "sites",
    "Convert PSD to HTML responsive page": "sites",
    "Simple Telegram bot for booking appointments": "bots",
    "Python script to merge CSV files and remove duplicates": "bots",
    "Scrape product prices from 3 websites into Excel": "data",
    "Data entry: copy 200 products into Google Sheets": "manual",
    "Зверстати лендінг за готовим макетом Figma": "sites",
    "Наповнення інтернет-магазину товарами (150 карток)": "manual",
    "Потрібен парсер оголошень OLX у Google Таблиці": "data",
    "Нужен Telegram-бот для записи клиентов в салон": "bots",
    "Парсинг цен конкурентов в Excel": "data",
    "Поправить форму обратной связи на сайте": "sites",
    "Сверстать страницу по макету": "sites",
    "Набор текста из PDF в Word, 30 страниц": "manual",
}
REJECTED = {
    "Build a full e-commerce marketplace with iOS app": "stop",
    "Senior React Native developer needed for our product team": "stop",
    "Розробка мобільного застосунку для iOS та Android": "stop",
    "Write 50 positive reviews for my Google Maps listing": "integrity",
    "Написати курсову роботу з економіки": "integrity",
    "Logo design for a coffee shop": "no_category",
    "Налаштувати рекламу в Facebook та Instagram": "no_category",
    "Доработка скрипта Google Sheets": "plus_only",
    "Перенести текст из картинок в таблицу": "budget",          # 200 грн is below the minimum
}


def test_four_kinds_of_work_in_three_languages(config, rates, now):
    results = scored_fixtures(config, rates, now)
    for title, category in EXPECTED.items():
        result = results[title]
        assert result.accepted, (title, result.rejected, result.score)
        assert result.category == category, title
        assert 55 <= result.score <= 100 and result.reasons and result.reasons[0].key == "reason_keywords"
    assert {r.category for t, r in results.items() if t in EXPECTED} == {"sites", "bots", "data", "manual"}


def test_unsuitable_jobs_are_filtered_with_a_reason(config, rates, now):
    results = scored_fixtures(config, rates, now)
    for title, reason in REJECTED.items():
        result = next(r for t, r in results.items() if t.startswith(title))
        assert result.rejected == reason and result.score == 0, title


@pytest.mark.parametrize("title", [
    "Нужен сеньор разработчик на полный рабочий день",            # ru stop
    "Сайт для казино, нужна вёрстка лендинга",                       # ru stop
    "Потрібен сайт: мобільний додаток для ios теж",                  # uk stop
    "Landing page for a crypto exchange",                             # en stop
])
def test_stop_words_in_each_language(scorer, now, title):
    assert scorer.score(make_job(1, now, title=title), now).rejected == "stop"


@pytest.mark.parametrize("title", [
    "Нужна накрутка подписчиков, сделать скрипт",                    # ru
    "Скрипт для регистрации аккаунтов и обхода капчи",              # ru
    "Потрібно написати відгуки про магазин",                         # uk
    "Скрипт: масова розсилка повідомлень",                           # uk
    "Bot for bulk account creation and captcha bypass",               # en
    "Do my homework: python script",                                  # en
])
def test_integrity_filter_in_each_language(config, rates, scorer, now, title):
    job = make_job(1, now, title=title)
    assert scorer.score(job, now).rejected == "integrity"
    config.general["integrity_filter"] = False                       # the owner may switch it off
    assert Scorer(config, config.settings(), rates).score(job, now).rejected != "integrity"


def test_ordinary_words_do_not_trip_the_filters(scorer, now):
    for title in ("Сайт зламався після оновлення, треба виправити верстку",
                  "Add a reviews section to my landing page",
                  "Simple bot to remind my students about classes"):
        assert scorer.score(make_job(1, now, title=title), now).rejected not in ("integrity", "stop"), title


# --- budget: from 500 UAH / 12 USD; jobs without a budget are shown -------------------------------


@pytest.mark.parametrize("amount, currency, ok", [
    (499, "UAH", False), (500, "UAH", True), (11, "USD", False), (12, "USD", True),
    (10, "EUR", False), (15, "EUR", True),                            # converted with the NBU rate
    (500, "XYZ", True),                                               # unknown currency: no guessing
])
def test_minimum_budget(scorer, now, amount, currency, ok):
    result = scorer.score(make_job(1, now, budget_min=amount, budget_max=amount, currency=currency), now)
    assert (result.rejected != "budget") is ok
    assert ok or result.rejected == "budget"


def test_budget_uses_the_top_of_a_range_and_skips_hourly(scorer, now):
    assert scorer.score(make_job(1, now, budget_min=5, budget_max=30), now).accepted
    assert scorer.score(make_job(1, now, budget_min=3, budget_max=8, job_type="hourly"), now).accepted
    inr = make_job(1, now, budget_min=600, budget_max=600, currency="INR", usd_rate=0.012)   # about $7
    assert scorer.score(inr, now).rejected == "budget"


def test_jobs_without_a_budget_are_shown_by_default(config, rates, scorer, now):
    job = make_job(1, now, budget_min=None, budget_max=None, currency=None)
    result = scorer.score(job, now)
    assert result.accepted and result.budget_usd is None
    config.general["show_no_budget"] = False
    assert Scorer(config, config.settings(), rates).score(job, now).rejected == "no_budget"


def test_owner_settings_change_the_budget_rule(config, rates, now):
    settings = config.settings({"min_budget_uah": 2000, "min_budget_usd": 50})
    scorer = Scorer(config, settings, rates)
    assert scorer.score(make_job(1, now, budget_min=40, budget_max=40), now).rejected == "budget"
    assert scorer.score(make_job(1, now, budget_min=1500, budget_max=1500, currency="UAH"), now).rejected == "budget"


# --- other hard filters and the score itself ------------------------------------------------------


def test_flags_language_and_age(scorer, now):
    assert scorer.score(make_job(1, now, flags=["fulltime"]), now).rejected == "stop"
    assert scorer.score(make_job(1, now, flags=["local"]), now).rejected == "local"
    assert scorer.score(make_job(1, now, flags=["plus_only"]), now).rejected == "plus_only"
    assert scorer.score(make_job(1, now, language="de"), now).rejected == "language"
    assert scorer.score(make_job(1, now, posted_at=now - timedelta(hours=80)), now).rejected == "old"
    assert scorer.score(make_job(1, now, posted_at=None), now).accepted


def test_fresh_jobs_with_few_bids_score_higher(scorer, now):
    best = scorer.score(make_job(1, now, bids=2, posted_at=now - timedelta(minutes=5)), now)
    crowded = scorer.score(make_job(1, now, bids=70, posted_at=now - timedelta(minutes=5)), now)
    stale = scorer.score(make_job(1, now, bids=2, posted_at=now - timedelta(hours=50)), now)
    assert best.score > crowded.score and best.score > stale.score
    keys = [r.key for r in best.reasons]
    assert "reason_fresh" in keys and "reason_few_bids" in keys


def test_hard_jobs_and_warning_words_lose_points(scorer, now):
    simple = scorer.score(make_job(1, now), now)
    hard = scorer.score(make_job(1, now, description="Build the landing page from scratch with React, "
                                 "backend on Django and docker, scalable architecture."), now)
    assert simple.difficulty == "easy" and hard.difficulty == "hard" and hard.score < simple.score
    assert any(r.key == "reason_warn_hard" for r in hard.reasons)
    longterm = scorer.score(make_job(1, now, description="Fix HTML and CSS. Long-term, expert only, unpaid test first."), now)
    assert longterm.score <= simple.score - 20 and any(r.key == "reason_warn_penalty" for r in longterm.reasons)


def test_threshold_rejects_weak_matches(config, rates, now):
    job = make_job(1, now, bids=70, posted_at=now - timedelta(hours=50), flags=["nda"],
                   description="Fix HTML. Long-term, expert only.")
    low = Scorer(config, config.settings({"score_threshold": 0}), rates).score(job, now)
    high = Scorer(config, config.settings({"score_threshold": 90}), rates).score(job, now)
    assert low.accepted and high.rejected == "low_score" and high.score == low.score > 0


def test_owner_keyword_changes_are_applied(config, rates, now):
    job = make_job(1, now, title="Настроить зюйдвест для amoCRM", description="Нужно быстро настроить эту штуку.",
                   skills=[])
    assert Scorer(config, config.settings(), rates).score(job, now).rejected == "no_category"
    added = {"add": {"bots": ["зюйдвест*"]}, "remove": {}}
    assert Scorer(config, config.settings(), rates, added).score(job, now).category == "bots"
    stopped = {"add": {"stop": ["amocrm"], "bots": ["зюйдвест*"]}, "remove": {}}
    assert Scorer(config, config.settings(), rates, stopped).score(job, now).rejected == "stop"
    removed = {"add": {}, "remove": {"stop": ["casino"]}}
    casino = make_job(2, now, title="Landing page for a casino night party")
    assert Scorer(config, config.settings(), rates, removed).score(casino, now).rejected != "stop"


def test_score_result_survives_the_queue_round_trip(scorer, now):
    result = scorer.score(make_job(1, now), now)
    copy = ScoreResult.from_dict(json.loads(json.dumps(result.to_dict())))
    assert (copy.score, copy.category, copy.difficulty) == (result.score, result.category, result.difficulty)
    assert [r.key for r in copy.reasons] == [r.key for r in result.reasons] and copy.accepted


def test_distinct_drops_repeats_and_parts():
    assert distinct(["scraper", "web scraper", "scraper", "excel"]) == ["web scraper", "excel"]
