"""Загрузка sites/<site>.yaml с настройками по умолчанию."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

DEFAULTS: dict[str, Any] = {
    "name": None,
    "url": None,
    "currency": "",
    "timezone": "UTC",  # для ISO-времени без зоны
    "source": {
        "type": "ws",  # ws | poll | dom
        "min_interval": 2.0,  # poll: не чаще раза в 2 секунды (жёсткий минимум)
        "interval": 3.0,
        "idle_timeout": 120.0,  # ws: переподключиться, если тишина дольше
        "headers": {},
        "on_open": [],
        "auto_reply": {},
    },
    "parse": {
        "frame": "json",  # json | socketio | centrifugo
        "event_path": None,
        "payload_path": None,
        "rules": [],
    },
    # Подстроки ключей, которые вырезаются из сырых сообщений перед записью в fixtures/.
    "scrub_keys": [
        "user", "nick", "avatar", "steam", "player", "login", "email", "profile",
        "account", "owner", "winner", "creator", "author", "member", "token",
        "trade", "chat", "referr", "promo",
    ],
    "scrub_exact": ["ip", "uid_user", "sid"],  # точные имена ключей
    "scrub_extra": [],  # дополнительные подстроки для сайта (например, картинки ради размера)
    "keep_keys": [],  # исключения из scrub_keys (точное имя ключа)
    "metrics": {
        "window_sec": 300,
        "step_sec": 10,
        "background_hours": 24,
        "same_time_of_day": False,
        "time_of_day_tolerance_min": 60,
        "high_price": None,  # None → 95-й перцентиль цен за всю историю
        "high_quantile": 0.95,
        "weights": {"tempo": 0.3, "value_rate": 0.3, "high_share": 0.4},
        "calibration_hours": 1,
        "hysteresis": 3,
    },
    "cases": {},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


# Правила разбора сообщений DOM-адаптера: подставляются, если в yaml их нет.
DOM_PARSE = {
    "frame": "json",
    "event_path": "event",
    "payload_path": "data",
    "rules": [{"event": "dom", "fields": {"item": "item", "price": "price", "case": "case",
                                          "rarity": "rarity", "kind": "kind", "uid": "uid"}},
              # дропы из данных, которые сайт прислал в окно (netfeed.py); время события — если сайт его дал
              {"event": "net", "fields": {"item": "item", "price": "price", "case": "case",
                                          "rarity": "rarity", "kind": "kind", "uid": "uid", "ts": "ts"}}],
}


def _finish(cfg: dict) -> dict:
    if cfg["source"].get("type") == "dom" and not cfg["parse"].get("rules"):
        cfg["parse"] = copy.deepcopy(DOM_PARSE)
    if cfg["source"].get("type") == "dom" and not cfg["source"].get("url"):
        cfg["source"]["url"] = cfg.get("url")
    return cfg


def load_site(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, raw)
    if not cfg.get("name"):
        cfg["name"] = path.stem
    return _finish(cfg)


def site_from_dict(raw: dict) -> dict[str, Any]:
    cfg = _merge(DEFAULTS, raw)
    cfg["name"] = cfg.get("name") or "site"
    return _finish(cfg)
