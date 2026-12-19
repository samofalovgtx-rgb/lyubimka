"""Где лежат данные и файлы интерфейса."""
import os
import sys
from pathlib import Path


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    override = os.environ.get("MPOSTER_DATA")
    path = Path(override) if override else app_dir() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def web_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / "mposter" / "web"
