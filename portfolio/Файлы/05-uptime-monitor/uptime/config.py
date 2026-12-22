"""Loading and validating the list of services (sites.json or sites.yaml)."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import tzinfo
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULTS: dict[str, Any] = {
    "interval": 60,
    "timeout": 10,
    "expected_status": 200,
    "fail_threshold": 3,
    "cert_warn_days": 14,
}


class ConfigError(ValueError):
    """The config file is missing or has a mistake in it."""


@dataclass(frozen=True)
class Service:
    name: str
    url: str
    expected_status: tuple[int, ...] = (200,)
    keyword: str | None = None
    timeout: float = 10.0
    interval: float = 60.0
    fail_threshold: int = 3
    cert_warn_days: int = 14
    ca_file: str | None = None

    @property
    def is_https(self) -> bool:
        return self.url.lower().startswith("https://")


@dataclass
class Config:
    services: list[Service]
    title: str = "Стан сервісів"
    brand: str = ""
    note: str = ""  # a line shown at the top of the status page, e.g. "Демо: сервіси вигадані"
    lang: str = "uk"
    timezone: str = "Europe/Kyiv"
    base_dir: Path = field(default_factory=Path.cwd)

    def tz(self) -> tzinfo:
        return load_timezone(self.timezone)


def load_timezone(name: str) -> tzinfo:
    """ZoneInfo with a fallback to the computer's local zone.

    On Windows the time zone database comes from the ``tzdata`` package
    (it is in requirements.txt).
    """
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        from datetime import datetime

        return datetime.now().astimezone().tzinfo  # type: ignore[return-value]


def _check_timezone(name: str) -> None:
    """A misspelt zone must not silently turn into local time."""
    from zoneinfo import ZoneInfo

    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError) as exc:
        try:
            ZoneInfo("UTC")
        except Exception:
            return  # no time zone database at all (Windows without tzdata): local time is used
        raise ConfigError(f"timezone: невідомий часовий пояс «{name}» (приклад: Europe/Kyiv)") from exc


def _read_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigError(f"Файл налаштувань не знайдено: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")  # -sig: Notepad on Windows may put a BOM first
    except UnicodeDecodeError as exc:
        raise ConfigError(f"{path.name}: збережіть файл у кодуванні UTF-8") from exc
    if path.suffix.lower() in {".yml", ".yaml"}:
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ConfigError("Для YAML потрібен пакет PyYAML: pip install pyyaml") from exc
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ConfigError(f"{path.name}: помилка YAML: {exc}") from exc
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path.name}: помилка JSON у рядку {exc.lineno}: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: очікувався об'єкт з ключем \"services\"")
    return data


def _statuses(value: Any, where: str) -> tuple[int, ...]:
    items = value if isinstance(value, list) else [value]
    try:
        codes = tuple(int(v) for v in items)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: expected_status має бути числом або списком чисел") from exc
    if not codes or any(c < 100 or c > 599 for c in codes):
        raise ConfigError(f"{where}: expected_status має бути в межах 100–599")
    return codes


def _positive(value: Any, key: str, where: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: {key} має бути числом") from exc
    if not math.isfinite(number) or number <= 0:
        raise ConfigError(f"{where}: {key} має бути більше нуля")
    return number


def _whole(value: Any, key: str, where: str, minimum: int) -> int:
    """A whole number not smaller than ``minimum`` (3 and 3.0 are fine, 2.5 is not)."""
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{where}: {key} має бути цілим числом") from exc
    if not number.is_integer() or number < minimum:
        raise ConfigError(f"{where}: {key} має бути цілим числом, не меншим за {minimum}")
    return int(number)


def _has_host(url: str) -> bool:
    try:
        parts = urlsplit(url)
        parts.port  # raises ValueError for a port that is not a number or is out of range
        return bool(parts.hostname)
    except ValueError:
        return False


def parse_config(data: dict[str, Any], base_dir: Path) -> Config:
    page = data.get("page") or {}
    for key, value in (("defaults", data.get("defaults") or {}), ("page", page)):
        if not isinstance(value, dict):
            raise ConfigError(f"\"{key}\" має бути об'єктом з налаштуваннями")
    defaults = {**DEFAULTS, **(data.get("defaults") or {})}
    raw_services = data.get("services")
    if not isinstance(raw_services, list) or not raw_services:
        raise ConfigError("У налаштуваннях немає жодного сервісу (ключ \"services\")")

    services: list[Service] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_services, start=1):
        if not isinstance(raw, dict):
            raise ConfigError(f"Сервіс №{index}: очікувався об'єкт")
        item = {**defaults, **raw}
        name = str(item.get("name") or "").strip()
        where = f"Сервіс «{name}»" if name else f"Сервіс №{index}"
        if not name:
            raise ConfigError(f"{where}: не вказано name")
        if name in seen:
            raise ConfigError(f"{where}: така назва вже є, назви мають бути різні")
        seen.add(name)
        url = str(item.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            raise ConfigError(f"{where}: url має починатися з http:// або https://")
        if not _has_host(url):
            raise ConfigError(f"{where}: в url немає адреси сайту або неправильний порт")
        ca_file = item.get("ca_file")
        if ca_file:
            ca_path = Path(ca_file)
            ca_file = str(ca_path if ca_path.is_absolute() else (base_dir / ca_path))
        services.append(
            Service(
                name=name,
                url=url,
                expected_status=_statuses(item.get("expected_status"), where),
                keyword=(str(item["keyword"]) if item.get("keyword") else None),
                timeout=_positive(item.get("timeout"), "timeout", where),
                interval=_positive(item.get("interval"), "interval", where),
                fail_threshold=_whole(item.get("fail_threshold"), "fail_threshold", where, 1),
                cert_warn_days=_whole(item.get("cert_warn_days") or 0, "cert_warn_days", where, 0),
                ca_file=ca_file or None,
            )
        )

    lang = str(data.get("lang") or "uk").lower()
    if lang not in {"uk", "en"}:
        raise ConfigError("lang має бути \"uk\" або \"en\"")
    timezone = str(data.get("timezone") or "Europe/Kyiv")
    _check_timezone(timezone)
    return Config(
        services=services,
        title=str(page.get("title") or ("Стан сервісів" if lang == "uk" else "Service status")),
        brand=str(page.get("brand") or ""),
        note=str(page.get("note") or ""),
        lang=lang,
        timezone=timezone,
        base_dir=base_dir,
    )


def load_config(path: str | Path) -> Config:
    path = Path(path)
    return parse_config(_read_file(path), base_dir=path.resolve().parent)
