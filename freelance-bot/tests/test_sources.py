"""Sources: each one turns the documented answer of its site into normalised jobs."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from freelance_bot.config import Secrets
from freelance_bot.demo import FixtureHttp, fixture_bytes
from freelance_bot.net import HttpError, RateLimited
from freelance_bot.sources import SourceError, SourceFormatError, SourceUnavailable, build_sources, source_enabled
from freelance_bot.sources import freelancehunt as fh
from freelance_bot.sources import freelancer as fl
from freelance_bot.sources import rss
from freelance_bot.sources.freelancehunt import FreelancehuntSource
from freelance_bot.sources.freelancer import FreelancerSource
from freelance_bot.sources.rss import RssSource, extract_budget, parse_feed, parse_item

from conftest import FH_TOKEN


def freelancer(config, http, cursor=None, **cfg):
    settings = dict(config.sources["freelancer"])
    settings.update(cfg)
    return FreelancerSource("freelancer", settings, http, Secrets(), cursor if cursor is not None else {}, "ru")


def hunt(config, http, token=FH_TOKEN, **cfg):
    settings = dict(config.sources["freelancehunt"])
    settings.update(cfg)
    return FreelancehuntSource("freelancehunt", settings, http, Secrets(freelancehunt_token=token), {}, "ru")


def feed(config, http, **cfg):
    settings = dict(config.sources["freelance_ua"])
    settings.update(cfg)
    return RssSource("freelance_ua", settings, http, Secrets(), {}, "ru")


# --- registry -----------------------------------------------------------------------------------


def test_build_sources_follows_the_config(config):
    sources = build_sources(config, FixtureHttp(), Secrets(), {})
    assert [s.name for s in sources] == ["freelancer", "freelancehunt", "freelance_ua"]
    assert [s.label for s in sources] == ["Freelancer.com", "Freelancehunt", "Freelance.ua"]
    config.sources["mystery"] = {"type": "no-such-type"}
    assert len(build_sources(config, FixtureHttp(), Secrets(), {})) == 3


def test_source_enabled_respects_the_owner_toggle():
    assert source_enabled("a", {"enabled": True}, {}) is True
    assert source_enabled("a", {"enabled": False}, {}) is False
    assert source_enabled("a", {"enabled": True}, {"a": False}) is False
    assert source_enabled("a", {"enabled": False}, {"a": True}) is True
    assert source_enabled("a", {}, None) is True


# --- Freelancer.com -----------------------------------------------------------------------------


def test_freelancer_normalises_the_example_answer(config, now):
    http = FixtureHttp()
    result = freelancer(config, http).fetch(now)
    jobs = {job.source_id: job for job in result.jobs}
    assert len(jobs) == 12 and result.skipped == 2          # one closed project, one without an id

    job = jobs["39876501"]
    assert job.title == "Fix responsive layout on my landing page (HTML/CSS)"
    assert job.url == "https://www.freelancer.com/projects/html/fix-responsive-layout-landing-page"
    assert (job.budget_min, job.budget_max, job.currency, job.job_type) == (30.0, 250.0, "USD", "fixed")
    assert job.bids == 4 and job.language == "en" and job.source_label == "Freelancer.com"
    assert "HTML" in job.skills and job.uid == "freelancer:39876501"
    assert now - job.posted_at == timedelta(minutes=18)

    assert jobs["39876510"].job_type == "hourly"
    assert jobs["39876509"].currency == "EUR" and jobs["39876509"].usd_rate == pytest.approx(1.08, abs=0.05)
    assert "fulltime" in jobs["39876507"].flags and "urgent" in jobs["39876511"].flags
    # hostile text arrives as plain text: tags and scripts are gone, ordinary "<" and "&" stay
    hostile = jobs["39876511"]
    assert hostile.title == 'Need a web scraper ASAP & "cheap" 🚀 price < $50'
    assert "alert" not in hostile.title and "<i>" not in hostile.description and "href" not in hostile.description
    assert "price & rating" in hostile.description and "5 < pages < 20 && retries" in hostile.description


def test_freelancer_request_matches_the_documented_parameters(config, now):
    http = FixtureHttp()
    freelancer(config, http).fetch(now)
    first = http.calls[0]
    assert first["url"] == "https://www.freelancer.com/api/projects/0.1/projects/active/"
    params = first["params"]
    assert ("limit", 50) in params and ("offset", 0) in params and ("full_description", "true") in params
    assert ("job_details", "true") in params and ("languages[]", "en") in params
    assert ("sort_field", "time_updated") in params
    assert not any(key == "query" for key, _ in params)             # the first call: simply the latest
    assert dict(http.calls[1]["params"])["query"] == "landing page"
    assert "Freelancer-OAuth-V1" not in first["headers"]            # works without a token


def test_freelancer_first_fetch_walks_every_query_then_rotates(config, now):
    http, cursor = FixtureHttp(), {}
    source = freelancer(config, http, cursor)
    queries = config.sources["freelancer"]["queries"]
    source.fetch(now)
    assert http.requests_made == 1 + len(queries) and cursor["primed"] is True

    http.calls.clear()
    source.fetch(now)
    asked = [dict(c["params"]).get("query") for c in http.calls]
    assert asked == [None] + queries[:4] and cursor["next_query"] == 4
    http.calls.clear()
    source.fetch(now)
    assert [dict(c["params"]).get("query") for c in http.calls] == [None] + queries[4:8]


def test_freelancer_sends_the_optional_token(config, now):
    http = FixtureHttp()
    source = FreelancerSource("freelancer", config.sources["freelancer"], http,
                              Secrets(freelancer_token="fl-token-1"), {"primed": True}, "ru")
    source.fetch(now)
    assert http.calls[0]["headers"]["Freelancer-OAuth-V1"] == "fl-token-1"


def test_freelancer_retries_with_minimal_parameters_after_400(config, now):
    def route(url, params):
        if "sort_field" in params:
            return HttpError("www.freelancer.com: HTTP 400", status=400)
        return "freelancer_active.json"

    http = FixtureHttp({"www.freelancer.com": route})
    result = freelancer(config, http, {"primed": True}, queries_per_cycle=1).fetch(now)
    assert len(result.jobs) == 12 and "minimal-params" in result.notes
    assert result.requests == 4                                      # 2 queries, each asked twice


def test_freelancer_401_explains_the_token(config, now):
    http = FixtureHttp({"www.freelancer.com": HttpError("www.freelancer.com: HTTP 401", status=401)})
    with pytest.raises(SourceError, match="may now require a token"):
        freelancer(config, http).fetch(now)


@pytest.mark.parametrize("error", [
    HttpError("www.freelancer.com: timeout"),
    HttpError("www.freelancer.com: HTTP 503", status=503),
    RateLimited("www.freelancer.com: HTTP 429 (too many requests)", status=429),
])
def test_freelancer_stops_asking_a_site_that_is_down(config, now, error):
    http = FixtureHttp({"www.freelancer.com": error})
    with pytest.raises(SourceError):
        freelancer(config, http).fetch(now)
    assert http.requests_made == 1                                   # no hammering with 17 requests


def test_freelancer_partial_failure_keeps_what_worked(config, now):
    calls = {"n": 0}

    def route(url, params):
        calls["n"] += 1
        return HttpError("www.freelancer.com: HTTP 404", status=404) if calls["n"] == 2 else "freelancer_active.json"

    cursor = {"primed": True}
    result = freelancer(config, FixtureHttp({"www.freelancer.com": route}), cursor, queries_per_cycle=2).fetch(now)
    assert len(result.jobs) == 12 and any(note.startswith("partial: 1 of 3") for note in result.notes)


@pytest.mark.parametrize("payload, message", [
    (b"[]", "expected an object"),
    (b'{"status": "success", "result": {"items": []}}', "no result.projects list"),
    (b'{"status": "error", "error_code": "RestExceptionCodes.BAD_REQUEST"}', "API error"),
    (b"<html>blocked</html>", "not JSON"),
])
def test_freelancer_explains_an_unexpected_answer(config, now, payload, message):
    http = FixtureHttp({"www.freelancer.com": payload})
    with pytest.raises((SourceError, HttpError), match=message):
        freelancer(config, http, {"primed": True}, queries_per_cycle=0).fetch(now)


def test_freelancer_parse_project_edge_cases():
    base = "https://www.freelancer.com"
    item = {"id": 5, "title": "<b>Fix</b> my &amp; site", "seo_url": "/php/fix-site", "status": "active"}
    job = fl.parse_project(item, base)
    assert job.title == "Fix my & site" and job.url == base + "/projects/php/fix-site"
    assert job.budget_min is None and job.currency is None and job.bids is None and job.posted_at is None
    assert fl.parse_project({"id": 6, "title": "x y z"}, base).url == base + "/projects/6"
    assert fl.parse_project({"id": 7, "title": "closed", "status": "closed"}, base) is None
    assert fl.parse_project({"id": 8, "title": "frozen", "frontend_project_status": "work_in_progress"}, base) is None
    assert fl.parse_project({"id": 9, "title": "hire me", "hireme": True}, base) is None
    with pytest.raises(KeyError):
        fl.parse_project({"title": "no id"}, base)
    with pytest.raises(ValueError):
        fl.parse_project({"id": 10, "title": "  "}, base)
    with pytest.raises(TypeError):
        fl.parse_project("not a dict", base)
    odd = fl.parse_project({"id": 11, "title": "odd types", "budget": "100", "currency": [], "jobs": "x",
                            "bid_stats": None, "time_submitted": "never"}, base)
    assert odd.budget_top is None and odd.skills == [] and odd.posted_at is None


# --- Freelancehunt ------------------------------------------------------------------------------


def test_freelancehunt_works_without_a_token_and_sends_no_authorization(config, now):
    http = FixtureHttp()
    source = hunt(config, http, token="")
    source.check_available()                                                  # the list is public
    assert len(source.fetch(now).jobs) == 9
    assert all("Authorization" not in call["headers"] for call in http.calls)


def test_freelancehunt_asks_for_a_token_kindly_when_anonymous_access_is_refused(config, now):
    for status in (401, 403):
        refused = HttpError(f"api.freelancehunt.com: HTTP {status}", status=status)
        source = hunt(config, FixtureHttp({"api.freelancehunt.com": refused}), token="")
        with pytest.raises(SourceUnavailable) as info:
            source.fetch(now)
        assert info.value.hint == "source_hint_fh_token"


def test_freelancehunt_normalises_the_example_answer(config, now):
    http = FixtureHttp()
    result = hunt(config, http).fetch(now)
    jobs = {job.source_id: job for job in result.jobs}
    assert len(jobs) == 9 and result.skipped == 1 and result.requests == 2     # a personal offer is skipped

    job = jobs["812301"]
    assert job.title == "Зверстати лендінг за готовим макетом Figma"
    assert job.url.startswith("https://freelancehunt.com/project/")
    assert (job.budget_min, job.currency, job.job_type, job.bids) == (3000.0, "UAH", "fixed", 5)
    assert job.language == "uk" and job.source_label == "Freelancehunt"
    assert jobs["812302"].language == "ru"
    assert jobs["812307"].has_budget is False and jobs["812307"].job_type == "unknown"
    assert "plus_only" in jobs["812308"].flags

    first = http.calls[0]
    assert first["url"] == "https://api.freelancehunt.com/v2/projects"
    assert first["headers"]["Authorization"] == f"Bearer {FH_TOKEN}"
    assert first["headers"]["Accept-Language"] == "ru"
    assert first["params"] == [("page[number]", 1)] and http.calls[1]["params"] == [("page[number]", 2)]


def test_freelancehunt_skill_filter_and_page_limit(config, now):
    http = FixtureHttp()
    hunt(config, http, pages=1, skill_ids="124, 99").fetch(now)
    assert http.calls[0]["params"] == [("page[number]", 1), ("filter[skill_id]", "124,99")]
    assert http.requests_made == 1


def test_freelancehunt_rejected_token_is_explained(config, now):
    http = FixtureHttp({"api.freelancehunt.com": HttpError("api.freelancehunt.com: HTTP 401", status=401)})
    with pytest.raises(SourceError, match="token was rejected"):
        hunt(config, http).fetch(now)


def test_freelancehunt_second_page_failure_keeps_the_first(config, now):
    def route(url, params):
        if int(params.get("page[number]", 1)) > 1:
            return HttpError("api.freelancehunt.com: HTTP 500", status=500)
        return "freelancehunt_projects.json"

    result = hunt(config, FixtureHttp({"api.freelancehunt.com": route})).fetch(now)
    assert len(result.jobs) == 9 and result.notes == ["page 2 failed"]


@pytest.mark.parametrize("payload, message", [
    (b'{"error": {"status": 429, "title": "Too Many Requests"}}', "API error: Too Many Requests"),
    (b'{"projects": []}', "no data list"),
    (b"[1, 2]", "expected an object"),
])
def test_freelancehunt_explains_an_unexpected_answer(config, now, payload, message):
    with pytest.raises(SourceError, match=message):
        hunt(config, FixtureHttp({"api.freelancehunt.com": payload})).fetch(now)


def test_freelancehunt_parse_project_edge_cases(now):
    item = {"id": 1, "attributes": {"name": "Тест <i>проєкту</i>", "description": "Опис без HTML",
                                    "budget": None, "published_at": "2026-12-22T09:00:00+02:00"}}
    job = fh.parse_project(item, now)
    assert job.title == "Тест проєкту" and job.description == "Опис без HTML"
    assert job.url == "https://freelancehunt.com/project/1.html" and job.budget_top is None
    assert job.posted_at.isoformat() == "2026-12-22T07:00:00+00:00"
    expired = {"id": 2, "attributes": {"name": "Старий проєкт", "expired_at": "2026-12-01T00:00:00+02:00"}}
    assert fh.parse_project(expired, now) is None
    city = {"id": 3, "attributes": {"name": "Проєкт у місті", "location": {"city": {"name": "Київ"}},
                                    "is_remote_job": True, "budget": {"amount": 900, "currency": "UAH"}}}
    flags = fh.parse_project(city, now).flags
    assert "located" in flags and "remote_job" in flags
    with pytest.raises(TypeError):
        fh.parse_project({"id": 4}, now)
    with pytest.raises(KeyError):
        fh.parse_project({"attributes": {"name": "x"}}, now)


# --- RSS / Atom ---------------------------------------------------------------------------------


def test_rss_normalises_the_example_feed(config, now):
    http = FixtureHttp()
    result = feed(config, http).fetch(now)
    assert len(result.jobs) == 6 and result.skipped == 0 and result.requests == 1
    assert http.calls[0]["url"] == "https://freelance.ua/orders/rss"
    by_title = {job.title: job for job in result.jobs}
    job = by_title["Потрібен парсер оголошень OLX у Google Таблиці"]
    assert (job.budget_min, job.currency, job.language) == (2500.0, "UAH", "uk")
    assert job.url.startswith("https://freelance.ua/") and job.posted_at is not None
    assert job.source_label == "Freelance.ua" and job.bids is None
    assert by_title["Виправити & меню на сайті"].has_budget is False       # entities decoded, no budget


ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Jobs</title>
  <entry>
    <title>Fix a WordPress plugin</title>
    <link rel="self" href="https://example.org/api/1"/>
    <link rel="alternate" href="https://example.org/jobs/1"/>
    <id>tag:example.org,2026:1</id>
    <updated>2026-12-22T09:30:00Z</updated>
    <summary type="html">&lt;p&gt;Budget: $40-80. Small &lt;b&gt;fix&lt;/b&gt;.&lt;/p&gt;</summary>
    <category term="WordPress"/>
  </entry>
  <entry><title>No link here</title><id>urn:x:2</id></entry>
</feed>""".encode()


