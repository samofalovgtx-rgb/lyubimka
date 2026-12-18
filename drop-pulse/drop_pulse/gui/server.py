"""Локальный сервер окна приложения: только 127.0.0.1, каждый запрос API — с токеном этого запуска.

Токен передаётся окну в адресе (#t=…) и не виден другим программам и сайтам. Запросы с чужим
Host (подмена DNS) отклоняются. Пока ключ не введён, доступны только вход и сведения о сессии.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from aiohttp import web

from .. import APP_NAME, __version__
from .. import license as lic
from .. import plan as planmod
from ..odds import upgrade_math
from ..verdict import upgrade_verdict
from ..resources import bundle_dir, work_dir
from .runtime import Runtime

log = logging.getLogger("drop_pulse.gui")

OPEN_API = {"/api/session", "/api/activate"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")


def web_dir() -> Path:
    p = Path(__file__).with_name("web")
    return p if p.exists() else bundle_dir() / "drop_pulse" / "gui" / "web"


class AppState:
    def __init__(self, runtime: Runtime, token: str):
        self.runtime = runtime
        self.token = token
        self.hosts: set[str] = set()
        self.license: lic.License | None = None
        self.license_error: str | None = None
        self.last_seen = 0.0
        self.reload_license()

    def reload_license(self) -> None:
        try:
            self.license = lic.current()
            self.license_error = None
        except lic.LicenseError as e:
            self.license, self.license_error = None, str(e)
        label = ""
        if self.license:
            label = self.license.name if not self.license.owner else "владелец"
        self.runtime.license_label = label

    @property
    def licensed(self) -> bool:
        return self.license is not None


ST: "web.AppKey[AppState]" = web.AppKey("st", AppState)


def _json(data, status: int = 200) -> web.Response:
    return web.json_response(data, status=status)


def make_app(runtime: Runtime, token: str) -> web.Application:
    st = AppState(runtime, token)
    app = web.Application(middlewares=[_guard], client_max_size=64 * 1024)
    app[ST] = st
    root = web_dir()

    async def index(_req):
        return web.FileResponse(root / "index.html")

    async def session(req):
        s: AppState = req.app[ST]
        return _json({"app": APP_NAME, "version": __version__, "licensed": s.licensed,
                      "license": s.license.as_dict() if s.license else None, "error": s.license_error,
                      "hwid": lic.machine_id(), "owner": bool(s.license and s.license.owner),
                      "folder": str(work_dir())})

    async def activate(req):
        s: AppState = req.app[ST]
        body = await _body(req)
        try:
            lic.activate(str(body.get("key", "")))
        except lic.LicenseError as e:
            return _json({"ok": False, "error": str(e)}, 400)
        s.reload_license()
        return _json({"ok": s.licensed, "error": s.license_error})

    async def logout(req):
        s: AppState = req.app[ST]
        if s.license and s.license.owner:
            return _json({"ok": False, "error": "в режиме владельца выходить не нужно"}, 400)
        await s.runtime.stop("*")
        lic.deactivate()
        s.reload_license()
        return _json({"ok": True})

    async def state(req):
        return _json(req.app[ST].runtime.state())

    async def sites(req):
        body = await _body(req)
        rt: Runtime = req.app[ST].runtime
        name, action = str(body.get("name", "")), body.get("action")
        if name != "*" and name not in rt.sites:
            return _json({"ok": False, "error": "нет такого сайта"}, 404)
        if action == "start":
            await rt.start(name)
        elif action == "stop":
            await rt.stop(name)
        else:
            return _json({"ok": False, "error": "action: start или stop"}, 400)
        return _json({"ok": True, **rt.state()})

    async def odds(req):
        rt: Runtime = req.app[ST].runtime
        payload = await rt.odds(req.query.get("site", ""))
        if payload is None:
            return _json({"error": "нет такого сайта"}, 404)
        return _json(payload)

    async def upgrade(req):
        q = req.query
        rt: Runtime = req.app[ST].runtime
        try:
            stake, target = float(q.get("stake", 0)), float(q.get("target", 0))
            chance = q.get("chance")
            chance = float(chance) if chance not in (None, "") else None
            res = upgrade_math(stake, target, chance)
        except ValueError as e:
            return _json({"error": str(e)}, 400)
        site = q.get("site", "")
        if chance is None and site in rt.sites and target > stake:
            # шанса с сайта нет: по проверкам, по формуле сайта или приблизительно по ценам
            est = rt.upgrade_estimate(site, stake, target)
            if est["kind"] != "approx":
                res = upgrade_math(stake, target, est["chance"] * 100)
            res["estimate"] = est
        est = res.get("estimate")
        if res["chance"] is not None and target > stake:
            res["verdict"] = upgrade_verdict(res["chance"], res["ev"])
        elif est and est["kind"] == "approx":
            res["verdict"] = upgrade_verdict(est["lo"])     # диапазон: подпись по нижней границе
        else:
            res["verdict"] = upgrade_verdict(None)
        return _json(res)

    async def chance(req):
        rt: Runtime = req.app[ST].runtime
        res = await rt.chance(req.query.get("site", ""))
        return _json(res) if res is not None else _json({"error": "нет такого сайта"}, 404)

    async def live(req):
        rt: Runtime = req.app[ST].runtime
        res = await rt.live(req.query.get("site", ""))
        return _json(res) if res is not None else _json({"error": "нет такого сайта"}, 404)

    async def live_page(_req):
        return web.FileResponse(root / "live.html")

    def _opt_num(v):
        if v in (None, ""):
            return None
        x = float(str(v).replace(" ", "").replace(",", "."))
        if not (0 < x < planmod.MAX_PRICE):
            raise ValueError("число вне допустимых пределов")
        return x

    async def plan_get(req):
        rt: Runtime = req.app[ST].runtime
        try:
            target, budget = _opt_num(req.query.get("target")), _opt_num(req.query.get("budget"))
        except ValueError:
            return _json({"error": "цель и бюджет — числа больше нуля"}, 400)
        res = await rt.plan(req.query.get("site", ""), target, budget)
        return _json(res) if res is not None else _json({"error": "нет такого сайта"}, 404)

    async def plan_post(req):
        rt: Runtime = req.app[ST].runtime
        body = await _body(req)
        site = str(body.get("site", ""))
        if site not in rt.sites:
            return _json({"ok": False, "error": "нет такого сайта"}, 404)
        try:
            await asyncio.to_thread(planmod.save, site, body.get("inventory"), body.get("checks"))
            target, budget = _opt_num(body.get("target")), _opt_num(body.get("budget"))
        except (planmod.PlanError, ValueError) as e:
            return _json({"ok": False, "error": str(e)}, 400)
        return _json({"ok": True, **(await rt.plan(site, target, budget))})

    async def items(req):
        rt: Runtime = req.app[ST].runtime
        got = await rt.prices(req.query.get("site", ""))
        if got is None:
            return _json({"error": "нет такого сайта"}, 404)
        top = sorted(got[0].values(), key=lambda x: -x["n"])[:2500]
        return _json({"items": [{"name": x["name"], "price": x["price"]} for x in top]})

    async def value(req):
        rt: Runtime = req.app[ST].runtime
        q = req.query
        try:
            budget = _opt_num(q.get("budget"))
        except ValueError:
            return _json({"error": "бюджет — число больше нуля"}, 400)
        res = await rt.value(q.get("site", ""), budget, str(q.get("sort", "floor"))[:10])
        return _json(res) if res is not None else _json({"error": "нет такого сайта"}, 404)

    async def value_case(req):
        rt: Runtime = req.app[ST].runtime
        site = req.query.get("site", "")
        if site not in rt.sites:
            return _json({"error": "нет такого сайта"}, 404)
        res = await rt.value_case(site, str(req.query.get("name", ""))[:160])
        return _json(res) if res is not None else _json({"error": "состав этого кейса ещё не прочитан"}, 404)

    async def value_crawl(req):
        rt: Runtime = req.app[ST].runtime
        body = await _body(req)
        site = str(body.get("site", ""))
        c = rt.crawler(site)
        if c is None:
            return _json({"ok": False, "error": "нет такого сайта"}, 404)
        if not c.available:
            return _json({"ok": False, "error": "у этого сайта составы читаются только из окна сайта"}, 400)
        started = rt.crawl(site, bool(body.get("force")))
        return _json({"ok": True, "started": started, "crawl": c.state()})

    async def keygen(req):
        s: AppState = req.app[ST]
        priv = lic.find_owner()
        if not (s.license and s.license.owner and priv):
            return _json({"ok": False, "error": "ключи выдаёт только владелец (нужен owner.key рядом с программой)"}, 403)
        body = await _body(req)
        try:
            days = int(body.get("days") or 0)
            if days < 0 or days > 36500:
                raise ValueError
        except (TypeError, ValueError):
            return _json({"ok": False, "error": "срок — целое число дней, 0 — бессрочно"}, 400)
        try:
            key = lic.issue(priv, str(body.get("name", "")), hwid=None if body.get("any") else str(body.get("hwid", "")),
                            days=days or None)
        except lic.LicenseError as e:
            return _json({"ok": False, "error": str(e)}, 400)
        return _json({"ok": True, "key": key})

    async def selftest(_req):
        from rich.console import Console

        from ..selftest import selftest as run
        con = Console(record=True, width=100, force_terminal=False, color_system=None)
        code = await asyncio.to_thread(run, con)
        return _json({"ok": code == 0, "text": con.export_text()})

    app.router.add_get("/", index)
    app.router.add_get("/api/session", session)
    app.router.add_post("/api/activate", activate)
    app.router.add_post("/api/logout", logout)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/sites", sites)
    app.router.add_get("/api/odds", odds)
    app.router.add_get("/api/upgrade", upgrade)
    app.router.add_get("/api/chance", chance)
    app.router.add_get("/api/live", live)
    app.router.add_get("/live", live_page)
    app.router.add_get("/api/plan", plan_get)
    app.router.add_post("/api/plan", plan_post)
    app.router.add_get("/api/items", items)
    app.router.add_get("/api/value", value)
    app.router.add_get("/api/value/case", value_case)
    app.router.add_post("/api/value/crawl", value_crawl)
    app.router.add_post("/api/keygen", keygen)
    app.router.add_post("/api/selftest", selftest)
    app.router.add_static("/assets/", root, follow_symlinks=False)
    return app


async def _body(req) -> dict:
    try:
        data = await req.json()
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


@web.middleware
async def _guard(req: web.Request, handler):
    import time as _t
    st: AppState = req.app[ST]
    if st.hosts and req.host not in st.hosts:
        return _json({"error": "чужой адрес"}, 403)
    if req.path.startswith("/api/"):
        if req.headers.get("X-HLD-Token") != st.token:
            return _json({"error": "нет доступа"}, 401)
        st.last_seen = _t.monotonic()
        if req.path not in OPEN_API and not st.licensed:
            return _json({"error": "license", "message": st.license_error}, 403)
    try:
        resp = await handler(req)
    except web.HTTPException as e:
        _headers(e.headers)
        raise
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 — окно должно получить понятный ответ, а не «Internal Server Error»
        log.exception("ошибка запроса %s", req.path)
        resp = _json({"error": f"Программа не смогла ответить ({type(e).__name__}). Попробуйте ещё раз; "
                               "подробности — в файле data\\headlessdrop.log"}, 500)
    _headers(resp.headers)
    return resp


def _headers(h) -> None:
    h["Cache-Control"] = "no-store"
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    h["Content-Security-Policy"] = CSP
