import re
from datetime import timedelta

from conftest import make_config, make_service, utc

from uptime.checks import CheckResult
from uptime.state import DOWN, UP, ServiceState
from uptime.statuspage import render_status_page
from uptime.storage import Incident, Storage

NOW = utc(2026, 12, 21, 12, 0)


def build(tmp_path, down=False):
    shop = make_service(name="Сайт магазину", url="https://shop.example.com/")
    pay = make_service(name="Сторінка оплати", url="https://pay.example.com/checkout")
    storage = Storage(tmp_path / "p.db")
    results = []
    for i in range(0, 3 * 24 * 12):  # 3 days, every 5 minutes
        t = NOW - timedelta(minutes=5 * i)
        results.append(CheckResult(shop.name, t, True, 200, 150.0))
        failed = down and i < 4
        results.append(CheckResult(pay.name, t, not failed, 503 if failed else 200, 210.0, "HTTP 503 (очікувався 200)" if failed else None))
    storage.add_checks(results)
    storage.add_incidents([Incident(pay.name, NOW - timedelta(days=1, hours=2), NOW - timedelta(days=1, hours=1, minutes=35), "HTTP 502 (очікувався 200)")])
    storage.save_state(shop.name, ServiceState(UP))
    storage.save_state(pay.name, ServiceState(DOWN, 4, NOW - timedelta(minutes=15), NOW - timedelta(minutes=15), "HTTP 503 (очікувався 200)") if down else ServiceState(UP))
    return render_status_page(make_config([shop, pay]), storage, NOW, "p.db")


def test_page_all_up(tmp_path):
    html = build(tmp_path)
    assert "Усі сервіси працюють" in html
    assert "2 з 2 працюють" in html
    assert html.count('class="d d-') == 180          # 90 days x 2 services
    assert html.count('class="d d-none"') == 2 * 86  # 72 h of data touch 4 local days
    assert "тривав 25 хв" in html                     # the incident
    assert "HTTP 502 (очікувався 200)" in html


def test_page_with_service_down(tmp_path):
    html = build(tmp_path, down=True)
    assert "Не працює: Сторінка оплати" in html
    assert "overall-down" in html
    assert "з 13:45" in html  # local Kyiv time of the first failure


def test_no_external_resources_except_google_fonts(tmp_path):
    html = build(tmp_path)
    urls = set(re.findall(r'(?:href|src)="(https?://[^"]+)"', html))
    assert all(u.startswith(("https://fonts.googleapis.com", "https://fonts.gstatic.com")) for u in urls), urls
    assert "<script src" not in html


def test_note_from_config_is_shown_and_escaped(tmp_path):
    svc = make_service(name="Сайт", url="https://x.example.com/")
    cfg = make_config([svc])
    storage = Storage(tmp_path / "n.db")
    assert 'class="banner"' not in render_status_page(cfg, storage, NOW)
    cfg.note = "Демо. Сервіси <вигадані>"
    html = render_status_page(cfg, storage, NOW)
    assert '<p class="banner">Демо. Сервіси &lt;вигадані&gt;</p>' in html


def test_one_service_is_singular(tmp_path):
    svc = make_service(name="Сайт", url="https://x.example.com/")
    storage = Storage(tmp_path / "one.db")
    storage.add_check(CheckResult(svc.name, NOW, True, 200, 10.0))
    storage.save_state(svc.name, ServiceState(UP))
    assert "1 з 1 працює<" in render_status_page(make_config([svc]), storage, NOW)


def test_untrusted_names_are_escaped(tmp_path):
    svc = make_service(name="<script>alert(1)</script>", url="https://x.example.com/")
    storage = Storage(tmp_path / "x.db")
    storage.add_check(CheckResult(svc.name, NOW, True, 200, 10.0))
    html = render_status_page(make_config([svc]), storage, NOW)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html
