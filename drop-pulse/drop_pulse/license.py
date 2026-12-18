"""Вход по ключу HeadLessDROP.

Ключ подписан закрытым ключом владельца (Ed25519). В программу вшит только открытый
ключ (license_pub.py): проверить подпись может каждая копия, а выпустить новый ключ —
только тот, у кого есть owner.key. Подделать ключ без owner.key нельзя.

Ключ можно привязать к компьютеру (ID компьютера — хэш системного MachineGuid) и
ограничить сроком. Если рядом с программой лежит owner.key, она работает в режиме
владельца: ключ не нужен, а в приложении есть раздел «Ключи» для выдачи ключей.

Честно о пределах: это защита от передачи программы другим людям, а не от взлома.
Программу на Python можно разобрать и вырезать проверку, если очень захотеть.
"""
from __future__ import annotations

import base64
import hashlib
import os
import struct
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from . import license_pub

PREFIX = "HLD-"
OWNER_PREFIX = "HLD-OWNER-"
MAGIC = b"HLD1"
EPOCH = date(2024, 1, 1)
MAX_NAME = 40
LICENSE_FILE = Path("data") / "license.key"
SEEN_FILE = Path("data") / ".hld_seen"


class LicenseError(Exception):
    pass


@dataclass
class License:
    name: str
    expires: date | None        # None — бессрочно
    bound: bool                 # привязан к компьютеру
    issued: date
    owner: bool = False
    key: str = ""

    @property
    def days_left(self) -> int | None:
        return None if self.expires is None else (self.expires - date.today()).days

    def as_dict(self) -> dict:
        return {"name": self.name, "expires": self.expires.isoformat() if self.expires else None,
                "days_left": self.days_left, "bound": self.bound, "issued": self.issued.isoformat(),
                "owner": self.owner}


# ---------- ID компьютера ----------

def _raw_machine_id() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                return str(winreg.QueryValueEx(k, "MachineGuid")[0])
        except OSError:
            pass
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            v = Path(p).read_text().strip()
            if v:
                return v
        except OSError:
            pass
    return f"node-{uuid.getnode():012x}"


def _digest(raw: str) -> bytes:
    return hashlib.sha256(b"HeadLessDROP|" + raw.encode()).digest()[:10]


def _b32(b: bytes) -> str:
    return base64.b32encode(b).decode().rstrip("=")


def _unb32(s: str) -> bytes:
    s = s.strip().upper().replace("-", "").replace(" ", "").replace("\n", "")
    return base64.b32decode(s + "=" * (-len(s) % 8))


def _group(s: str, n: int) -> str:
    return "-".join(s[i:i + n] for i in range(0, len(s), n))


def machine_digest() -> bytes:
    return _digest(os.environ.get("HLD_MACHINE_ID") or _raw_machine_id())


def machine_id() -> str:
    """ID этого компьютера для выдачи ключа: XXXX-XXXX-XXXX-XXXX."""
    return _group(_b32(machine_digest()), 4)


def parse_machine_id(text: str) -> bytes:
    try:
        b = _unb32(text)
    except (ValueError, base64.binascii.Error) as e:
        raise LicenseError("ID компьютера записан с ошибкой") from e
    if len(b) != 10:
        raise LicenseError("ID компьютера записан с ошибкой: нужно 16 знаков, XXXX-XXXX-XXXX-XXXX")
    return b


# ---------- ключи ----------

def _days(d: date) -> int:
    return (d - EPOCH).days


def _pack(name: str, hwid: bytes | None, issued: date, expires: date | None) -> bytes:
    nb = name.encode("utf-8")[:MAX_NAME]
    flags = 1 if hwid else 0
    return struct.pack(">BB10sHHB", 1, flags, hwid or b"\0" * 10, _days(issued),
                       _days(expires) if expires else 0, len(nb)) + nb


def issue(private: Ed25519PrivateKey, name: str, hwid: str | None = None, days: int | None = None,
          today: date | None = None) -> str:
    """Выпустить ключ. hwid=None — на любой компьютер, days=None — бессрочно."""
    today = today or date.today()
    name = (name or "").strip() or "без имени"
    expires = today + timedelta(days=int(days)) if days else None
    payload = _pack(name, parse_machine_id(hwid) if hwid else None, today, expires)
    sig = private.sign(MAGIC + payload)
    return PREFIX + _group(_b32(payload + sig), 5)


def _public() -> Ed25519PublicKey:
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(license_pub.PUBLIC_KEY))


