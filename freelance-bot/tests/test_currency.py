"""Currency: source rate first, then the NBU (cached), then the fallback table. Never a silent guess."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest

from freelance_bot.currency import (
    Rates, RatesError, fallback_rates, money, parse_nbu, refresh_rates,
)
from freelance_bot.demo import FixtureHttp, fixture_bytes
from freelance_bot.net import HttpError


def nbu_rates(now):
    return Rates(uah_per=parse_nbu(json.loads(fixture_bytes("nbu_exchange.json"))), origin="nbu", fetched_at=now)


def test_parse_nbu_reads_the_documented_format():
    rates = parse_nbu(json.loads(fixture_bytes("nbu_exchange.json")))
    assert rates["USD"] == pytest.approx(42.4567) and rates["EUR"] == pytest.approx(46.1823)
    assert all(len(code) == 3 for code in rates)


def test_parse_nbu_variants_and_garbage():
    rows = [
        {"cc": "usd", "rate": 41.0},
        {"cc": "HUF", "rate": 11.5, "units": 100},              # rate for 100 units
        {"cc": "JPY", "rate": 2.8, "rate_per_unit": 0.28},
        {"cc": "XX", "rate": 5}, {"cc": "BAD", "rate": 0}, {"cc": "NEG", "rate": -3}, "junk", None,
    ]
    assert parse_nbu(rows) == {"USD": 41.0, "HUF": pytest.approx(0.115), "JPY": 0.28}
    with pytest.raises(RatesError, match="expected a list"):
        parse_nbu({"message": "error"})
    with pytest.raises(RatesError, match="no USD"):
        parse_nbu([{"cc": "EUR", "rate": 46}])


def test_conversion_prefers_the_rate_given_by_the_source(now):
    rates = nbu_rates(now)
    assert rates.to_uah(100, "USD") == pytest.approx(4245.67)
    assert rates.to_usd(4245.67, "UAH") == pytest.approx(100)
    assert rates.to_usd(100, "EUR") == pytest.approx(100 * 46.1823 / 42.4567)
    # Freelancer.com says: one INR is 0.012 USD. That wins over our own table.
    assert rates.to_usd(1000, "INR", usd_rate=0.012) == pytest.approx(12.0)
    assert rates.to_uah(1000, "INR", usd_rate=0.012) == pytest.approx(12.0 * 42.4567)
    assert rates.to_uah(50, "uah") == 50 and rates.to_usd(7, "usd") == 7


def test_unknown_currency_is_not_invented(now):
    rates = nbu_rates(now)
    assert rates.to_uah(100, "XYZ") is None and rates.to_usd(100, "XYZ") is None
    assert rates.to_uah(100, None) is None and rates.to_usd(100, "") is None
    empty = Rates()
    assert empty.usd is None and empty.to_usd(100, "UAH") is None and empty.to_uah(5, "UAH") == 5


def test_refresh_uses_the_nbu_and_caches_it(config, now):
    http = FixtureHttp()
    rates, error = refresh_rates(Rates(), config.currency, http, now)
    assert error is None and rates.origin == "nbu" and rates.fetched_at == now and http.requests_made == 1
    assert http.calls[0]["url"].startswith("https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange")

    again, error = refresh_rates(rates, config.currency, http, now + timedelta(hours=3))
    assert again is rates and error is None and http.requests_made == 1          # fresh enough: no request
    refresh_rates(rates, config.currency, http, now + timedelta(hours=13))
    assert http.requests_made == 2


def test_refresh_tries_the_second_address(config, now):
    seen = []

    def route(url, params):
        seen.append(url)
        return HttpError("bank.gov.ua: HTTP 404", status=404) if len(seen) == 1 else "nbu_exchange.json"

    rates, error = refresh_rates(Rates(), config.currency, FixtureHttp({"bank.gov.ua": route}), now)
    assert rates.origin == "nbu" and error is None and "exchangenew" in seen[1]


def test_refresh_falls_back_to_the_config_table(config, now):
    rates, error = refresh_rates(Rates(), config.currency, FixtureHttp({}), now)
    assert rates.origin == "fallback" and "connection error" in error
    assert rates.usd == config.currency["fallback_uah_per"]["USD"] and rates.fetched_at is None


def test_refresh_keeps_the_last_real_rate_when_the_bank_is_down(config, now):
    old = nbu_rates(now - timedelta(days=3))
    rates, error = refresh_rates(old, config.currency, FixtureHttp({"bank.gov.ua": b"<html>oops</html>"}), now)
    assert rates is old and error                                    # stale but real beats the fallback


def test_rates_survive_the_state_round_trip(now):
    rates = nbu_rates(now)
    copy = Rates.from_dict(json.loads(json.dumps(rates.to_dict())))
    assert copy.usd == rates.usd and copy.origin == "nbu" and copy.fetched_at == now
    assert Rates.from_dict(None).origin == "none"
    assert Rates.from_dict({"uah_per": {"USD": "x"}, "fetched_at": "yesterday"}).usd is None
    assert fallback_rates({}).origin == "none"


@pytest.mark.parametrize("args, expected", [
    ((30, 250, "USD"), "$30–250"),
    ((1500, 1500, "UAH"), "1\u202f500 грн"),
    ((None, 100, "EUR"), "€100"),
    ((120, None, "SEK"), "120 SEK"),
    ((12.5, 12.5, "USD"), "$12.5"),
    ((250, 30, "usd"), "$30–250"),
    ((40, 40, "PLN"), "40 zł"),
    ((10, 10, None), "10"),
    ((None, None, "USD"), ""),
    ((0, 0, "USD"), ""),
])
def test_money_formatting(args, expected):
    assert money(*args) == expected
