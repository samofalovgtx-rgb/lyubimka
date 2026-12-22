"""User-facing strings (Ukrainian by default, English with --lang en)."""
from __future__ import annotations

from datetime import datetime

STRINGS = {
    "uk": {
        "tool_tagline": "аналіз логів веб-сервера",
        "files": "файли",
        "period": "період",
        "lines": "рядків",
        "lines_val": "розібрано {parsed}, пропущено пошкоджених: {bad}",
        "auth_lines_val": "auth.log: подій SSH {parsed}, пошкоджених {bad}",
        "damaged_val": "{file}: архів обірваний або пошкоджений, прочитано рядків: {n}",
        "demo": "демо",
        "demo_val": "тестові дані: усі IP з діапазонів для документації, не справжній трафік",
        "traffic": "трафік",
        "traffic_val": "запитів {req}, IP {ips}, обсяг {bytes}, помилки 4xx/5xx {err}",
        "per_hour": "запити/год",
        "codes": "коди",
        "found": "Знайдено інцидентів: {n}",
        "none_found": "Інцидентів за поточними порогами не знайдено.",
        "no_data": "Жодного рядка не розібрано: перевірте шлях до логів і формат (потрібен combined).",
        "flagged": "IP до перевірки: {n}",
        "written": "Збережено",
        "review": "Перегляньте список перед блокуванням: поріг може зачепити й легітимний трафік.",
        "sev_critical": "критичний", "sev_high": "високий", "sev_medium": "середній", "sev_low": "низький",
        "k_ssh_bruteforce": "Підбір пароля SSH",
        "k_http_bruteforce": "Підбір пароля у формі входу",
        "k_path_scan": "Сканування службових шляхів",
        "k_scanner_ua": "Відомий сканер у User-Agent",
        "k_spike": "Сплеск запитів",
        "d_ssh_bruteforce": "невдалих входів: {count}, максимум {peak} за {win} хв; логіни: {users}",
        "d_ssh_success": "Після спроб є успішний вхід: {who}",
        "d_http_bruteforce": "POST із відповіддю 401/403: {count}, максимум {peak} за {win} хв; {paths}",
        "d_path_scan": "відповідей 404 на службові шляхи: {count}, різних шляхів: {distinct}; {paths}",
        "d_path_exposed": "Відповідь 200 на: {paths}",
        "d_scanner_ua": "«{needle}» у User-Agent; запитів: {count}, IP: {nips}",
        "d_spike": "пік: {peak}/хв, зазвичай {base}/хв (×{ratio}); тривалість {minutes} хв, запитів: {total}",
        "d_spike_ips": "основні джерела: {ips}",
        "d_spike_spread": "трафік розподілений, окремих IP не позначено",
        "unit_min": "хв",
        # HTML
        "html_title": "Звіт аналізу логів",
        "demo_chip": "демо-дані",
        "demo_note": "Демо на тестових даних: усі IP-адреси взято з діапазонів, зарезервованих для документації "
                     "(RFC 5737, RFC 3849). Справжніх відвідувачів тут немає.",
        "html_lead": "Проаналізовано {files}. Спершу інциденти, які варто перевірити вручну, далі загальна статистика трафіку.",
        "generated": "Сформовано {when}",
        "kpi_requests": "запитів", "kpi_ips": "унікальних IP", "kpi_bytes": "передано",
        "kpi_errors": "відповідей 4xx/5xx", "kpi_incidents": "інцидентів", "kpi_flagged": "IP до перевірки",
        "sec_timeline": "Запити по годинах",
        "timeline_note": "Кількість запитів за кожну годину. Позначки над графіком показують інциденти.",
        "sec_incidents": "Інциденти",
        "incidents_note": "Відсортовано за серйозністю. Кожен рядок пояснює, що саме спрацювало.",
        "sec_spike": "Сплеск зблизька",
        "spike_note": "Запити за хвилину навколо сплеску. Пунктир показує базову лінію: медіану попередніх {n} хв.",
        "baseline": "базова лінія",
        "sec_flagged": "IP до перевірки",
        "flagged_note": "Зведення по кожній адресі. Той самий список у flagged_ips.csv.",
        "sec_blocklist": "Чернетка блок-листа",
        "blocklist_note": "Скопіюйте лише ті адреси, які ви перевірили. Блокування за IP не зупинить того, хто змінить адресу.",
        "block_internal": "До блок-листа не потрапили внутрішні адреси (loopback, приватні мережі): {ips}. "
                          "Схоже, сервер стоїть за проксі, і справжніх адрес відвідувачів у логах немає.",
        "sec_status": "Коди відповідей",
        "sec_paths": "Найчастіші шляхи",
        "sec_404": "Найчастіші 404",
        "sec_ips": "Найактивніші IP",
        "sec_uas": "User-Agent",
        "sec_bandwidth": "Трафік по днях",
        "sec_parse": "Якість даних",
        "parse_note": "Рядки, які не відповідають формату combined, пропущено й пораховано. Приклади:",
        "parse_clean": "Усі рядки розібрано.",
        "sec_settings": "Пороги цього запуску",
        "col_sev": "рівень", "col_what": "що знайдено", "col_ip": "IP", "col_when": "коли",
        "col_requests": "запитів", "col_bytes": "байт", "col_err": "4xx/5xx", "col_share": "частка",
        "col_reasons": "причини", "col_ssh": "SSH-помилок", "col_404": "404 службових",
        "col_first": "вперше", "col_last": "востаннє", "col_path": "шлях", "col_code": "код",
        "col_ua": "User-Agent", "col_day": "день", "col_count": "кількість", "col_hour": "година",
        "show_table": "Показати таблицю значень",
        "copy": "Копіювати", "copied": "Скопійовано", "copy_manual": "Виділено, скопіюйте вручну",
        "nginx_tab": "nginx (deny)", "ipset_tab": "ipset",
        "no_flagged": "Немає адрес для блокування на рівні «{level}» і вище.",
        "th_ssh": "SSH: від {n} невдалих входів за {w} хв",
        "th_login": "Форма входу: від {n} відповідей 401/403 на POST за {w} хв",
        "th_scan": "Сканування: від {n} відповідей 404 на службові шляхи",
        "th_spike": "Сплеск: від {n} запитів/хв і не менше ×{f} від медіани попередніх {b} хв",
        "footer": "Звіт згенеровано локально. Дані з логів екрановано перед виведенням.",
        "requests_word": "запитів",
        "per_min": "/хв",
        "chart_label": "Графік: запити по годинах з {start} по {end}, максимум {max} за годину.",
        "nav_label": "Розділи звіту",
    },
    "en": {
        "tool_tagline": "web server log analysis",
        "files": "files",
        "period": "period",
        "lines": "lines",
        "lines_val": "parsed {parsed}, skipped as malformed: {bad}",
        "auth_lines_val": "auth.log: SSH events {parsed}, malformed {bad}",
        "damaged_val": "{file}: the archive is cut short or damaged, lines read: {n}",
        "demo": "demo",
        "demo_val": "sample data: every IP is from a documentation range, not real traffic",
        "traffic": "traffic",
        "traffic_val": "requests {req}, IPs {ips}, volume {bytes}, 4xx/5xx {err}",
        "per_hour": "req/hour",
        "codes": "codes",
        "found": "Incidents found: {n}",
        "none_found": "No incidents at the current thresholds.",
        "no_data": "No line was parsed: check the path to the logs and the format (combined is expected).",
        "flagged": "IPs to review: {n}",
        "written": "Saved",
        "review": "Review the list before blocking: a threshold can also catch legitimate traffic.",
        "sev_critical": "critical", "sev_high": "high", "sev_medium": "medium", "sev_low": "low",
        "k_ssh_bruteforce": "SSH password brute force",
        "k_http_bruteforce": "Login form brute force",
        "k_path_scan": "Sensitive path scanning",
        "k_scanner_ua": "Known scanner user agent",
        "k_spike": "Request spike",
        "d_ssh_bruteforce": "failed logins: {count}, up to {peak} in {win} min; usernames: {users}",
        "d_ssh_success": "Successful login after the attempts: {who}",
        "d_http_bruteforce": "POSTs answered 401/403: {count}, up to {peak} in {win} min; {paths}",
        "d_path_scan": "404 responses on sensitive paths: {count}, distinct paths: {distinct}; {paths}",
        "d_path_exposed": "Answered 200 on: {paths}",
        "d_scanner_ua": "“{needle}” in the User-Agent; requests: {count}, IPs: {nips}",
        "d_spike": "peak {peak} req/min against a usual {base} (×{ratio}); lasted {minutes} min, requests: {total}",
        "d_spike_ips": "main sources: {ips}",
        "d_spike_spread": "traffic is spread out, no single IP flagged",
        "unit_min": "min",
        "html_title": "Log analysis report",
        "demo_chip": "sample data",
        "demo_note": "A demo on sample data: every IP address comes from the ranges reserved for documentation "
                     "(RFC 5737, RFC 3849). There are no real visitors here.",
        "html_lead": "Analyzed {files}. Incidents worth a manual look come first, then general traffic statistics.",
        "generated": "Generated {when}",
        "kpi_requests": "requests", "kpi_ips": "unique IPs", "kpi_bytes": "transferred",
        "kpi_errors": "4xx/5xx responses", "kpi_incidents": "incidents", "kpi_flagged": "IPs to review",
        "sec_timeline": "Requests per hour",
        "timeline_note": "Requests in each hour. Markers above the chart show incidents.",
        "sec_incidents": "Incidents",
        "incidents_note": "Sorted by severity. Each row says exactly what triggered it.",
        "sec_spike": "Spike close-up",
        "spike_note": "Requests per minute around the spike. The dashed line is the baseline: the median of the previous {n} min.",
        "baseline": "baseline",
        "sec_flagged": "IPs to review",
        "flagged_note": "One row per address. The same list is in flagged_ips.csv.",
        "sec_blocklist": "Blocklist draft",
        "blocklist_note": "Copy only the addresses you have checked. IP blocking will not stop someone who changes address.",
        "block_internal": "Left out of the blocklist: internal addresses (loopback, private networks): {ips}. "
                          "The server is probably behind a proxy, so the logs do not hold the visitors' real addresses.",
        "sec_status": "Status codes",
        "sec_paths": "Top paths",
        "sec_404": "Top 404s",
        "sec_ips": "Most active IPs",
        "sec_uas": "User agents",
        "sec_bandwidth": "Traffic per day",
        "sec_parse": "Data quality",
        "parse_note": "Lines that do not match the combined format were skipped and counted. Examples:",
        "parse_clean": "Every line was parsed.",
        "sec_settings": "Thresholds for this run",
        "col_sev": "level", "col_what": "finding", "col_ip": "IP", "col_when": "when",
        "col_requests": "requests", "col_bytes": "bytes", "col_err": "4xx/5xx", "col_share": "share",
        "col_reasons": "reasons", "col_ssh": "SSH failures", "col_404": "sensitive 404s",
        "col_first": "first seen", "col_last": "last seen", "col_path": "path", "col_code": "code",
        "col_ua": "User agent", "col_day": "day", "col_count": "count", "col_hour": "hour",
        "show_table": "Show the values as a table",
        "copy": "Copy", "copied": "Copied", "copy_manual": "Selected, copy it manually",
        "nginx_tab": "nginx (deny)", "ipset_tab": "ipset",
        "no_flagged": "No addresses to block at level “{level}” or above.",
        "th_ssh": "SSH: {n}+ failed logins within {w} min",
        "th_login": "Login form: {n}+ POSTs answered 401/403 within {w} min",
        "th_scan": "Scanning: {n}+ 404 responses on sensitive paths",
        "th_spike": "Spike: {n}+ req/min and at least ×{f} the median of the previous {b} min",
        "footer": "Report generated locally. Log data is escaped before output.",
        "requests_word": "requests",
        "per_min": "/min",
        "chart_label": "Chart: requests per hour from {start} to {end}, peak {max} per hour.",
        "nav_label": "Report sections",
    },
}


