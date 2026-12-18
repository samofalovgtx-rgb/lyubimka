"""Окно приложения: токен, чужой Host, вход по ключу, шансы, апгрейд, выдача ключей, файлы окна."""
import asyncio
import base64
import shutil

import pytest
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from drop_pulse import license as L
from drop_pulse.gui.runtime import Runtime
from drop_pulse.gui.server import ST, make_app

TOKEN = "t" * 32


@pytest.fixture
def env(monkeypatch, tmp_path, root):
    priv = Ed25519PrivateKey.generate()
    pub = base64.b64encode(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    monkeypatch.setattr(L.license_pub, "PUBLIC_KEY", pub)
    monkeypatch.setenv("HLD_MACHINE_ID", "gui-test")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(L, "owner_paths", lambda: [tmp_path / "owner.key"])
    (tmp_path / "sites").mkdir()
    shutil.copy(root / "sites" / "casebattle.yaml", tmp_path / "sites")
    return priv, tmp_path


def run(env, scenario):
    async def go():
        rt = Runtime(sorted((env[1] / "sites").glob("*.yaml")))
        app = make_app(rt, TOKEN)
        async with TestClient(TestServer(app)) as c:
            app[ST].hosts = {f"127.0.0.1:{c.port}", f"localhost:{c.port}"}
            await scenario(c, app)
    asyncio.run(go())


H = {"X-HLD-Token": TOKEN}


def test_token_host_and_gate(env):
    async def sc(c, app):
        r = await c.get("/")
        assert r.status == 200 and "HeadLessDROP" in await r.text()
        assert r.headers["Content-Security-Policy"].startswith("default-src 'self'")
        assert (await c.get("/assets/app.js")).status == 200
        assert (await c.get("/assets/fonts/onest-cyrillic.woff2")).status == 200
        assert (await c.get("/api/session")).status == 401                 # без токена
        assert (await c.get("/api/session", headers={**H, "Host": "evil.example"})).status == 403
        s = await (await c.get("/api/session", headers=H)).json()
        assert s["app"] == "HeadLessDROP" and not s["licensed"] and s["hwid"] == L.machine_id()
        r = await c.get("/api/state", headers=H)                           # без ключа — закрыто
        assert r.status == 403 and (await r.json())["error"] == "license"
        assert (await c.get("/api/odds?site=casebattle", headers=H)).status == 403
    run(env, sc)


def test_activate_and_use(env):
    priv, _ = env

    async def sc(c, app):
        r = await c.post("/api/activate", headers=H, json={"key": "HLD-AAAAA-BBBBB"})
        assert r.status == 400 and not (await r.json())["ok"]
        other = L.issue(priv, "Чужой", hwid="AAAA-AAAA-AAAA-AAAA", days=30)
        r = await c.post("/api/activate", headers=H, json={"key": other})
        assert "другого компьютера" in (await r.json())["error"]
        key = L.issue(priv, "Тестер", hwid=L.machine_id(), days=30)
        r = await c.post("/api/activate", headers=H, json={"key": key})
        assert (await r.json())["ok"]
        s = await (await c.get("/api/session", headers=H)).json()
        assert s["licensed"] and s["license"]["name"] == "Тестер" and not s["owner"]
        st = await (await c.get("/api/state", headers=H)).json()
        assert [x["name"] for x in st["sites"]] == ["casebattle"]
        o = await (await c.get("/api/odds?site=casebattle", headers=H)).json()
        assert o["license"] == "Тестер" and o["title"] and o["overall"]["cases_total"] == 0
        assert (await c.get("/api/odds?site=nope", headers=H)).status == 404
        u = await (await c.get("/api/upgrade?stake=500&target=1500&chance=31", headers=H)).json()
        assert u["fair"] == pytest.approx(1 / 3) and u["ev"] == pytest.approx(0.93)
        assert (await c.get("/api/upgrade?stake=x&target=1", headers=H)).status == 400
        assert (await c.post("/api/sites", headers=H, json={"name": "nope", "action": "start"})).status == 404
        assert (await c.post("/api/sites", headers=H, json={"name": "casebattle", "action": "?"})).status == 400
        r = await c.post("/api/keygen", headers=H, json={"name": "x", "any": True})
        assert r.status == 403                                              # не владелец
        assert (await (await c.post("/api/logout", headers=H)).json())["ok"]
        assert (await c.get("/api/state", headers=H)).status == 403
    run(env, sc)


def test_owner_keygen(env):
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))

    async def sc(c, app):
        s = await (await c.get("/api/session", headers=H)).json()
        assert s["licensed"] and s["owner"]
        r = await c.post("/api/keygen", headers=H, json={"name": "Друг", "hwid": "bad", "days": 30})
        assert r.status == 400
        r = await c.post("/api/keygen", headers=H, json={"name": "Друг", "days": -1, "any": True})
        assert r.status == 400
        r = await c.post("/api/keygen", headers=H, json={"name": "Друг", "hwid": L.machine_id(), "days": 7})
        key = (await r.json())["key"]
        lic = L.verify(key)
        assert lic.name == "Друг" and lic.bound and lic.days_left == 7
        assert (await (await c.post("/api/logout", headers=H)).json())["ok"] is False
    run(env, sc)


