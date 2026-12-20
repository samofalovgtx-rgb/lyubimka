"""Запуск МультиПостера.

MultiPoster.exe            — открыть окно программы (второй запуск просто открывает окно).
MultiPoster.exe selftest   — самопроверка: пишет selftest.txt рядом с exe, код возврата 0/1.
"""
import json
import logging
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from mposter import PORT, VERSION, launcher, paths

IDLE_LIMIT = 180  # секунд без «пульса» окна и без загрузок — и программа закрывается
TICK = 5
CLEAN_EVERY = 600  # раз в 10 минут убирать ненужные копии видео

log = logging.getLogger("mposter.run")


# ---------- самопроверка ----------
def _check_imports():
    import importlib

    import requests.certs
    for name in ("accounts", "analytics", "app", "crypto", "db", "errors", "oauth",
                 "publisher", "server", "tiktok", "youtube"):
        importlib.import_module(f"mposter.{name}")
    if not Path(requests.certs.where()).is_file():
        raise RuntimeError("нет файла сертификатов для HTTPS")


def _check_web():
    web = paths.web_dir()
    for name in ("index.html", "app.js", "charts.js", "style.css", "fonts/OFL.txt"):
        if not (web / name).is_file():
            raise FileNotFoundError(name)
    if len(list((web / "fonts").glob("*.woff2"))) < 4:
        raise FileNotFoundError("fonts/*.woff2")
    if "{{MP_TOKEN}}" not in (web / "index.html").read_text(encoding="utf-8"):
        raise RuntimeError("index.html без места для ключа окна")


def _check_db():
    from mposter.db import Store
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        store = Store(Path(tmp) / "check.sqlite3")
        try:
            store.set_setting("check", "Проверка 😺", secret=True)
            if store.get_setting("check", secret=True) != "Проверка 😺":
                raise RuntimeError("настройка не прочиталась")
            acc_id = store.upsert_account("tiktok", 1, external_id="x", display_name="Тест",
                                          access_token="a", refresh_token="r", expires_at=0)
            if store.get_account(acc_id)["access_token"] != "a":
                raise RuntimeError("аккаунт не прочитался")
        finally:
            store.close()


def _check_crypto():
    from mposter import crypto
    sealed = crypto.protect("ключ 🔑")
    if crypto.unprotect(sealed) != "ключ 🔑":
        raise RuntimeError("расшифровка не совпала")
    if sys.platform == "win32" and not sealed.startswith("dpapi:"):
        raise RuntimeError("DPAPI недоступен")


def _check_server():
    from mposter.app import AppContext
    from mposter.server import make_server
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ctx = AppContext(Path(tmp), open_private=lambda url: None)
        server = make_server(ctx, "127.0.0.1", 0)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        try:
            def get(path):
                req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                             headers={"Host": f"127.0.0.1:{port}"})
                with launcher.LOCAL.open(req, timeout=5) as resp:
                    return resp.read().decode("utf-8")
            if json.loads(get("/api/ping")).get("app") != "multiposter":
                raise RuntimeError("сервер ответил не то")
            if ctx.token not in get("/"):
                raise RuntimeError("страница без ключа окна")
        finally:
            server.shutdown()
            server.server_close()
            ctx.close()


CHECKS = [("imports", _check_imports), ("web", _check_web), ("database", _check_db),
          ("crypto", _check_crypto), ("server", _check_server)]


def selftest() -> int:
    rows = []
    for name, fn in CHECKS:
        try:
            fn()
            rows.append(f"ok   {name}")
        except Exception as exc:  # отчёт должен перечислить все сбои, а не первый
            rows.append(f"FAIL {name}: {type(exc).__name__}: {exc}")
    ok = all(r.startswith("ok") for r in rows)
    text = "\n".join([f"MultiPoster {VERSION} selftest: {'OK' if ok else 'FAIL'}", *rows]) + "\n"
    (paths.app_dir() / "selftest.txt").write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if ok else 1


# ---------- обычный запуск ----------
def alert(text: str):
    """Сообщение пользователю: у exe нет консоли, поэтому окно Windows."""
    log.error(text)
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "МультиПостер", 0x10)
    else:
        print(text, file=sys.stderr)


def _logging(path: Path) -> logging.Handler:
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return handler


def wait_for_exit(ctx):
    """Ждёт, пока окно закрыто и загрузок нет. Попутно убирает ненужные копии видео."""
    last_tick = last_clean = time.time()
    while True:
        time.sleep(TICK)
        now = time.time()
        if now - last_tick > TICK * 3:
            # Компьютер спал: окно ещё не успело подать «пульс», это не значит, что его закрыли.
            ctx.heartbeat()
        last_tick = now
        if now - last_clean >= CLEAN_EVERY:
            ctx.clean_media()
            last_clean = now
        if ctx.should_exit(IDLE_LIMIT):
            return


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["selftest"]:
        return selftest()

    url = f"http://127.0.0.1:{PORT}/"
    if launcher.already_running(PORT):
        launcher.open_app_window(url)
        return 0

    try:
        data = paths.data_dir()
        handler = _logging(data / "multiposter.log")
    except OSError:
        alert("Не получилось создать папку data рядом с программой. Перенеси MultiPoster.exe "
              "в обычную папку, например C:\\МультиПостер, и запусти снова.")
        return 1
    try:
        from mposter.app import AppContext
        from mposter.server import make_server
        ctx = AppContext(data)
        try:
            server = make_server(ctx, "127.0.0.1", PORT)
        except OSError:
            ctx.close()
            alert(f"Порт {PORT} занят другой программой. Закрой её или перезагрузи компьютер "
                  f"и запусти МультиПостер снова.")
            return 1
        log.info("MultiPoster %s started, data in %s", VERSION, data)
        ctx.start_background()
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2},
                         daemon=True, name="http").start()
        launcher.open_app_window(url)
        try:
            wait_for_exit(ctx)
        except KeyboardInterrupt:
            pass
        log.info("window closed and no uploads left, exiting")
        server.shutdown()
        server.server_close()
        ctx.stop_background()
        ctx.close()
        return 0
    except Exception:
        log.exception("startup failed")
        alert("МультиПостер не запустился. Подробности — в файле data\\multiposter.log.")
        return 1
    finally:
        logging.getLogger().removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    sys.exit(main())