class T:
    def __init__(self, lang: str = "uk"):
        self.lang = lang if lang in STRINGS else "uk"
        self.s = STRINGS[self.lang]

    def __call__(self, key: str, **kw) -> str:
        text = self.s.get(key) or STRINGS["en"].get(key) or key
        return text.format(**kw) if kw else text

    def num(self, n: float, digits: int = 0) -> str:
        text = f"{n:,.{digits}f}"
        if self.lang == "uk":
            text = text.replace(",", "\u00a0").replace(".", ",")
        return text

    def pct(self, x: float, digits: int = 1) -> str:
        return self.num(x * 100, digits) + "%"

    def bytes(self, n: float) -> str:
        units_uk = ("Б", "КБ", "МБ", "ГБ", "ТБ")
        units_en = ("B", "KB", "MB", "GB", "TB")
        units = units_uk if self.lang == "uk" else units_en
        i = 0
        while abs(n) >= 1024 and i < len(units) - 1:
            n /= 1024
            i += 1
        return f"{self.num(n, 0 if i == 0 else 1)}\u00a0{units[i]}"

    @staticmethod
    def dt(t: datetime | None, with_date: bool = True) -> str:
        if t is None:
            return "-"
        return t.strftime("%Y-%m-%d %H:%M" if with_date else "%H:%M")

    def span(self, a: datetime, b: datetime) -> str:
        if a.date() == b.date():
            return f"{self.dt(a)}–{self.dt(b, False)}"
        return f"{self.dt(a)} – {self.dt(b)}"