def test_atom_feed_is_understood(config, now):
    http = FixtureHttp({"example.org": ATOM})
    result = feed(config, http, url="https://example.org/feed", default_language="en").fetch(now)
    assert len(result.jobs) == 1 and result.skipped == 1
    job = result.jobs[0]
    assert job.url == "https://example.org/jobs/1" and job.skills == ["WordPress"]
    assert (job.budget_min, job.budget_max, job.currency) == (40.0, 80.0, "USD")
    assert job.description == "Budget: $40-80. Small fix." and job.language == "en"
    assert len(job.source_id) == 16                                   # a hash: the id is not a plain token


def test_rss_relative_links_and_short_guids():
    xml = b"""<rss version="2.0"><channel><item><title>Task one here</title><link>/orders/77</link>
    <guid>77</guid><pubDate>Tue, 22 Dec 2026 09:00:00 +0200</pubDate></item></channel></rss>"""
    items, kind = parse_feed(xml)
    job = parse_item(items[0], kind, "s", "S", "uk", "https://site.example")
    assert job.url == "https://site.example/orders/77" and job.source_id == "77"
    assert job.posted_at.isoformat() == "2026-12-22T07:00:00+00:00"


@pytest.mark.parametrize("content, message", [
    (b"", "empty"),
    (b"<html><body>Just a moment...</body></html>", "unknown feed root"),
    (b"not xml at all", "not valid XML"),
    (b'<?xml version="1.0"?><!DOCTYPE rss [<!ENTITY a "aaaa">]><rss><channel/></rss>', "refused"),
    (b'<?xml version="1.0"?><!ENTITY x SYSTEM "file:///etc/passwd"><rss/>', "refused"),
])
def test_bad_feeds_are_refused_with_a_reason(content, message):
    with pytest.raises(SourceFormatError, match=message):
        parse_feed(content)


