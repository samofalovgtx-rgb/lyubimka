"""Сырое сообщение → Drop по правилам из sites/<site>.yaml.

Сначала кадр разворачивается в «конверты» (имя события + полезная нагрузка),
потом к каждому конверту применяется первое подходящее правило из parse.rules.

Путь к полю: "a.b.0.c" (числа — индексы списков), "$root.x" — от корня нагрузки,
"$event" — имя события. Спецификация поля — строка-путь, список путей
(первый непустой) или словарь {path, default, map, scale, format, join, sep, const}.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .model import KINDS, Drop


@dataclass(slots=True)
class Envelope:
    event: str | None
    payload: Any


# ---------------------------------------------------------------- кадры

_SIO_RE = re.compile(r"^4([2-6])(/[^,\[{]*,)?(\d+)?(.*)$", re.S)


def unwrap_socketio(text: str) -> list[Envelope]:
    """Engine.IO/Socket.IO: '42["event",{...}]', '42/ns,["ev",..]', '421[...]'."""
    m = _SIO_RE.match(text)
    if not m:
        return []
    try:
        arr = json.loads(m.group(4))
    except ValueError:
        return []
    if not isinstance(arr, list) or not arr:
        return []
    if isinstance(arr[0], str):
        event = arr[0]
        payload = arr[1] if len(arr) == 2 else arr[1:]
    else:  # ACK без имени события
        event, payload = None, arr if len(arr) != 1 else arr[0]
    return [Envelope(event, payload)]


def _json_objects(text: str) -> list[Any]:
    try:
        return [json.loads(text)]
    except ValueError:
        out = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out


def unwrap_centrifugo(text: str) -> list[Envelope]:
    """Centrifugo JSON: {"push":{"channel":c,"pub":{"data":d}}} (v3+) и {"result":{...}} (v2)."""
    out = []
    for obj in _json_objects(text):
        if not isinstance(obj, dict):
            continue
        push = obj.get("push")
        if isinstance(push, dict) and isinstance(push.get("pub"), dict):
            out.append(Envelope(push.get("channel"), push["pub"].get("data")))
            continue
        res = obj.get("result")
        if isinstance(res, dict) and "channel" in res and isinstance(res.get("data"), dict):
            out.append(Envelope(res.get("channel"), res["data"].get("data")))
            continue
        sub = obj.get("subscribe") or (res if isinstance(res, dict) else None)
        if isinstance(sub, dict) and isinstance(sub.get("publications"), list):
            for pub in sub["publications"]:
                if isinstance(pub, dict):
                    out.append(Envelope("$history", pub.get("data")))
    return out


def unwrap_json(text: str, event_path: str | None, payload_path: str | None) -> list[Envelope]:
    out = []
    for obj in _json_objects(text):
        objs = obj if isinstance(obj, list) and event_path else [obj]
        for o in objs:
            ev = get_path(o, event_path) if event_path else None
            pl = get_path(o, payload_path) if payload_path else o
            out.append(Envelope(None if ev is None else str(ev), pl))
    return out


# ---------------------------------------------------------------- пути и значения

def get_path(obj: Any, path: str | None) -> Any:
    if path is None or path in ("", "."):
        return obj
    cur = obj
    for seg in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, list):
            if re.fullmatch(r"-?\d+", seg):
                i = int(seg)
                cur = cur[i] if -len(cur) <= i < len(cur) else None
            else:
                return None
        elif isinstance(cur, dict):
            cur = cur.get(seg)
        else:
            return None
    return cur


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def resolve(spec: Any, item: Any, root: Any, event: str | None) -> Any:
    if spec is None:
        return None
    if isinstance(spec, str):
        if spec == "$event":
            return event
        if spec.startswith("$root"):
            return get_path(root, spec[len("$root."):] if spec != "$root" else None)
        return get_path(item, spec)
    if isinstance(spec, list):
        for s in spec:
            v = resolve(s, item, root, event)
            if not _empty(v):
                return v
        return None
    if isinstance(spec, dict):
        if "const" in spec:
            return spec["const"]
        if "join" in spec:
            parts = [resolve(p, item, root, event) for p in spec["join"]]
            parts = [str(p).strip() for p in parts if not _empty(p)]
            return spec.get("sep", " ").join(parts) if parts else spec.get("default")
        v = resolve(spec.get("path"), item, root, event)
        if _empty(v):
            v = spec.get("default")
        if "map" in spec and v is not None:
            mapping = {str(k): val for k, val in spec["map"].items()}
            v = mapping.get(str(v), spec.get("map_default", v))
        return v
    return spec


def to_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\u00a0", "").replace(" ", "")
    s = re.sub(r"[^0-9,.\-]", "", s)
    if not s:
        return None
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


@lru_cache(maxsize=16)
def _zone(tz: str):
    if tz == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):  # в Windows без пакета tzdata зон нет
        import logging
        logging.getLogger("drop_pulse.parse").warning("часовой пояс %s не найден, считаю время в UTC", tz)
        return timezone.utc


def to_ts(v: Any, fmt: str = "auto", tz: str = "UTC") -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) or re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", str(v)):
        x = float(v)
        if fmt == "unix_ms" or (fmt == "auto" and x > 1e11):
            x /= 1000.0
        return x
    s = str(v).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s.replace(" ", "T", 1) if "T" not in s else s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_zone(tz))
    return dt.timestamp()


def _hash(*parts: Any) -> str:
    return hashlib.sha1("\x1f".join("" if p is None else str(p) for p in parts).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- парсер

_SKIP = object()

class Parser:
    def __init__(self, cfg: dict):
        self.source = cfg["name"]
        self.tz = cfg.get("timezone") or "UTC"
        p = cfg["parse"]
        self.frame = p.get("frame", "json")
        self.event_path = p.get("event_path")
        self.payload_path = p.get("payload_path")
        self.rules = [self._compile(r) for r in p.get("rules") or []]
        self.events_seen: Counter[str] = Counter()
        self.events_matched: Counter[str] = Counter()
        self.bad_items = 0
        self.history_skipped = 0

    @staticmethod
    def _compile(rule: dict) -> dict:
        r = dict(rule)
        ev = r.get("event")
        if isinstance(ev, str) and ev.startswith("re:"):
            r["_event_re"] = re.compile(ev[3:])
        elif isinstance(ev, list):
            r["_event_set"] = {str(e) for e in ev}
        r.setdefault("fields", {})
        return r

    def envelopes(self, text: str) -> list[Envelope]:
        if self.frame == "socketio":
            return unwrap_socketio(text)
        if self.frame == "centrifugo":
            return unwrap_centrifugo(text)
        return unwrap_json(text, self.event_path, self.payload_path)

    def _rule_for(self, env: Envelope) -> dict | None:
        for r in self.rules:
            ev = r.get("event")
            if "_event_re" in r:
                if env.event is None or not r["_event_re"].search(env.event):
                    continue
            elif "_event_set" in r:
                if env.event not in r["_event_set"]:
                    continue
            elif ev is not None and env.event != str(ev):
                continue
            where = r.get("where") or {}
            if any(str(get_path(env.payload, k)) != str(v) for k, v in where.items()):
                continue
            return r
        return None

    def parse(self, text: str, recv_t: float) -> list[Drop]:
        drops: list[Drop] = []
        for env in self.envelopes(text):
            self.events_seen[str(env.event)] += 1
            rule = self._rule_for(env)
            if rule is None or rule.get("skip"):
                continue
            self.events_matched[str(env.event)] += 1
            items = resolve(rule.get("items", ""), env.payload, env.payload, env.event)
            if items is None:
                continue
            for it in items if isinstance(items, list) else [items]:
                d = self._drop(rule, it, env, recv_t)
                if d is None:
                    self.bad_items += 1
                elif d is not _SKIP:
                    drops.append(d)
        return drops

    def _drop(self, rule: dict, it: Any, env: Envelope, recv_t: float) -> Any:
        f = rule["fields"]

        def val(name: str) -> Any:
            return resolve(f.get(name), it, env.payload, env.event)

        item = val("item")
        if _empty(item):
            return None
        ts_spec = f.get("ts")
        fmt = ts_spec.get("format", "auto") if isinstance(ts_spec, dict) else "auto"
        site_ts = to_ts(val("ts"), fmt, self.tz)
        if site_ts is None and rule.get("history"):
            self.history_skipped += 1
            return _SKIP  # снимок истории без времени исказил бы темп
        ts = site_ts if site_ts is not None else recv_t

        price = to_float(val("price"))
        pspec = f.get("price")
        if price is not None and isinstance(pspec, dict) and "scale" in pspec:
            price *= float(pspec["scale"])

        kind = val("kind")
        kind = str(kind).lower() if kind is not None else str(rule.get("kind", "case"))
        if kind not in KINDS:
            kind = "other"

        case = val("case")
        rarity = val("rarity")
        raw_uid = val("uid")
        if not _empty(raw_uid):
            uid = _hash(self.source, raw_uid)
        elif site_ts is not None:
            uid = _hash(self.source, round(site_ts, 3), case, item, price)
        else:
            uid = None
        return Drop(
            ts=ts,
            source=self.source,
            kind=kind,
            case=None if _empty(case) else str(case).strip(),
            item=str(item).strip(),
            price=price,
            rarity=None if _empty(rarity) else str(rarity).strip(),
            uid=uid,
        )


def parse_all(parser: Parser, messages: Iterable[tuple[float, str]]) -> list[Drop]:
    out: list[Drop] = []
    for t, text in messages:
        out.extend(parser.parse(text, t))
    return out