def verify(key: str, digest: bytes | None = None, today: date | None = None) -> License:
    text = (key or "").strip()
    if not text.upper().startswith(PREFIX) or text.upper().startswith(OWNER_PREFIX):
        raise LicenseError("это не ключ HeadLessDROP: он начинается с HLD-")
    try:
        blob = _unb32(text[len(PREFIX):])
    except (ValueError, base64.binascii.Error) as e:
        raise LicenseError("ключ скопирован не полностью или с ошибкой") from e
    if len(blob) < 17 + 64:
        raise LicenseError("ключ скопирован не полностью")
    payload, sig = blob[:-64], blob[-64:]
    try:
        _public().verify(sig, MAGIC + payload)
    except InvalidSignature as e:
        raise LicenseError("ключ не подходит: подпись неверная") from e
    ver, flags, hwid, issued_d, exp_d, nlen = struct.unpack(">BB10sHHB", payload[:17])
    if ver != 1:
        raise LicenseError("ключ от другой версии программы")
    name = payload[17:17 + nlen].decode("utf-8", "replace")
    today = today or date.today()
    lic = License(name=name, expires=EPOCH + timedelta(days=exp_d) if exp_d else None, bound=bool(flags & 1),
                  issued=EPOCH + timedelta(days=issued_d), key=text)
    if lic.bound and hwid != (digest if digest is not None else machine_digest()):
        raise LicenseError("ключ выдан для другого компьютера. Отправьте владельцу ID этого компьютера")
    if lic.expires is not None and today > lic.expires:
        raise LicenseError(f"срок ключа закончился {lic.expires:%d.%m.%Y}. Попросите у владельца новый ключ")
    return lic


# ---------- режим владельца ----------

def owner_private(path: Path) -> Ed25519PrivateKey | None:
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not text.startswith(OWNER_PREFIX):
        return None
    try:
        priv = Ed25519PrivateKey.from_private_bytes(base64.b64decode(text[len(OWNER_PREFIX):]))
    except ValueError:
        return None
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return priv if base64.b64encode(pub).decode() == license_pub.PUBLIC_KEY else None


def owner_key_text(priv: Ed25519PrivateKey) -> str:
    from cryptography.hazmat.primitives.serialization import NoEncryption, PrivateFormat
    raw = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    return OWNER_PREFIX + base64.b64encode(raw).decode()


def owner_paths() -> list[Path]:
    from .resources import work_dir
    return [work_dir() / "owner.key", Path("owner.key")]


def find_owner() -> Ed25519PrivateKey | None:
    for p in owner_paths():
        priv = owner_private(p)
        if priv:
            return priv
    return None


# ---------- активация ----------

def _check_clock(lic: License) -> None:
    """Ключ со сроком: если часы компьютера перевели назад больше чем на сутки — не пускаем."""
    if lic.expires is None:
        return
    now = int(time.time() // 86400)
    try:
        seen = int(SEEN_FILE.read_text().strip() or 0)
    except (OSError, ValueError):
        seen = 0
    if seen and now < seen - 1:
        raise LicenseError("часы компьютера переведены назад. Поставьте правильную дату и время")
    if now > seen:
        try:
            SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            SEEN_FILE.write_text(str(now))
        except OSError:
            pass


def current() -> License:
    """Действующая лицензия: owner.key рядом с программой или активированный ключ."""
    if find_owner():
        return License(name="владелец", expires=None, bound=False, issued=date.today(), owner=True)
    try:
        key = LICENSE_FILE.read_text(encoding="utf-8").strip()
    except OSError as e:
        raise LicenseError("программа не активирована: введите ключ") from e
    lic = verify(key)
    _check_clock(lic)
    return lic


def activate(key: str) -> License:
    lic = verify(key)
    _check_clock(lic)
    LICENSE_FILE.parent.mkdir(parents=True, exist_ok=True)
    LICENSE_FILE.write_text(lic.key, encoding="utf-8")
    return lic


def deactivate() -> None:
    LICENSE_FILE.unlink(missing_ok=True)


def required() -> bool:
    """В собранном exe ключ нужен всегда; из исходников — только если HLD_LICENSE=1 (для тестов)."""
    return bool(getattr(sys, "frozen", False)) or os.environ.get("HLD_LICENSE") == "1"


def new_owner_key() -> tuple[str, str]:
    """Новая пара: (текст owner.key, открытый ключ для license_pub.py)."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return owner_key_text(priv), base64.b64encode(pub).decode()
