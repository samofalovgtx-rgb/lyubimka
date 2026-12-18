"""Точка входа для HeadLessDROP.exe (PyInstaller)."""
import multiprocessing
import sys

from drop_pulse.main import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    sys.exit(main())
