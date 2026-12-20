"""Открытие окна программы и окон входа в браузере."""
import json
import os
import shutil
import subprocess
import urllib.request
import webbrowser

from . import APP_ID

_EDGE = r"Microsoft\Edge\Application\msedge.exe"
_CHROME = r"Google\Chrome\Application\chrome.exe"


def find_browser():
    """Возвращает (вид, путь): сначала Edge (есть в каждой Windows 10/11), потом Chrome."""
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for kind, rel, exe in (("edge", _EDGE, "msedge"), ("chrome", _CHROME, "chrome")):
        for root in filter(None, roots):
            path = os.path.join(root, rel)
            if os.path.isfile(path):
                return kind, path
        found = shutil.which(exe)
        if found:
            return kind, found
    return None, None


def _spawn(args):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(args, creationflags=flags) if flags else subprocess.Popen(args)


def open_app_window(url: str):
    kind, path = find_browser()
    if path:
        _spawn([path, f"--app={url}", "--window-size=1380,900", "--no-first-run"])
    else:
        webbrowser.open(url)


def open_private(url: str):
    """Окно входа в режиме InPrivate/инкогнито — чтобы войти именно в нужный аккаунт."""
    kind, path = find_browser()
    if kind == "edge":
        _spawn([path, "--inprivate", "--new-window", url])
    elif kind == "chrome":
        _spawn([path, "--incognito", "--new-window", url])
    else:
        webbrowser.open(url)


# Свой сервер на 127.0.0.1 — без системного прокси: VPN-программы часто его включают.
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def already_running(port: int) -> bool:
    try:
        with LOCAL.open(f"http://127.0.0.1:{port}/api/ping", timeout=1) as resp:
            return json.loads(resp.read().decode("utf-8")).get("app") == APP_ID
    except Exception:
        return False
