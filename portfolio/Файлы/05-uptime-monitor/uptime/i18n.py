"""Texts for alerts, console output and the status page (Ukrainian and English)."""

from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "uk": {
        # check errors
        "err_status": "HTTP {got} (очікувався {expected})",
        "err_keyword": "На сторінці немає тексту «{keyword}»",
        "err_timeout": "Тайм-аут: немає відповіді за {seconds} с",
        "err_connect": "Не вдалося з'єднатися: {detail}",
        "err_tls": "Помилка TLS: {detail}",
        "err_redirects": "Забагато перенаправлень (більше {limit})",
        "err_other": "Помилка запиту: {detail}",
        # alerts
        "alert_down_title": "🔴 НЕ ПРАЦЮЄ: {name}",
        "alert_down_error": "Що сталося: {error}",
        "alert_down_since": "Не відповідає з {since} ({failures} поспіль)",
        "alert_up_title": "🟢 ЗНОВУ ПРАЦЮЄ: {name}",
        "alert_up_period": "Не працював: {start} – {end}",
        "alert_up_duration": "Тривалість простою: {duration}",
        "alert_up_last_error": "Остання помилка: {error}",
        "alert_cert_title": "🟡 СЕРТИФІКАТ: {name}",
        "alert_cert_soon": "TLS-сертифікат спливає {date} (через {days} дн.)",
        "alert_cert_expired": "TLS-сертифікат прострочено {date}",
        "alert_cert_hint": "Оновіть сертифікат, інакше браузери покажуть попередження.",
        "alert_url": "Адреса: {url}",
        # durations
        "dur_s": "{s} с",
        "dur_ms": "{m} хв {s} с",
        "dur_m": "{m} хв",
        "dur_hm": "{h} год {m} хв",
        "dur_h": "{h} год",
        "dur_dh": "{d} дн {h} год",
        "dur_d": "{d} дн",
        # counted nouns: one | few | many (1 перевірка, 2 перевірки, 5 перевірок)
        "n_checks": "{n} перевірка|{n} перевірки|{n} перевірок",
        "n_services": "{n} сервіс|{n} сервіси|{n} сервісів",
        # console
        "con_start": "Моніторинг: {count}, база {db}",
        "con_telegram_on": "Telegram: увімкнено (чат {chat})",
        "con_telegram_off": "Telegram: вимкнено ({reason})",
        "con_telegram_no_env": "немає TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID у .env",
        "con_telegram_flag": "прапорець --no-telegram",
        "con_telegram_failed": "Не вдалося надіслати в Telegram: {detail}",
        "con_alert": "СПОВІЩЕННЯ",
        "con_stopped": "Зупинено.",
        "con_page": "Сторінку статусу оновлено: {path}",
        "con_page_failed": "Не вдалося записати сторінку статусу: {detail}",
        "con_tls_days": "TLS: {days} дн.",
        "con_streak": "[{n}/{k}]",
        # status page
        "page_lang": "uk",
        "page_updated": "Оновлено",
        "page_all_up": "Усі сервіси працюють",
        "page_some_down": "Не працює: {names}",
        "page_unknown": "Ще немає перевірок",
        "page_online": "{n} з {total} працює|{n} з {total} працюють|{n} з {total} працюють",
        "page_90d": "За 90 днів: {pct}",
        "page_cert_soon": "TLS-сертифікат «{name}» спливає через {days} дн. ({date})",
        "page_cert_expired": "TLS-сертифікат «{name}» прострочено ({date})",
        "page_state_up": "Працює",
        "page_state_down": "Не працює",
        "page_state_unknown": "Немає даних",
        "page_down_since": "з {since}",
        "page_h24": "24 год",
        "page_d7": "7 днів",
        "page_d90": "90 днів",
        "page_days_ago": "{n} днів тому",
        "page_today": "сьогодні",
        "page_resp_title": "Час відповіді за 24 год",
        "page_resp_now": "останній",
        "page_resp_avg": "середній",
        "page_resp_p95": "p95",
        "page_ms": "мс",
        "page_legend_title": "Колір дня",
        "page_legend_good": "без збоїв",
        "page_legend_minor": "короткий збій, до 30 хв",
        "page_legend_bad": "простій від 30 хв",
        "page_legend_none": "немає даних",
        "page_incidents": "Інциденти за 90 днів",
        "page_no_incidents": "За 90 днів інцидентів не було.",
        "page_ongoing": "триває",
        "page_lasted": "тривав {duration}",
        "page_table": "Таблиця по днях",
        "page_col_day": "День",
        "page_col_uptime": "Доступність",
        "page_col_checks": "Перевірок",
        "page_col_failed": "Невдалих",
        "page_col_down": "Простій",
        "page_col_avg": "Сер. відповідь",
        "page_tip_checks": "перевірок: {total}, невдалих: {failed}",
        "page_tip_down": "простій {duration}",
        "page_tip_avg": "сер. відповідь {ms} мс",
        "page_tip_nodata": "немає даних",
        "page_strip_label": "{name}: доступність по днях за {days} днів",
        "page_spark_label": "{name}: час відповіді за 24 години, середній {avg} мс",
        "page_footer": "Сторінку згенеровано скриптом make_status_page.py з бази {db}. Дані оновлюються після кожного запуску монітора.",
        "page_tz": "час {tz}",
    },
    "en": {
        "err_status": "HTTP {got} (expected {expected})",
        "err_keyword": "Text “{keyword}” not found on the page",
        "err_timeout": "Timeout: no response within {seconds} s",
        "err_connect": "Could not connect: {detail}",
        "err_tls": "TLS error: {detail}",
        "err_redirects": "Too many redirects (more than {limit})",
        "err_other": "Request failed: {detail}",
        "alert_down_title": "🔴 DOWN: {name}",
        "alert_down_error": "What failed: {error}",
        "alert_down_since": "Not responding since {since} ({failures} in a row)",
        "alert_up_title": "🟢 BACK UP: {name}",
        "alert_up_period": "Was down: {start} – {end}",
        "alert_up_duration": "Downtime: {duration}",
        "alert_up_last_error": "Last error: {error}",
        "alert_cert_title": "🟡 CERTIFICATE: {name}",
        "alert_cert_soon": "TLS certificate expires on {date} (days left: {days})",
        "alert_cert_expired": "TLS certificate expired on {date}",
        "alert_cert_hint": "Renew it, or browsers will show a security warning.",
        "alert_url": "URL: {url}",
        "dur_s": "{s} s",
        "dur_ms": "{m} min {s} s",
        "dur_m": "{m} min",
        "dur_hm": "{h} h {m} min",
        "dur_h": "{h} h",
        "dur_dh": "{d} d {h} h",
        "dur_d": "{d} d",
        "n_checks": "{n} check|{n} checks",
        "n_services": "{n} service|{n} services",
        "con_start": "Monitoring {count}, database {db}",
        "con_telegram_on": "Telegram: on (chat {chat})",
        "con_telegram_off": "Telegram: off ({reason})",
        "con_telegram_no_env": "TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set in .env",
        "con_telegram_flag": "--no-telegram flag",
        "con_telegram_failed": "Could not send to Telegram: {detail}",
        "con_alert": "ALERT",
        "con_stopped": "Stopped.",
        "con_page": "Status page updated: {path}",
        "con_page_failed": "Could not write the status page: {detail}",
        "con_tls_days": "TLS: {days} d",
        "con_streak": "[{n}/{k}]",
        "page_lang": "en",
        "page_updated": "Updated",
        "page_all_up": "All services are up",
        "page_some_down": "Down: {names}",
        "page_unknown": "No checks yet",
        "page_online": "{n} of {total} up",
        "page_90d": "Last 90 days: {pct}",
        "page_cert_soon": "TLS certificate for “{name}” expires on {date} (days left: {days})",
        "page_cert_expired": "TLS certificate for “{name}” expired ({date})",
        "page_state_up": "Up",
        "page_state_down": "Down",
        "page_state_unknown": "No data",
        "page_down_since": "since {since}",
        "page_h24": "24 h",
        "page_d7": "7 days",
        "page_d90": "90 days",
        "page_days_ago": "{n} days ago",
        "page_today": "today",
        "page_resp_title": "Response time, last 24 h",
        "page_resp_now": "latest",
        "page_resp_avg": "average",
        "page_resp_p95": "p95",
        "page_ms": "ms",
        "page_legend_title": "Day colour",
        "page_legend_good": "no issues",
        "page_legend_minor": "short outage, under 30 min",
        "page_legend_bad": "30 min down or more",
        "page_legend_none": "no data",
        "page_incidents": "Incidents, last 90 days",
        "page_no_incidents": "No incidents in the last 90 days.",
        "page_ongoing": "ongoing",
        "page_lasted": "lasted {duration}",
        "page_table": "Day-by-day table",
        "page_col_day": "Day",
        "page_col_uptime": "Uptime",
        "page_col_checks": "Checks",
        "page_col_failed": "Failed",
        "page_col_down": "Downtime",
        "page_col_avg": "Avg response",
        "page_tip_checks": "checks: {total}, failed: {failed}",
        "page_tip_down": "down {duration}",
        "page_tip_avg": "avg response {ms} ms",
        "page_tip_nodata": "no data",
        "page_strip_label": "{name}: daily uptime for the last {days} days",
        "page_spark_label": "{name}: response time for the last 24 hours, average {avg} ms",
        "page_footer": "Generated by make_status_page.py from {db}. It is rebuilt after every monitor run.",
        "page_tz": "{tz} time",
    },
}

