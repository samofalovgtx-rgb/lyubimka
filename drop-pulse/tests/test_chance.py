"""Вкладка «Шанс»: подписи под процентами, шанс «хорошего дропа», апгрейд по множителям, API и файлы окна."""
import json
import re
import shutil
import subprocess
import sys
import time

import pytest

from drop_pulse import chance, license as L, verdict
from drop_pulse.gui.app import single_instance
from drop_pulse.model import Drop
from drop_pulse.odds import case_stats, site_overall, to_payload
from drop_pulse.store import Store
from test_gui import H, env, run  # noqa: F401 — env подключается как фикстура


def _drops(case, items, src="t", t0=1_700_000_000):
    out, k = [], 0
    for item, price, count in items:
        for _ in range(count):
            out.append(Drop(t0 + k, src, "case", case, item, price, uid=f"{case}-{k}"))
            k += 1
    return out


# ---------- подписи ----------

def test_levels_follow_bounds():
    assert [verdict.level_of(p) for p in (0, 0.2499, 0.25, 0.449, 0.45, 0.649, 0.65, 1)] == \
        ["no", "no", "risk", "risk", "ok", "ok", "high", "high"]


def test_case_labels_are_the_ones_shown_under_percent():
    assert verdict.case_verdict(0.10, 0.95)["label"] == "не стоит открывать"
    assert verdict.case_verdict(0.30, 0.95)["label"] == "рискованно"
    assert verdict.case_verdict(0.50, 0.95)["label"] == "можно открывать"
    assert verdict.case_verdict(0.70, 0.95)["label"] == "высокий шанс — можно открывать"
    assert verdict.upgrade_verdict(0.70, 0.95)["label"] == "высокий шанс — можно кидать"
    assert verdict.upgrade_verdict(0.10)["label"] == "не стоит кидать"


def test_low_return_lowers_label_one_step_but_not_below_bottom():
    v = verdict.case_verdict(0.70, 0.60)
    assert v["level"] == "ok" and v["lowered"] and "ниже" in v["why"]
    assert verdict.case_verdict(0.70, 0.85)["level"] == "high"          # ровно на границе — не понижается
    v = verdict.case_verdict(0.10, 0.30)
    assert v["level"] == "no" and not v["lowered"]
    v = verdict.upgrade_verdict(0.50, 0.89)
    assert v["level"] == "risk" and v["lowered"]
    assert verdict.upgrade_verdict(0.50, 0.90)["level"] == "ok"


def test_unknown_has_no_level():
    for v in (verdict.case_verdict(None), verdict.upgrade_verdict(None)):
        assert v["level"] is None and v["label"] == "оценки нет" and v["why"]


def test_why_says_how_often_in_plain_words():
    assert "4 раза из 10" in verdict.case_verdict(0.42, 0.97)["why"]
    assert "5 раз из 10" in verdict.upgrade_verdict(0.515, 1.03)["why"]
    assert "1 раз из 5" in verdict.upgrade_verdict(0.206, 1.03)["why"]
    assert "почти всегда" in verdict.case_verdict(0.97, 1.0)["why"]


def test_scale_covers_zero_to_hundred_without_gaps():
    sc = verdict.scale()
    assert [z["level"] for z in sc] == list(verdict.LEVELS)
    assert sc[0]["from"] == 0 and sc[-1]["to"] == 1
    assert all(a["to"] == b["from"] for a, b in zip(sc, sc[1:]))


# ---------- расчёт вкладки ----------

def _payload():
    drops = (_drops("Full", [("Knife", 1000, 2), ("AWP", 500, 3), ("M4", 200, 5), ("AK", 120, 10), ("P250", 20, 80)])      # цена 100
             + _drops("Show", [("Knife", 900, 20), ("AK", 150, 70), ("P250", 10, 10)])                      # витрина
             + _drops("Few", [("AK", 150, 3)]))
    cfg = {"name": "t", "currency": "₽"}
    stats = case_stats(drops, prices={"Full": 100, "Show": 100, "Few": 100})
    return to_payload(cfg, stats, drops), stats


def test_tiers_count_drops_much_pricier_than_case():
    payload, stats = _payload()
    full = next(c for c in payload["cases"] if c["name"] == "Full")
    assert full["status"] == "rated" and full["profit"] == pytest.approx(0.20)
    assert full["tiers"] == {"2": pytest.approx(0.10), "5": pytest.approx(0.05), "10": pytest.approx(0.02)}
    ov = site_overall(stats)
    assert ov["cases_used"] == 1 and ov["n_priced"] == 100 and ov["tiers"]["5"] == pytest.approx(0.05)
    assert payload["overall"]["verdict"]["level"] in verdict.LEVELS
    show = next(c for c in payload["cases"] if c["name"] == "Show")
    assert show["status"] == "showcase" and show["verdict"]["level"] is None and show["tiers"] is not None
    few = next(c for c in payload["cases"] if c["name"] == "Few")
    assert few["status"] == "little" and "мало данных" in few["verdict"]["why"]


