"""Лента из данных, которые сайт сам присылает в окно браузера: кадры WebSocket и JSON-ответы.

Так же читается case-battle, только там канал открыт всем и программа подключается к нему сама.
Здесь сайт закрыт проверкой, поэтому программа никуда не подключается и ничего не запрашивает:
она слушает то, что страница уже получила в окне, где человек сам прошёл проверку.

Что остаётся от сообщения: предмет, цена, кейс, тип, редкость, время. Сырые сообщения на диск не
пишутся. Части сообщений с данными игроков (user, nick, avatar, steam, balance …) не читаются вовсе,
ответы личных разделов сайта (профиль, инвентарь, баланс, чат) пропускаются целиком.

Два режима:
- auto — дропы распознаются сами: запись с названием предмета («AK-47 | Redline») и ценой;
- rules — правила из sites/<сайт>.yaml (source.net.rules), формат как у parse.rules.

Для настройки в data/<сайт>.net-debug.json пишется устройство сообщений: имена полей и типы
значений. Текста, ников и адресов картинок там нет.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter, OrderedDict
from typing import Any
from urllib.parse import urlsplit

from .config import DEFAULTS
from .parse import Envelope, Parser, to_float, to_ts, unwrap_centrifugo, unwrap_socketio

MAX_TEXT = 2_000_000      # сообщения больше не разбираются
MAX_NODES = 8000          # узлов JSON на одно сообщение
HISTORY_AGE = 900.0       # события из снимка истории старше этого не берутся
SEEN_CAP = 20000

_USERISH = re.compile("|".join(DEFAULTS["scrub_keys"]) + "|password|session|balance|wallet|deposit|payment|withdraw|"
                      "phone|secret|cookie|auth|signature|ip_?addr", re.I)
_ITEMISH = re.compile(r"item|drop|skin|weapon|prize|win(?!ner)|loot|reward|case", re.I)
_PRIVATE_URL = re.compile(r"/(u|users?|players?|members?|me|my|profile|account|inventory|balance|wallet|payments?|"
                          r"deposit|withdraw|auth|login|logout|session|referr\w*|promo\w*|chat|support|"
                          r"notifications?|settings)(/|$)", re.I)
_FIELD_NAME = re.compile(r"^[A-Za-z_$@][\w$.@:-]{0,31}$")
_SHOWCASE = re.compile(r"(?<![a-z])(top|best|records?|lucky|luckiest|biggest|leaders?|leaderboard|rating|hall)(?![a-z])")
_ITEM_RE = re.compile(r"\S \| \S")
_NUM_RE = re.compile(r"^\s*\d+([.,]\d+)?\s*$")
_ID_KEYS = {"id", "_id", "uuid", "guid", "hash", "drop_id", "live_drop_id", "event_id", "open_id", "game_id", "round_id"}
_TS_KEYS = {"created_at", "created", "time", "timestamp", "date", "datetime", "opened_at", "ts", "created_time", "at"}
_ENUM_KEYS = {"type", "kind", "event", "action", "game", "mode", "source", "origin", "rarity", "quality", "color",
              "colour", "status", "method", "channel", "op", "cmd", "currency", "exterior", "category", "target",
              "topic", "grade", "tier", "e", "t"}
_CASE_WORD = re.compile(r"case|box|crate|container")
_ITEM_PARENT = re.compile(r"item|skin|weapon|drop|prize|win|loot|reward|asset|product")
_FROM_WORD = re.compile(r"(?<![a-z])(from|source|stake|bet|old|prev|previous|input|in|spent|lost|sold)(?![a-z])")
_TO_WORD = re.compile(r"(?<![a-z])(won|win|result|target|to|new|out|reward|prize|received|drop|got)(?![a-z])")
_PRICE_KEY = re.compile(r"price|cost|amount|value|sum|worth")
_PRICE_NOT = re.compile(r"old|discount|percent|chance|count|min|max|profit|multipl|coef|ratio|fee|bonus")
_RARITY_KEY = re.compile(r"rarity|quality|colou?r|grade|tier")
_WEAPON_KEYS = ("weapon", "weapon_name", "gun", "weapon_type", "type_name", "item_type")
_SKIN_KEYS = ("skin", "skin_name", "paint", "paint_name", "pattern", "finish", "name", "title")
_KIND_KEYS = {"type", "kind", "source", "game", "mode", "origin", "from", "event_type", "drop_type", "action",
              "game_type", "source_type", "event"}
_KIND_WORDS = (("upgrade", re.compile(r"upgrad|апгрейд")), ("contract", re.compile(r"contract|craft|trade.?up|контракт")),
               ("battle", re.compile(r"battle|duel|versus|pvp|батл")), ("case", re.compile(r"case|open|box|кейс")))


def _snake(k: Any) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(k)).lower()


def userish(key: Any) -> bool:
    """Поле с данными игрока: в него программа не заходит."""
    k = _snake(key)
    return bool(_USERISH.search(k)) and not _ITEMISH.search(k)


def looks_item(v: Any) -> bool:
    return isinstance(v, str) and 3 < len(v) <= 140 and (bool(_ITEM_RE.search(v)) or v.startswith("★"))


def kind_of(text: Any) -> str | None:
    if not isinstance(text, str) or not text or len(text) > 60:
        return None
    t = _snake(text)
    for kind, rx in _KIND_WORDS:
        if rx.search(t):
            return kind
    return None


def channel_key(kind: str, url: str) -> str:
    """Адрес канала без параметров, с закрытыми числами и длинными кусками: в них бывают ID и ключи."""
    u = urlsplit(url)
    path = u.path
    m = _PRIVATE_URL.search(path)
    if m:
        path = path[:m.end(1)] + "/…"      # дальше в адресе бывает ник или ID человека
    segs = []
    for seg in path.split("/"):
        s = re.sub(r"\d{2,}", "#", seg)
        segs.append(s if len(s) <= 28 else "‹…›")
    return f"{kind} {u.netloc}{'/'.join(segs)}"


def _inflate(v: Any, depth: int = 0) -> Any:
    """Строка с JSON внутри (так шлют Pusher и SignalR) разворачивается в объект."""
    if depth > 6:
        return v
    if isinstance(v, str):
        s = v.strip()
        if len(s) > 2 and s[0] in "{[" and s[-1] in "}]":
            try:
                return _inflate(json.loads(s), depth + 1)
            except ValueError:
                return v
        return v
    if isinstance(v, dict):
        return {k: _inflate(x, depth + 1) for k, x in v.items()}
    if isinstance(v, list):
        return [_inflate(x, depth + 1) for x in v]
    return v


def frame_kind(text: str) -> str:
    if re.match(r"^4[2-6]", text):
        return "socketio"
    if text[:1] in "{[" and ('"push"' in text[:200] or '"result"' in text[:200] or '"publications"' in text[:400]):
        if unwrap_centrifugo(text):
            return "centrifugo"
    return "json"


def _event_name(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    for k in ("event", "target", "type", "action", "channel", "method", "topic", "cmd", "op", "e", "t"):
        v = obj.get(k)
        if isinstance(v, str) and 0 < len(v) <= 60:
            return v
    return None


def envelopes(text: str) -> tuple[str, list[Envelope]]:
    """Кадр → (вид кадра, конверты). Пробует socket.io, centrifugo, затем обычный JSON (в том числе по строкам)."""
    out: list[Envelope] = []
    kind = "json"
    for part in re.split(r"[\x1e\x1f]", text):
        part = part.strip()
        if not part:
            continue
        fk = frame_kind(part)
        if fk == "socketio":
            got = unwrap_socketio(part)
            if got:
                kind = "socketio"
                out.extend(Envelope(e.event, _inflate(e.payload)) for e in got)
            continue
        if fk == "centrifugo":
            kind = "centrifugo"
            out.extend(Envelope(e.event, _inflate(e.payload)) for e in unwrap_centrifugo(part))
            continue
        try:
            obj = json.loads(part)
        except ValueError:
            continue
        obj = _inflate(obj)
        if isinstance(obj, (dict, list)):
            out.append(Envelope(_event_name(obj), obj))
    return kind, out


# ---------------------------------------------------------------- устройство сообщения без содержимого

def _str_shape(s: str) -> str:
    flags = []
    if _ITEM_RE.search(s):
        flags.append("«|»")
    if "★" in s:
        flags.append("★")
    if s.isdigit():
        flags.append("цифры")
    elif re.match(r"^\d{4}-\d\d-\d\d", s):
        flags.append("дата")
    elif s.startswith(("http://", "https://", "//")):
        flags.append("ссылка")
    return "‹" + ", ".join([str(len(s)), *flags]) + "›"


def _enum_ok(v: Any) -> bool:
    if isinstance(v, bool):
        return True
    if isinstance(v, int):
        return -1000 < v < 1000
    return isinstance(v, str) and 0 < len(v) <= 28 and " " not in v and "@" not in v and not re.search(r"\d{4,}", v)


def shape(v: Any, key: str = "", depth: int = 0) -> Any:
    """Имена полей и типы значений. Текст закрыт: видны только длина и вид строки."""
    if key and userish(key):
        return "‹игрок: не читаю›"
    if isinstance(v, dict):
        if depth >= 6:
            return "{…}"
        keys = list(v)
        idlike = [k for k in keys if re.fullmatch(r"[\d_-]+|[0-9a-fA-F-]{16,}", str(k))]
        vals = list(v.values())
        table = len(keys) >= 3 and all(isinstance(x, dict) for x in vals) and len({tuple(sorted(map(str, x))) for x in vals}) == 1
        if len(keys) > 40 or (len(keys) > 2 and len(idlike) == len(keys)) or table:
            # словарь, где именами полей служат ID или ники: имена не пишем
            return {f"‹полей: {len(keys)}, имена как ID›": shape(v[keys[0]], "", depth + 1)}
        pascal = len(keys) >= 3 and all(str(k)[:1].isupper() for k in keys)     # так называет поля .NET
        out = {}
        for k in keys:
            ks = str(k)
            ok = bool(_FIELD_NAME.match(ks)) and not re.search(r"\d{3,}", ks) and len(ks) <= 28 \
                and (not ks[:1].isupper() or ks.isupper() or pascal)
            # имя поля, не похожее на имя из схемы сайта, может оказаться ником: пишем только его длину
            out[ks if ok else f"‹поле, {len(ks)}›"] = shape(v[k], ks, depth + 1)
        return out
    if isinstance(v, list):
        if not v:
            return []
        return [shape(v[0], key, depth + 1), f"… всего {len(v)}"] if len(v) > 1 else [shape(v[0], key, depth + 1)]
    if v is None:
        return None
    if isinstance(v, bool):
        return "да/нет"
    k = _snake(key)
    if isinstance(v, (int, float)):
        if k in _ENUM_KEYS and _enum_ok(v):
            return v
        if isinstance(v, int):
            return f"целое, цифр: {len(str(abs(v)))}"
        return f"дробное, до запятой цифр: {len(str(int(abs(v))))}"
    if isinstance(v, str):
        if k in _ENUM_KEYS and _enum_ok(v):
            return re.sub(r"\d{2,}", "#", v)
        return _str_shape(v)
    return type(v).__name__


# ---------------------------------------------------------------- поиск дропов

class _Budget:
    def __init__(self, n: int = MAX_NODES):
        self.n = n

    def take(self) -> bool:
        self.n -= 1
        return self.n > 0


def _flatten(obj: dict, budget: _Budget, path: tuple = (), depth: int = 0, leaves: list | None = None,
             lists: list | None = None, users: list | None = None) -> tuple[list, list, list]:
    """Листья записи (без списков и без данных игроков), вложенные списки объектов и имена полей игрока.

    В поля игрока программа не заходит. Но само их наличие отличает дроп («кто-то выиграл предмет»)
    от каталога предметов (состав кейса, магазин)."""
    leaves = [] if leaves is None else leaves
    lists = [] if lists is None else lists
    users = [] if users is None else users
    for k, v in obj.items():
        if not budget.take():
            break
        ks = str(k)
        if userish(ks):
            if v not in (None, "", [], {}):
                users.append(ks)
            continue
        p = path + (ks,)
        if isinstance(v, dict):
            if depth < 4:
                _flatten(v, budget, p, depth + 1, leaves, lists, users)
        elif isinstance(v, list):
            if v and isinstance(v[0], dict):
                lists.append((p, v))
        else:
            leaves.append((p, v))
    return leaves, lists, users


def _parents(p: tuple) -> str:
    return " ".join(_snake(x) for x in p[:-1])


def _pick_item(leaves: list) -> tuple[str | None, tuple | None, tuple | None]:
    """→ (название, путь, путь родителя)."""
    best, best_s = None, -99.0
    for p, v in leaves:
        if not looks_item(v):
            continue
        key, par = _snake(p[-1]), _parents(p)
        s = 0.0
        if "hash_name" in key or key in ("full_name", "fullname"):
            s += 3
        elif key in ("name", "title", "item_name", "skin_name", "item", "skin"):
            s += 2
        if _ITEM_PARENT.search(par):
            s += 1
        if _CASE_WORD.search(par) or _FROM_WORD.search(par + " " + key):
            s -= 3
        if _TO_WORD.search(par):
            s += 2
        s -= 0.01 * len(p)
        if s > best_s:
            best, best_s = (p, v), s
    if best:
        return str(best[1]).strip(), best[0], best[0][:-1]
    groups: dict[tuple, dict[str, str]] = {}
    for p, v in leaves:
        if isinstance(v, str) and v.strip():
            groups.setdefault(p[:-1], {})[_snake(p[-1])] = v.strip()
    for par, kv in sorted(groups.items(), key=lambda g: len(g[0])):
        if _CASE_WORD.search(" ".join(_snake(x) for x in par)):
            continue
        a = next((k for k in _WEAPON_KEYS if k in kv), None)
        b = next((k for k in _SKIN_KEYS if k in kv and k != a), None)
        if a and b and 1 < len(kv[a]) <= 40 and 1 < len(kv[b]) <= 80 and kv[a] != kv[b]:
            return f"{kv[a]} | {kv[b]}", par + (f"{a}+{b}",), par
    return None, None, None


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and _NUM_RE.match(v):
        return to_float(v)
    return None


def _pick_price(leaves: list, item_parent: tuple | None) -> tuple[float | None, tuple | None]:
    best, best_s = None, -4.5
    for p, v in leaves:
        key = _snake(p[-1])
        if not _PRICE_KEY.search(key) or _PRICE_NOT.search(key):
            continue
        x = _num(v)
        if x is None or x < 0:
            continue
        par = _parents(p)
        s = 0.0
        if item_parent is not None and p[:-1] == item_parent:
            s += 3
        if key == "price":
            s += 1
        if _ITEM_PARENT.search(par):
            s += 1
        if len(p) == 1:
            s += 1
        if _CASE_WORD.search(par) or _FROM_WORD.search(par + " " + key):
            s -= 5
        s -= 0.01 * len(p)
        if s > best_s:
            best, best_s = (p, x), s
    return (best[1], best[0]) if best else (None, None)


def _pick_case(leaves: list) -> tuple[str | None, tuple | None, float | None]:
    best, best_s = None, 0.0
    for p, v in leaves:
        if not isinstance(v, str) or not (1 < len(v.strip()) <= 80):
            continue
        key = _snake(p[-1])
        last = _snake(p[-2]) if len(p) > 1 else ""
        s = 0.0
        if re.fullmatch(r"(case|box|crate|container)(_?(name|title))?", key):
            s = 4 if key.endswith(("name", "title")) else 3
        elif key in ("name", "title") and _CASE_WORD.search(last):
            s = 4
        elif key == "slug" and _CASE_WORD.search(last):
            s = 1
        if s > best_s:
            best, best_s = (p, v.strip()), s
    if not best:
        return None, None, None
    price = None
    par = best[0][:-1]
    for p, v in leaves:
        if p[:-1] == par and par and re.fullmatch(r"price|cost", _snake(p[-1])):
            price = _num(v)
    if price is None:
        for p, v in leaves:
            if re.fullmatch(r"(case|box|crate)_(price|cost)", _snake(p[-1])):
                price = _num(v)
    return best[1], best[0], price


def _pick_kind(leaves: list, event: str | None, has_case: bool, default: str) -> tuple[str, tuple | None]:
    for p, v in sorted(leaves, key=lambda x: len(x[0])):
        if _snake(p[-1]) in _KIND_KEYS and len(p) <= 3:
            k = kind_of(v)
            if k:
                return k, p
    k = kind_of(event or "")
    if k:
        return k, ("$event",)
    names = " ".join(_snake(x) for p, v in leaves if v not in (None, False, 0, "") for x in p)
    for kind in ("upgrade", "contract", "battle"):
        if kind in names:
            return kind, ("$поля",)
    return ("case" if has_case else default), None


def _pick_uid(leaves: list) -> tuple[Any, tuple | None]:
    best = None
    for p, v in leaves:
        if _snake(p[-1]) not in _ID_KEYS or isinstance(v, bool) or v in (None, ""):
            continue
        if re.search(r"item|skin|case|weapon|asset|box|product|crate", _parents(p)):
            continue
        if isinstance(v, (int, str)) and len(str(v)) <= 64 and (best is None or len(p) < len(best[0])):
            best = (p, v)
    return (best[1], best[0]) if best else (None, None)


def _pick_rarity(leaves: list, item_parent: tuple | None) -> str | None:
    best = None
    for p, v in leaves:
        if not _RARITY_KEY.search(_snake(p[-1])) or isinstance(v, bool) or v in (None, ""):
            continue
        if isinstance(v, (int, str)) and len(str(v)) <= 30:
            if item_parent is not None and p[:-1] == item_parent:
                return str(v)
            best = best or str(v)
    return best


def _pick_ts(leaves: list, now: float) -> float | None:
    for p, v in sorted(leaves, key=lambda x: len(x[0])):
        if _snake(p[-1]) in _TS_KEYS and not isinstance(v, bool) and v not in (None, ""):
            t = to_ts(v)
            if t is not None and 1.4e9 < t < now + 86400:
                return t
    return None


def _dot(p: tuple | None) -> str | None:
    return ".".join(p) if p else None


def find_records(payload: Any, event: str | None, now: float, default_kind: str = "other") -> list[dict]:
    """Все записи сообщения, похожие на дроп: предмет + (обычно) цена."""
    out: list[dict] = []
    budget = _Budget()

    def walk(node: Any, ctx: list, depth: int) -> None:
        if depth > 6 or not budget.take():
            return
        if isinstance(node, list):
            for el in node[:400]:
                if isinstance(el, (dict, list)):
                    walk(el, ctx, depth + 1)
            return
        if not isinstance(node, dict):
            return
        leaves, lists, users = _flatten(node, budget)
        item, ipath, ipar = _pick_item(leaves)
        if item:
            price, ppath = _pick_price(leaves, ipar)
            case, cpath, cprice = _pick_case(leaves)
            if case is None and ctx:
                case, cpath, cprice = _pick_case(ctx)
            kind, kpath = _pick_kind(leaves + ctx, event, case is not None, default_kind)
            uid, upath = _pick_uid(leaves)
            ts = _pick_ts(leaves, now) or _pick_ts(ctx, now)
            out.append({"item": item, "price": price or None, "case": case, "case_price": cprice, "kind": kind,
                        "rarity": _pick_rarity(leaves, ipar), "uid": uid, "ts": ts, "has_user": bool(users),
                        "_map": {"item": _dot(ipath), "price": _dot(ppath), "case": _dot(cpath), "kind": _dot(kpath),
                                 "uid": _dot(upath)}})
            return   # вложенные списки записи (наклейки, состав) — не отдельные дропы
        for p, lst in lists:
            if not userish(p[-1]):
                walk(lst, ctx + leaves, depth + 1)

    walk(payload, [], 0)
    return out


# ---------------------------------------------------------------- наблюдатель одного окна

class _Ev:
    __slots__ = ("n", "shape", "shape_size", "records", "emitted", "skipped", "mapping", "examples", "pmin", "pmax",
                 "batches")

    def __init__(self):
        self.n = self.records = self.emitted = self.batches = 0
        self.shape: Any = None
        self.shape_size = 0
        self.skipped: Counter[str] = Counter()
        self.mapping: dict | None = None
        self.examples: list[dict] = []
        self.pmin: float | None = None
        self.pmax: float | None = None


class _Chan:
    __slots__ = ("kind", "key", "frames", "binary", "bytes", "first", "last", "events", "private", "prev_keys", "polls",
                 "bin_head")

    def __init__(self, kind: str, key: str, now: float):
        self.kind, self.key = kind, key
        self.frames = self.binary = self.bytes = 0
        self.first = self.last = now
        self.events: OrderedDict[str, _Ev] = OrderedDict()
        self.private = False
        self.prev_keys: set = set()
        self.polls: dict[int, int] = {}     # http: сколько раз пришёл ответ с одного и того же адреса
        self.bin_head: Counter[str] = Counter()   # первый байт двоичных кадров: по нему узнаётся формат


class NetWatcher:
    """Сообщения сайта из одного окна → дропы. Состояние только в памяти."""

    def __init__(self, name: str, net_cfg: Any = None, default_kind: str = "other"):
        self.name = name
        self.default_kind = default_kind
        self.chans: OrderedDict[str, _Chan] = OrderedDict()
        self.seen: OrderedDict[str, bool] = OrderedDict()
        self.emitted = 0
        self.first_from: str | None = None    # откуда пришёл первый дроп: для сообщения человеку
        self.changed = False
        self._parsers: dict[tuple, Parser] = {}
        self.configure(net_cfg)

    # ----- настройка

    def configure(self, net_cfg: Any) -> bool:
        if net_cfg in (False, "off", "no"):
            new = ("off", [], [], 1.0)
        elif isinstance(net_cfg, dict):
            rules = list(net_cfg.get("rules") or [])
            auto = net_cfg.get("auto", not rules)
            new = ("rules" if rules and not auto else "auto" if not rules else "both", rules,
                   [str(s).lower() for s in net_cfg.get("skip") or []], float(net_cfg.get("price_scale", 1)))
        else:
            new = ("auto", [], [], 1.0)
        old = getattr(self, "_cfg", None)
        self._cfg = new
        self.mode, self.rules, self.skip, self.price_scale = new
        self._parsers.clear()
        return old is not None and json.dumps(old, sort_keys=True, default=str) != json.dumps(new, sort_keys=True, default=str)

    @property
    def on(self) -> bool:
        return self.mode != "off"

    # ----- приём

    def _fresh(self, key: str) -> bool:
        if key in self.seen:
            return False
        self.seen[key] = True
        if len(self.seen) > SEEN_CAP:
            for _ in range(SEEN_CAP // 10):
                self.seen.popitem(last=False)
        return True

    def feed(self, kind: str, url: str, payload: Any, now: float | None = None) -> tuple[list[dict], dict[str, float]]:
        """Одно сообщение сайта. → (дропы в формате DOM-адаптера, цены кейсов по названию)."""
        now = time.time() if now is None else now
        if not self.on:
            return [], {}
        key = channel_key(kind, url)
        ch = self.chans.get(key)
        if ch is None:
            if len(self.chans) >= 60:
                return [], {}
            ch = self.chans[key] = _Chan(kind, key, now)
            ch.private = bool(_PRIVATE_URL.search(urlsplit(url).path)) and kind == "http"
            self.changed = True
        ch.frames += 1
        ch.last = now
        polls = 0
        if kind == "http":
            h = hash(url)
            if h in ch.polls or len(ch.polls) < 300:
                polls = ch.polls[h] = ch.polls.get(h, 0) + 1
        if isinstance(payload, (bytes, bytearray)):
            ch.bytes += len(payload)
            try:
                payload = bytes(payload).decode("utf-8")
            except UnicodeDecodeError:
                ch.binary += 1
                if len(ch.bin_head) < 6:
                    ch.bin_head[f"0x{payload[0]:02x}"] += 1
                    self.changed = True
                return [], {}
        if not isinstance(payload, str):
            return [], {}
        ch.bytes += len(payload)
        if ch.private or len(payload) > MAX_TEXT or len(payload) < 2:
            return [], {}
        if any(s in key.lower() for s in self.skip):
            return [], {}
        drops: list[dict] = []
        cases: dict[str, float] = {}
        if self.mode in ("rules", "both"):
            drops.extend(self._by_rules(ch, url, payload, now))
        fk, envs = envelopes(payload)
        for env in envs:
            name = re.sub(r"\d{2,}", "#", str(env.event))[:60] if env.event else "—"
            ev = ch.events.get(name)
            if ev is None:
                if len(ch.events) >= 40:
                    continue
                ev = ch.events[name] = _Ev()
                self.changed = True
            ev.n += 1
            if ev.n <= 3:
                sh = shape(env.payload)
                size = len(json.dumps(sh, ensure_ascii=False, default=str))
                if size > ev.shape_size:
                    ev.shape, ev.shape_size = sh, size
                    self.changed = True
            if self.mode in ("auto", "both") and not (self.mode == "both" and drops):
                got = self._auto(ch, ev, name, env, now, polls)
                for d in got:
                    if d.get("case") and d.get("case_price"):
                        cases[d["case"]] = d["case_price"]
                drops.extend(got)
        for d in drops:
            d.pop("case_price", None)
            d.pop("_map", None)
            d.pop("has_user", None)
            if d.get("price") is not None and self.price_scale != 1:
                d["price"] = round(d["price"] * self.price_scale, 4)
        if drops:
            self.emitted += len(drops)
            self.changed = True
            if self.first_from is None:
                self.first_from = key
        return drops, cases

    def _auto(self, ch: _Chan, ev: _Ev, name: str, env: Envelope, now: float, polls: int = 0) -> list[dict]:
        recs = find_records(env.payload, env.event, now, self.default_kind)
        if not recs:
            return []
        ev.records += len(recs)
        ev.batches += 1
        ev.mapping = ev.mapping or recs[0]["_map"]
        words = _snake(name) + " " + _snake(ch.key.split(" ", 1)[-1])
        if _SHOWCASE.search(words) or any(s in name.lower() for s in self.skip):
            ev.skipped["похоже на список лучших дропов, а не на ленту"] += len(recs)
            return []
        http = ch.kind == "http"
        snapshot = len(recs) > 3 or http     # список разом: история при загрузке либо опрос
        # Первый список — то, что было до открытия страницы. Ответ на запрос страницы считается лентой,
        # только если один и тот же адрес опрашивается снова и снова: иначе это каталог, а не лента.
        baseline = snapshot and (polls < 3 if http else ev.batches == 1)
        out: list[dict] = []
        cur_keys = set()
        for r in recs:
            ck = (r["item"], r["price"], r["case"])
            cur_keys.add(ck)
            if not r["has_user"]:
                ev.skipped["в записи нет игрока: похоже на каталог предметов, а не на дроп"] += 1
                continue
            if r["price"] is None and r["case"] is None:
                ev.skipped["нет ни цены, ни кейса"] += 1
                continue
            if r["uid"] is not None:
                r["uid"] = f"{ch.key.split(' ', 1)[-1]}|{name}:{r['uid']}"
                if not self._fresh(r["uid"]):
                    ev.skipped["повтор"] += 1
                    continue
            elif snapshot:
                if http:
                    ev.skipped["в ответе нет ID дропа: новый от старого не отличить"] += 1
                    continue
                if ck in ch.prev_keys:
                    ev.skipped["повтор"] += 1
                    continue
            if baseline:
                # без времени события снимок истории исказил бы темп
                if r["ts"] is None or now - r["ts"] > HISTORY_AGE:
                    ev.skipped["история до открытия страницы"] += 1
                    continue
            if r["ts"] is not None and abs(now - r["ts"]) <= 5:
                r["ts"] = None    # «сейчас»: время прихода точнее часов сайта
            out.append(r)
            if r["price"] is not None:
                ev.pmin = r["price"] if ev.pmin is None else min(ev.pmin, r["price"])
                ev.pmax = r["price"] if ev.pmax is None else max(ev.pmax, r["price"])
            if len(ev.examples) < 3:
                ev.examples.append({k: r[k] for k in ("item", "price", "case", "case_price", "kind", "rarity")})
        if snapshot:
            ch.prev_keys = cur_keys
        ev.emitted += len(out)
        return out

    def _by_rules(self, ch: _Chan, url: str, text: str, now: float) -> list[dict]:
        out: list[dict] = []
        for i, rule in enumerate(self.rules):
            if rule.get("url") and str(rule["url"]).lower() not in url.lower():
                continue
            frame = rule.get("frame") or frame_kind(text)
            pk = (i, frame)
            parser = self._parsers.get(pk)
            if parser is None:
                body = {k: v for k, v in rule.items() if k not in ("url", "frame", "event_path", "payload_path")}
                parser = self._parsers[pk] = Parser({"name": self.name, "timezone": "UTC", "parse": {
                    "frame": frame, "event_path": rule.get("event_path"), "payload_path": rule.get("payload_path"),
                    "rules": [body]}})
            for part in re.split(r"[\x1e\x1f]", text):
                if not part.strip():
                    continue
                for d in parser.parse(part.strip(), now):
                    if d.uid is not None and not self._fresh("r:" + d.uid):
                        continue
                    out.append({"item": d.item, "price": d.price, "case": d.case, "rarity": d.rarity, "kind": d.kind,
                                "uid": d.uid, "ts": None if abs(now - d.ts) <= 5 else d.ts})
            if out:
                ev = ch.events.setdefault(f"правило {i + 1}", _Ev())
                ev.emitted += len(out)
                break
        return out

    # ----- для настройки

    def debug(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        chans = []
        for ch in sorted(self.chans.values(), key=lambda c: (-sum(e.emitted for e in c.events.values()),
                                                             -sum(e.records for e in c.events.values()), -c.frames))[:30]:
            evs = []
            order = sorted(ch.events.items(), key=lambda kv: (-kv[1].emitted, -kv[1].records, -kv[1].n))
            for i, (name, ev) in enumerate(order[:25]):
                e: dict[str, Any] = {"event": name, "messages": ev.n}
                if ev.records or ev.emitted:
                    e.update({"records": ev.records, "drops": ev.emitted, "skipped": dict(ev.skipped),
                              "fields": ev.mapping, "examples": ev.examples})
                    if ev.pmin is not None:
                        e["price_range"] = [ev.pmin, ev.pmax]
                if ev.shape is not None and (ev.records or i < 8):
                    e["shape"] = ev.shape
                evs.append(e)
            c: dict[str, Any] = {"channel": ch.key, "messages": ch.frames, "bytes": ch.bytes,
                                 "first_s_ago": round(now - ch.first), "last_s_ago": round(now - ch.last)}
            if ch.binary:
                c["binary"] = ch.binary
                c["binary_first_byte"] = dict(ch.bin_head)
            if ch.private:
                c["note"] = "личный раздел сайта: не читаю"
            c["events"] = evs
            chans.append(c)
        return {"site": self.name, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "mode": self.mode,
                "drops": self.emitted, "first_from": self.first_from, "channels": chans}