TZ_NAMES = {
    "Europe/Kyiv": {"uk": "за київським часом", "en": "Kyiv time"},
    "Europe/Kiev": {"uk": "за київським часом", "en": "Kyiv time"},
    "Europe/Warsaw": {"uk": "за варшавським часом", "en": "Warsaw time"},
    "Europe/London": {"uk": "за лондонським часом", "en": "London time"},
    "UTC": {"uk": "за UTC", "en": "UTC"},
}

MONTHS = {
    "uk": ["січ", "лют", "бер", "квіт", "трав", "черв", "лип", "серп", "вер", "жовт", "лист", "груд"],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
}


def tr(lang: str, key: str, **kwargs: object) -> str:
    """Return the text for ``key`` in ``lang`` (falls back to Ukrainian)."""
    table = TEXTS.get(lang, TEXTS["uk"])
    template = table.get(key) or TEXTS["uk"][key]
    return template.format(**kwargs) if kwargs else template


def count(lang: str, key: str, n: int, **kwargs: object) -> str:
    """A number with its noun in the right form: «1 перевірка», «2 перевірки», «5 перевірок».

    The text for ``key`` lists the forms through "|": one | few | many in
    Ukrainian, one | many in English.
    """
    forms = tr(lang, key).split("|")
    if len(forms) == 3:
        if n % 10 == 1 and n % 100 != 11:
            form = forms[0]
        elif n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
            form = forms[1]
        else:
            form = forms[2]
    else:
        form = forms[0] if n == 1 else forms[-1]
    return form.format(n=n, **kwargs)