def test_case_rows_put_rated_first_and_hide_showcase_numbers():
    payload, _ = _payload()
    rows = chance.case_rows(payload["cases"])
    assert rows[0]["name"] == "Full" and rows[0]["profit"] == pytest.approx(0.20) and rows[0]["tiers"]
    show = next(r for r in rows if r["name"] == "Show")
    assert show["profit"] is None and show["tiers"] is None and show["feed_share"] == pytest.approx(0.9)
    assert show["per_open"] is None                                    # по витрине «в среднем с открытия» не считается


def test_upgrade_rows_three_sources():
    approx = chance.upgrade_rows([], None)
    assert approx["source"] != "site" and [r["mult"] for r in approx["rows"]] == [1.5, 2.0, 3.0, 5.0, 10.0]
    x2 = approx["rows"][1]
    assert x2["lo"] == pytest.approx(0.425) and x2["hi"] == pytest.approx(0.5) and x2["ev"] is None
    assert x2["verdict"]["level"] == "risk"                             # подпись — по нижней границе 42,5%

    site = chance.upgrade_rows([], {"coef": 1.03, "cap": 0.75})
    assert site["source"] == "site" and site["cap_mult"] == pytest.approx(1.03 / 0.75)
    x2 = site["rows"][1]
    assert x2["chance"] == pytest.approx(0.515) and x2["lo"] is None and x2["verdict"]["level"] == "ok"
    assert site["rows"][0]["verdict"]["label"] == "высокий шанс — можно кидать"
    assert site["rows"][-1]["verdict"]["label"] == "не стоит кидать"

    checks = chance.upgrade_rows([{"stake": 500, "target": 1500, "chance": 28}], None)
    assert checks["source"] == "checks" and checks["checks"] == 1
    x3 = next(r for r in checks["rows"] if r["mult"] == 3.0)
    assert x3["chance"] == pytest.approx(0.28) and x3["ev"] == pytest.approx(0.84)
    assert x3["verdict"]["level"] == "no" and x3["verdict"]["lowered"]  # 28% — «рискованно», но сайт забирает 16%


def test_site_chance_collects_everything_of_one_site():
    payload, _ = _payload()
    kinds = {"case": {"n": 203, "first": 100.0, "last": 900.0}, "upgrade": {"n": 50, "first": 50.0, "last": 950.0}}
    d = chance.site_chance(payload, [], None, kinds)
    json.dumps(d)
    assert d["data"] == {"cases": 203, "upgrades": 50, "total": 253, "first": 50.0, "last": 950.0}
    assert d["cases"]["rated"] == 1 and d["cases"]["best"] == "Full" and d["tiers"] == ["2", "5", "10"]
    assert d["cases"]["overall"]["profit"] == pytest.approx(0.20) and len(d["scale"]) == 4
    empty = chance.site_chance({"cases": [], "overall": {}}, [], None)
    assert empty["data"]["total"] == 0 and empty["cases"]["best"] is None and empty["upgrade"]["rows"]


def test_store_kinds(tmp_path):
    st = Store(tmp_path / "k.db")
    st.add_drops(_drops("A", [("AK", 10, 3)], src="s"))
    st.add_drops([Drop(5.0, "s", "upgrade", None, "AWP", 10, uid="u1"), Drop(7.0, "other", "case", "B", "AK", 1, uid="o1")])
    k = st.kinds("s")
    st.close()
    assert k["case"]["n"] == 3 and k["upgrade"] == {"n": 1, "first": 5.0, "last": 5.0} and "other" not in k


# ---------- API ----------

