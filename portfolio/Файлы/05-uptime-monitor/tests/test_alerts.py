import asyncio
from datetime import timedelta
from zoneinfo import ZoneInfo

from conftest import utc

from uptime.alerts import ConsoleNotifier, TelegramNotifier, format_cert, format_down, format_recovery
from uptime.state import CertEvent, DownEvent, RecoveryEvent

KYIV = ZoneInfo("Europe/Kyiv")
URL = "https://pay.example.com/checkout"


def test_down_alert_text():
    event = DownEvent("Сторінка оплати", URL, utc(2026, 12, 21, 12, 3, 12), "HTTP 503 (очікувався 200)", 3)
    text = format_down(event, KYIV)
    assert text.splitlines() == [
        "🔴 НЕ ПРАЦЮЄ: Сторінка оплати",
        "Що сталося: HTTP 503 (очікувався 200)",
        "Не відповідає з 21.12.2026 14:03:12 (3 перевірки поспіль)",
        f"Адреса: {URL}",
    ]


def test_recovery_alert_text_has_period_and_duration():
    event = RecoveryEvent(
        "Сторінка оплати", URL, utc(2026, 12, 21, 12, 3, 12), utc(2026, 12, 21, 12, 11, 40), "HTTP 503 (очікувався 200)"
    )
    lines = format_recovery(event, KYIV).splitlines()
    assert lines[0] == "🟢 ЗНОВУ ПРАЦЮЄ: Сторінка оплати"
    assert lines[1] == "Не працював: 21.12.2026 14:03:12 – 14:11:40"
    assert lines[2] == "Тривалість простою: 8 хв 28 с"
    assert lines[3] == "Остання помилка: HTTP 503 (очікувався 200)"


def test_recovery_over_midnight_shows_both_dates():
    start = utc(2026, 12, 20, 21, 50)
    event = RecoveryEvent("API", URL, start, start + timedelta(hours=3))
    text = format_recovery(event, KYIV)
    assert "20.12.2026 23:50:00 – 21.12.2026 02:50:00" in text
    assert "3 год" in text


def test_english_alerts():
    event = DownEvent("Checkout", URL, utc(2026, 12, 21, 12, 0), "HTTP 500 (expected 200)", 2)
    assert format_down(event, KYIV, "en").startswith("🔴 DOWN: Checkout\nWhat failed: HTTP 500 (expected 200)")
    assert "(2 checks in a row)" in format_down(event, KYIV, "en")


def test_number_of_checks_is_declined():
    texts = {
        n: format_down(DownEvent("Сайт", URL, utc(2026, 12, 21, 12, 0), "HTTP 500", n), KYIV).splitlines()[2]
        for n in (1, 2, 5, 11, 21)
    }
    assert texts[1].endswith("(1 перевірка поспіль)")
    assert texts[2].endswith("(2 перевірки поспіль)")
    assert texts[5].endswith("(5 перевірок поспіль)")
    assert texts[11].endswith("(11 перевірок поспіль)")
    assert texts[21].endswith("(21 перевірка поспіль)")
    one = DownEvent("Site", URL, utc(2026, 12, 21, 12, 0), "HTTP 500", 1)
    assert "(1 check in a row)" in format_down(one, KYIV, "en")


def test_cert_alert_text():
    soon = CertEvent("API каталогу", URL, utc(2026, 12, 30, 18, 0), 9)
    assert "спливає 30.12.2026 (через 9 дн.)" in format_cert(soon, KYIV)
    expired = CertEvent("API каталогу", URL, utc(2026, 12, 20, 18, 0), -1)
    assert "прострочено 20.12.2026" in format_cert(expired, KYIV)


# --- Telegram sender: the HTTP call is replaced, nothing leaves the machine ----


def test_telegram_sends_send_message_payload(no_network):
    calls = []

    async def fake_post(url, payload, timeout):
        calls.append((url, payload, timeout))
        return 200, '{"ok": true}'

    notifier = TelegramNotifier("123:ABC", "-1001234", post=fake_post)
    assert asyncio.run(notifier.send("🔴 НЕ ПРАЦЮЄ: Сайт"))
    assert calls == [
        (
            "https://api.telegram.org/bot123:ABC/sendMessage",
            {"chat_id": "-1001234", "text": "🔴 НЕ ПРАЦЮЄ: Сайт", "disable_web_page_preview": True},
            10.0,
        )
    ]


def test_telegram_error_is_reported_not_raised(no_network):
    errors = []

    async def failing_post(url, payload, timeout):
        return 401, '{"ok":false,"description":"Unauthorized"}'

    notifier = TelegramNotifier("bad", "1", post=failing_post, on_error=errors.append)
    assert asyncio.run(notifier.send("x")) is False
    assert "HTTP 401" in errors[0]


def test_telegram_network_exception_is_caught(no_network):
    errors = []

    async def broken_post(url, payload, timeout):
        raise OSError("network is unreachable")

    notifier = TelegramNotifier("t", "1", post=broken_post, on_error=errors.append)
    assert asyncio.run(notifier.send("x")) is False
    assert "network is unreachable" in errors[0]


def test_telegram_token_never_reaches_the_error_text(no_network):
    """The token is in the request URL, and some errors quote the URL."""
    token = "1234567890:AAH-not-a-real-token"
    errors = []

    async def post_that_quotes_the_url(url, payload, timeout):
        raise ValueError(f"cannot open {url}")

    async def proxy_page(url, payload, timeout):
        return 502, f"<html>The requested URL {url} could not be retrieved</html>"

    for post in (post_that_quotes_the_url, proxy_page):
        notifier = TelegramNotifier(token, "1", post=post, on_error=errors.append)
        assert asyncio.run(notifier.send("x")) is False
    assert len(errors) == 2
    assert all(token not in text and "bot***" in text for text in errors)


def test_telegram_long_message_is_cut_to_limit():
    notifier = TelegramNotifier("t", "1", post=None)
    assert len(notifier.payload("a" * 5000)["text"]) == 4096


def test_console_notifier_prints_block(capsys):
    asyncio.run(ConsoleNotifier(title="СПОВІЩЕННЯ").send("🔴 НЕ ПРАЦЮЄ: Сайт\nЩо сталося: HTTP 500"))
    out = capsys.readouterr().out.splitlines()
    assert out == ["┌ СПОВІЩЕННЯ", "│ 🔴 НЕ ПРАЦЮЄ: Сайт", "│ Що сталося: HTTP 500", "└"]
