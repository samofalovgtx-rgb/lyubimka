"""Пути к ресурсам: из исходников или из собранного .exe (PyInstaller)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Где лежат встроенные файлы (sites/, fixtures/example.jsonl, selftest/)."""
    if frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[1]


def work_dir() -> Path:
    """Рабочая папка: рядом с .exe или текущая папка."""
    return Path(sys.executable).resolve().parent if frozen() else Path.cwd()


def ensure_workspace() -> Path:
    """Для .exe: папка рядом с файлом становится рабочей, туда кладутся настройки sites/."""
    wd = work_dir()
    if frozen():
        sync_sites(bundle_dir() / "sites", wd / "sites")
        os.chdir(wd)
    return wd


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sync_sites(src: Path, dst: Path) -> None:
    """Новые yaml копируются; старые обновляются, только если пользователь их не правил."""
    dst.mkdir(parents=True, exist_ok=True)
    marker = dst / ".bundled.json"
    try:
        known = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    for f in src.glob("*.yaml"):
        target = dst / f.name
        new_sha = _sha(f)
        if not target.exists() or (_sha(target) == known.get(f.name) and new_sha != known.get(f.name)):
            shutil.copy2(f, target)
            known[f.name] = new_sha
        elif f.name not in known and _sha(target) == new_sha:
            known[f.name] = new_sha
    marker.write_text(json.dumps(known, indent=1), encoding="utf-8")


def site_files() -> list[Path]:
    """Рабочие сайты (без шаблона example.yaml)."""
    return sorted(p for p in Path("sites").glob("*.yaml") if p.stem != "example")
