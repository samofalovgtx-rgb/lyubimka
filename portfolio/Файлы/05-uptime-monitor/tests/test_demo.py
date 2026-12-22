"""Demo helpers: the short-lived test certificate and output on a Windows code page."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_demo_certificate_is_renewed_when_it_gets_old(tmp_path, monkeypatch):
    from demo import demo_server
    from demo.make_cert import days_until_expiry, write_certs

    monkeypatch.setattr(demo_server, "CERT_DIR", tmp_path)
    cert, key = demo_server.ensure_certs()  # first start: the files are made
    assert key.exists() and 9 < days_until_expiry(cert) < 9.3
    fresh = cert.read_bytes()
    demo_server.ensure_certs()  # still fresh: kept as it is
    assert cert.read_bytes() == fresh

    write_certs(tmp_path, days_left=3)  # as if it was made six days ago
    assert days_until_expiry(cert) < 4
    demo_server.ensure_certs()
    assert days_until_expiry(cert) > 9


def test_cyrillic_output_survives_a_windows_code_page(tmp_path):
    """Redirected output on Windows is cp1251 or cp866, and cp866 has no letter «і»."""
    proc = subprocess.run(
        [sys.executable, str(ROOT / "make_status_page.py"), "--db", str(tmp_path / "missing.db")],
        env={**os.environ, "PYTHONIOENCODING": "cp866"},
        capture_output=True,
    )
    assert proc.returncode == 2
    assert "Базу не знайдено" in proc.stderr.decode("utf-8")