def test_chance_api(env, root):  # noqa: F811
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))
    shutil.copy(root / "sites" / "caser.yaml", wd / "sites")
    (wd / "data").mkdir(exist_ok=True)
    (wd / "data" / "casebattle.cases.json").write_text(json.dumps({"fetched": time.time(), "prices": {"Full": 100}}), encoding="utf-8")
    st = Store(wd / "data" / "casebattle.db")
    st.add_drops(_drops("Full", [("Knife", 1000, 2), ("AWP", 500, 3), ("M4", 200, 5), ("AK", 120, 10), ("P250", 20, 80)], src="casebattle"))
    st.add_drops([Drop(1_700_000_500, "casebattle", "upgrade", None, "AWP", 500, uid="u1")])
    st.close()

    async def sc(c, app):
        r = await c.get("/api/chance?site=casebattle", headers=H)
        d = await r.json()
        assert r.status == 200 and d["title"] == "case-battle" and d["running"] is False
        assert d["data"]["cases"] == 100 and d["data"]["upgrades"] == 1
        o = d["cases"]["overall"]
        assert o["profit"] == pytest.approx(0.20) and o["verdict"]["label"] == "не стоит открывать"
        assert o["tiers"]["10"] == pytest.approx(0.02)
        assert d["cases"]["rows"][0]["verdict"]["level"] == "no"
        assert d["upgrade"]["source"] == "site" and d["upgrade"]["rows"][1]["verdict"]["label"] == "можно кидать"
        d = await (await c.get("/api/chance?site=caser", headers=H)).json()   # сайты не смешиваются
        assert d["data"]["total"] == 0 and d["cases"]["rows"] == [] and d["upgrade"]["rows"][1]["lo"] == pytest.approx(0.425)
        assert d["cases"]["overall"]["verdict"]["level"] is None
        assert (await c.get("/api/chance?site=nope", headers=H)).status == 404
        u = await (await c.get("/api/upgrade?stake=500&target=1000&site=casebattle", headers=H)).json()
        assert u["verdict"]["label"] == "можно кидать"
        u = await (await c.get("/api/upgrade?stake=500&target=1000&site=caser", headers=H)).json()
        assert u["verdict"]["level"] == "risk"                             # приблизительный шанс — по нижней границе
        u = await (await c.get("/api/upgrade?stake=500&target=1000&chance=40", headers=H)).json()
        assert u["verdict"]["level"] == "no" and u["verdict"]["lowered"]   # сайт забирает 20% ставки
        u = await (await c.get("/api/upgrade?stake=500&target=1000", headers=H)).json()
        assert u["verdict"]["level"] is None
    run(env, sc)


def test_chance_needs_license(env):  # noqa: F811
    async def sc(c, app):
        assert (await c.get("/api/chance?site=casebattle", headers=H)).status == 403
    run(env, sc)


def test_unexpected_error_is_json_not_bare_500(env, monkeypatch):  # noqa: F811
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))
    from drop_pulse.gui.runtime import Runtime

    async def boom(self, name):
        raise RuntimeError("сломалось")
    monkeypatch.setattr(Runtime, "chance", boom)

    async def sc(c, app):
        r = await c.get("/api/chance?site=casebattle", headers=H)
        assert r.status == 500 and "headlessdrop.log" in (await r.json())["error"]
    run(env, sc)


# ---------- окно ----------

def test_window_script_uses_only_ids_that_exist(root):
    web = root / "drop_pulse" / "gui" / "web"
    html = (web / "index.html").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([\w-]+)"', html))
    made_by_js = set(re.findall(r'\bid="([\w-]+)"', js))                 # элементы, которые скрипт создаёт сам
    used = set(re.findall(r'\$\("#([\w-]+)"\)', js))
    assert used - ids - made_by_js == set()
    for need in ("view-chance", "ch-case-num", "ch-case-chip", "ch-up-num", "ch-up-chip", "case-chip", "up-chip", "wm"):
        assert need in ids
    assert 'data-view="chance"' in html and "view-odds" not in html and "licmark" not in js
    css = (web / "app.css").read_text(encoding="utf-8")
    for lv in verdict.LEVELS:
        assert f'.chip[data-level="{lv}"]' in css and f".zone-{lv}" in css


def test_overlay_shows_label_under_percent(root):
    js = (root / "drop_pulse" / "sources" / "overlay.js").read_text(encoding="utf-8")
    assert "verdictHtml(c.verdict)" in js and "verdictHtml(o.verdict)" in js


# ---------- одна копия программы ----------

def test_second_copy_from_same_folder_is_refused(tmp_path, root):
    lock = single_instance(tmp_path / "data")
    assert lock is not None
    code = ("import sys; from pathlib import Path; from drop_pulse.gui.app import single_instance; "
            "sys.exit(7 if single_instance(Path(sys.argv[1])) is None else 0)")
    busy = subprocess.run([sys.executable, "-c", code, str(tmp_path / "data")], cwd=root, timeout=60)
    assert busy.returncode == 7                                          # вторая копия видит замок
    lock.close()
    free = subprocess.run([sys.executable, "-c", code, str(tmp_path / "data")], cwd=root, timeout=60)
    assert free.returncode == 0                                          # после выхода первой — можно
