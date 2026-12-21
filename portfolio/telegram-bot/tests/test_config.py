"""Налаштування зі змінних оточення."""

import pytest

from barbershop import config as config_module


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    # Не підхоплювати справжній .env розробника під час тестів.
    monkeypatch.setattr(config_module, "load_dotenv", lambda *a, **k: None)
    for name in ("BOT_TOKEN", "ADMIN_ID", "TZ", "DB_PATH"):
        monkeypatch.delenv(name, raising=False)


def test_missing_token_stops_with_clear_message(monkeypatch):
    with pytest.raises(SystemExit, match="BOT_TOKEN"):
        config_module.load_config()


def test_defaults(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    cfg = config_module.load_config()
    assert cfg.admin_id is None
    assert str(cfg.tz) == "Europe/Kyiv"
    assert cfg.db_path == "bookings.db"


def test_admin_id_must_be_a_number(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("ADMIN_ID", "@me")
    with pytest.raises(SystemExit, match="ADMIN_ID"):
        config_module.load_config()


def test_unknown_timezone(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TZ", "Mars/Olympus")
    with pytest.raises(SystemExit, match="TZ"):
        config_module.load_config()