def test_plan_api(env):
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))

    async def sc(c, app):
        r = await c.get("/api/plan?site=casebattle", headers=H)
        d = await r.json()
        assert r.status == 200 and d["cases"]["rows"] == [] and d["upgrade"]["skins"] == []
        assert (await c.get("/api/plan?site=nope", headers=H)).status == 404
        assert (await c.get("/api/plan?site=casebattle&target=abc", headers=H)).status == 400
        body = {"site": "casebattle", "target": "5000",
                "inventory": [{"name": "Мой скин", "price": "1000"}, {"name": "Без цены", "price": ""}],
                "checks": [{"stake": 500, "target": 1500, "chance": 31}]}
        d = await (await c.post("/api/plan", headers=H, json=body)).json()
        assert d["ok"] and len(d["inventory"]) == 2 and d["checks"][0]["chance"] == 31
        up = d["upgrade"]
        assert up["edge"]["known"] and up["pick_safe"] == "Мой скин" and up["skins"][1]["price"] is None
        assert abs(up["skins"][0]["goal"]["chance"] - 0.93 * 0.2) < 1e-9
        bad = await c.post("/api/plan", headers=H, json={"site": "casebattle", "checks": [{"stake": 1, "target": 1, "chance": 5}]})
        assert bad.status == 400
        again = await (await c.get("/api/plan?site=casebattle", headers=H)).json()
        assert [x["name"] for x in again["inventory"]] == ["Мой скин", "Без цены"]   # плохая проверка не стёрла данные
        assert (await (await c.get("/api/items?site=casebattle", headers=H)).json())["items"] == []
    run(env, sc)


def test_plan_needs_license(env):
    async def sc(c, app):
        assert (await c.get("/api/plan?site=casebattle", headers=H)).status == 403
        assert (await c.post("/api/plan", headers=H, json={"site": "casebattle"})).status == 403
    run(env, sc)


def test_value_api(env, monkeypatch):
    import json as _json
    import time as _time
    from drop_pulse import contents as C
    from drop_pulse.config import load_site
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))
    (wd / "data").mkdir(exist_ok=True)
    # цены кейсов из кэша главной — без запросов к сайту
    (wd / "data" / "casebattle.cases.json").write_text(_json.dumps(
        {"fetched": _time.time(), "prices": {"GTA VI": 2499, "Дешёвый": 100}}), encoding="utf-8")
    cfg = load_site(wd / "sites" / "casebattle.yaml")
    C.save_case(cfg, "GTA VI", [{"name": "AK-47 | Музей элиты", "price": 5698.99, "rarity": "covert"},
                                {"name": "MP9 | Буря", "price": 530.18, "rarity": "mil-spec"}])
    C.save_case(cfg, "Дешёвый", [{"name": "A", "price": 90}, {"name": "B", "price": 300}])
    runs = []

    async def fake_run(self, force):
        runs.append(force)
        self.running = False
    monkeypatch.setattr(C.Crawler, "_run", fake_run)

    async def sc(c, app):
        d = await (await c.get("/api/value?site=casebattle", headers=H)).json()
        assert [r["name"] for r in d["rows"]] == ["Дешёвый", "GTA VI"] and d["crawl"]["available"]
        assert d["title"] == "case-battle" and d["window"] is True and d["sort"] == "floor"
        d = await (await c.get("/api/value?site=casebattle&sort=top&budget=500", headers=H)).json()
        assert [r["name"] for r in d["rows"]] == ["Дешёвый"] and d["over_budget"] == 1
        assert (await c.get("/api/value?site=casebattle&budget=-1", headers=H)).status == 400
        assert (await c.get("/api/value?site=nope", headers=H)).status == 404
        r = await (await c.get("/api/value/case?site=casebattle&name=GTA%20VI", headers=H)).json()
        assert r["items"][0]["name"] == "AK-47 | Музей элиты" and abs(r["floor"] - 530.18 / 2499) < 1e-9
        assert (await c.get("/api/value/case?site=casebattle&name=xxx", headers=H)).status == 404
        r = await (await c.post("/api/value/crawl", headers=H, json={"site": "casebattle", "force": True})).json()
        assert r["ok"] and r["started"]
        await asyncio.sleep(0)
        assert runs == [True]
        assert (await c.post("/api/value/crawl", headers=H, json={"site": "nope"})).status == 404
    run(env, sc)


def test_value_needs_license(env):
    async def sc(c, app):
        assert (await c.get("/api/value?site=casebattle", headers=H)).status == 403
        assert (await c.post("/api/value/crawl", headers=H, json={"site": "casebattle"})).status == 403
    run(env, sc)


def test_upgrade_estimate_api(env, root):
    priv, wd = env
    (wd / "owner.key").write_text(L.owner_key_text(priv))
    shutil.copy(root / "sites" / "caser.yaml", wd / "sites")

    async def sc(c, app):
        r = await (await c.get("/api/upgrade?stake=500&target=1500&site=casebattle", headers=H)).json()
        assert r["estimate"]["kind"] == "site" and abs(r["chance"] - 1.03 / 3) < 1e-9 and r["estimate"]["title"] == "case-battle"
        r = await (await c.get("/api/upgrade?stake=1000&target=1200&site=casebattle", headers=H)).json()
        assert r["estimate"]["capped"] and abs(r["chance"] - 0.75) < 1e-9
        r = await (await c.get("/api/upgrade?stake=500&target=1000&site=caser", headers=H)).json()
        assert r["estimate"]["kind"] == "approx" and r["chance"] is None and abs(r["estimate"]["hi"] - 0.5) < 1e-9
        r = await (await c.get("/api/upgrade?stake=500&target=1000&chance=45&site=caser", headers=H)).json()
        assert "estimate" not in r and abs(r["chance"] - 0.45) < 1e-9     # шанс с сайта главнее оценки
        r = await (await c.get("/api/upgrade?stake=500&target=1000", headers=H)).json()
        assert "estimate" not in r and r["chance"] is None
        d = await (await c.get("/api/plan?site=casebattle", headers=H)).json()
        assert d["upgrade"]["edge"]["source"] == "site" and d["upgrade"]["edge"]["known"]
    run(env, sc)
