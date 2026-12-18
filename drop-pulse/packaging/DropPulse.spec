# -*- mode: python ; coding: utf-8 -*-
# Сборка: pyinstaller packaging/DropPulse.spec  (из папки drop-pulse)
import glob
import os

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [
    (os.path.join(ROOT, "drop_pulse", "sources", "dom_observer.js"), "drop_pulse/sources"),
    (os.path.join(ROOT, "drop_pulse", "sources", "overlay.js"), "drop_pulse/sources"),
    (os.path.join(ROOT, "fixtures", "example.jsonl"), "fixtures"),
    (os.path.join(ROOT, "selftest", "feed.html"), "selftest"),
]
datas += [(f, "sites") for f in glob.glob(os.path.join(ROOT, "sites", "*.yaml"))]
binaries = []
hiddenimports = [
    "drop_pulse.app", "drop_pulse.selftest", "drop_pulse.record", "drop_pulse.har",
    "drop_pulse.odds", "drop_pulse.odds_view", "drop_pulse.caseinfo",
    "drop_pulse.sources.ws", "drop_pulse.sources.poll", "drop_pulse.sources.dom", "drop_pulse.sources.replay",
]
for pkg in ("playwright", "tzdata"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:  # tzdata нужен только в Windows
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DropPulse",
    console=True,
    upx=False,
    icon=None,
)
