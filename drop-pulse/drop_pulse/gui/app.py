"""Запуск окна приложения: сервер на 127.0.0.1 + окно Edge/Chrome в режиме приложения (без вкладок и адреса).

Окно — отдельный профиль браузера (data/browser/_app), ваш обычный браузер не трогается.
Когда окно закрыто и запросов из него больше нет, программа останавливает сайты и выходит.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from aiohttp import web

from .. import APP_NAME
from ..resources import site_files
from .runtime import Runtime
from .server import make_app, ST

log = logging.getLogger("drop_pulse.gui")


def browser_candidates() -> list[str]:
    out: list[str] = []
    if sys.platform == "win32":
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if not base:
                continue
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = Path(base) / rel
                if p.exists():
                    out.append(str(p))
    else:
        for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            p = shutil.which(name)
            if p:
                out.append(p)
    return out


def open_window(url: str, profile: Path) -> subprocess.Popen | None:
    profile.mkdir(parents=True, exist_ok=True)
    for exe in browser_candidates():
        try:
            return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile.resolve()}",
                                     "--window-size=1320,860", "--no-first-run", "--no-default-browser-check",
                                     "--disable-features=Translate,msEdgeSidebarV2"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log.warning("не открылся %s: %r", exe, e)
    return None


def _hide_console() -> None:
    """Скрыть чёрное окно, если его создала сама программа (а не запуск из cmd)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        arr = (ctypes.c_uint * 8)()
        if k32.GetConsoleProcessList(arr, 8) <= 2:  # загрузчик PyInstaller + программа
            ctypes.windll.user32.ShowWindow(k32.GetConsoleWindow(), 0)
    except Exception:  # noqa: BLE001
        pass


def single_instance(folder: Path = Path("data")):
    """Замок на папку программы: вторая копия из той же папки делила бы профили браузера и окна сайтов.

    Возвращает открытый файл-замок (его надо держать до выхода) или None, если программа уже запущена.
    """
    folder.mkdir(parents=True, exist_ok=True)
    f = open(folder / "headlessdrop.lock", "a+")  # noqa: SIM115 — файл живёт, пока работает программа
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def _already_running() -> None:
    text = (f"{APP_NAME} уже запущен из этой папки.\n\nОкно программы уже открыто: найдите его на панели задач. "
            "Если окна нет, подождите полминуты после закрытия и запустите снова.")
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x40)
            return
        except Exception:  # noqa: BLE001
            pass
    print(text)


def _setup_log() -> None:
    Path("data").mkdir(exist_ok=True)
    h = logging.FileHandler(Path("data") / "headlessdrop.log", encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)


async def serve(port: int = 0, open_win: bool = True, ready=None) -> None:
    token = secrets.token_urlsafe(24)
    runtime = Runtime(site_files())
    app = make_app(runtime, token)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    real = site._server.sockets[0].getsockname()[1]  # noqa: SLF001
    app[ST].hosts = {f"127.0.0.1:{real}", f"localhost:{real}"}
    url = f"http://127.0.0.1:{real}/#t={token}"
    if ready:
        ready(url, app)
    proc = open_window(url, Path("data") / "browser" / "_app") if open_win else None
    if open_win and proc is None:
        import webbrowser
        webbrowser.open(url)
        print(f"{APP_NAME}: Edge/Chrome не найден, открываю в браузере по умолчанию:\n{url}")
    elif proc is not None:
        _hide_console()
    else:
        print(f"{APP_NAME} работает: {url}\nCtrl+C — выход", flush=True)
    st = app[ST]
    st.last_seen = time.monotonic()
    try:
        while True:
            await asyncio.sleep(2)
            idle = time.monotonic() - st.last_seen
            if proc is not None and proc.poll() is not None and idle > 20:
                break  # окно закрыто и из него больше не спрашивают
            if proc is None and open_win and idle > 600:
                break
    finally:
        await runtime.stop("*")
        await runner.cleanup()


def run_gui(port: int = 0, open_window: bool = True) -> int:
    lock = single_instance()
    if lock is None:
        _already_running()
        return 0
    _setup_log()
    try:
        asyncio.run(serve(port, open_window))
    except KeyboardInterrupt:
        pass
    finally:
        lock.close()
    return 0