def test_rss_network_error_becomes_a_source_error(config, now):
    with pytest.raises(SourceError, match="connection error"):
        feed(config, FixtureHttp({})).fetch(now)
    with pytest.raises(SourceError, match="not set"):
        feed(config, FixtureHttp({}), url="").fetch(now)


@pytest.mark.parametrize("text, expected", [
    ("Бюджет: 1 500 грн", (1500.0, 1500.0, "UAH")),
    ("Бюджет 2500 грн.", (2500.0, 2500.0, "UAH")),
    ("Budget: $50-100", (50.0, 100.0, "USD")),
    ("budget 120 USD", (120.0, 120.0, "USD")),
    ("Оплата — 300–200 €", (200.0, 300.0, "EUR")),
    ("Ціна: 1.500 грн", (1500.0, 1500.0, "UAH")),
    ("Вартість: 45,5 usd", (45.5, 45.5, "USD")),
    ("Телефон 0501234567, нужно 200 товаров", (None, None, None)),     # numbers without a budget word
    ("Бюджет обсуждается", (None, None, None)),
    ("Бюджет: 500", (None, None, None)),                                 # no currency: do not guess
    ("", (None, None, None)),
])
def test_extract_budget_is_conservative(text, expected):
    assert extract_budget(text) == expected


def test_fixture_files_are_valid():
    assert json.loads(fixture_bytes("freelancer_active.json"))["status"] == "success"
    assert "data" in json.loads(fixture_bytes("freelancehunt_projects.json"))
    assert json.loads(fixture_bytes("freelancehunt_empty.json"))["data"] == []
    assert isinstance(json.loads(fixture_bytes("nbu_exchange.json")), list)
    assert rss.parse_feed(fixture_bytes("freelance_ua.rss.xml"))[1] == "rss"
