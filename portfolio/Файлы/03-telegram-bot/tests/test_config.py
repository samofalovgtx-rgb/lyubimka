"""Налаштування зі змінних оточення та файлу .env."""

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from barbershop import config as config_module


@pytest.fixture(autouse=True)
def env_file(monkeypatch, tmp_path):
    # Не підхоплювати справжній .env розробника під час тестів.
    path = tmp_path / ".env"
    monkeypatch.setattr(config_module, "ENV_FILE", path)
    for name in ("BOT_TOKEN", "ADMIN_ID", "TZ", "DB_PATH"):
        monkeypatch.delenv(name, raising=False)
    return path


def test_missing_token_stops_with_clear_message():
    with pytest.raises(SystemExit, match="BOT_TOKEN"):
        config_module.load_config()


def test_defaults(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    cfg = config_module.load_config()
    assert cfg.admin_id is None
    assert str(cfg.tz) == "Europe/Kyiv"
    # база лежить у папці проєкту, звідки б не запустили бота
    assert Path(cfg.db_path) == config_module.ROOT / "bookings.db"


def test_env_file_from_windows_notepad(env_file):
    # Блокнот може зберегти файл із позначкою BOM на початку.
    env_file.write_text("# коментар\nBOT_TOKEN=123:from-file\nADMIN_ID=42\n", encoding="utf-8-sig")
    cfg = config_module.load_config()
    assert (cfg.bot_token, cfg.admin_id) == ("123:from-file", 42)
    assert "BOT_TOKEN" not in os.environ  # значення з файлу не розходяться по оточенню процесу


def test_environment_overrides_env_file(env_file, monkeypatch):
    env_file.write_text("BOT_TOKEN=123:from-file\nTZ=Europe/Warsaw\n", encoding="utf-8")
    monkeypatch.setenv("BOT_TOKEN", "123:from-environment")
    cfg = config_module.load_config()
    assert cfg.bot_token == "123:from-environment"
    assert str(cfg.tz) == "Europe/Warsaw"


def test_token_is_hidden_when_config_is_printed(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:very-secret")
    assert "very-secret" not in repr(config_module.load_config())


@pytest.mark.parametrize("value", ["@me", "--5"])
def test_admin_id_must_be_a_number(monkeypatch, value):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("ADMIN_ID", value)
    with pytest.raises(SystemExit, match="ADMIN_ID"):
        config_module.load_config()


@pytest.mark.parametrize("value", ["Mars/Olympus", "/etc/localtime"])
def test_unknown_timezone(monkeypatch, value):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TZ", value)
    with pytest.raises(SystemExit, match="TZ"):
        config_module.load_config()


def test_now_is_kyiv_wall_clock_before_and_after_dst_change(monkeypatch):
    # У 2026 році годинники переводять 29 березня й 25 жовтня (обидва дні: неділя, вихідний).
    cases = [
        ((2026, 3, 28, 8, 30), "2026-03-28 10:30"),  # зимовий час, UTC+2
        ((2026, 3, 30, 7, 30), "2026-03-30 10:30"),  # літній час, UTC+3
        ((2026, 10, 24, 7, 30), "2026-10-24 10:30"),
        ((2026, 10, 26, 8, 30), "2026-10-26 10:30"),
    ]
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    cfg = config_module.load_config()
    for utc, local in cases:
        moment = datetime(*utc, 59, tzinfo=timezone.utc)

        class FrozenClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment.astimezone(tz)

        monkeypatch.setattr(config_module, "datetime", FrozenClock)
        assert f"{cfg.now():%Y-%m-%d %H:%M}" == local
        assert cfg.now().tzinfo is None and cfg.now().second == 0
