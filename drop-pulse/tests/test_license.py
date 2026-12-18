"""Вход по ключу: подпись, привязка к компьютеру, срок, режим владельца, закрытые команды."""
import base64
from datetime import date, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from drop_pulse import license as L


@pytest.fixture
def keys(monkeypatch, tmp_path):
    """Своя пара ключей для теста: открытый ключ подменяется, рабочая папка — временная."""
    priv = Ed25519PrivateKey.generate()
    pub = base64.b64encode(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    monkeypatch.setattr(L.license_pub, "PUBLIC_KEY", pub)
    monkeypatch.setenv("HLD_MACHINE_ID", "test-machine")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(L, "owner_paths", lambda: [tmp_path / "owner.key"])
    return priv


def test_machine_id_format(keys):
    mid = L.machine_id()
    assert len(mid) == 19 and mid.count("-") == 3
    assert L.parse_machine_id(mid.lower().replace("-", " ")) == L.machine_digest()
    with pytest.raises(L.LicenseError):
        L.parse_machine_id("ABCD-EFGH")


def test_issue_and_verify_bound_key(keys):
    key = L.issue(keys, "Покупатель", hwid=L.machine_id(), days=30)
    assert key.startswith("HLD-")
    lic = L.verify(key)
    assert lic.name == "Покупатель" and lic.bound and lic.days_left == 30
    # переносы строк и пробелы при копировании не мешают
    assert L.verify(key.replace("-", "-\n ", 3)).name == "Покупатель"
    with pytest.raises(L.LicenseError, match="другого компьютера"):
        L.verify(key, digest=b"\x01" * 10)


def test_unbound_and_perpetual(keys):
    key = L.issue(keys, "Все", days=None)
    lic = L.verify(key, digest=b"\x02" * 10)
    assert not lic.bound and lic.expires is None


def test_expired_and_tampered(keys):
    old = L.issue(keys, "Старый", days=10, today=date.today() - timedelta(days=20))
    with pytest.raises(L.LicenseError, match="срок ключа закончился"):
        L.verify(old)
    key = L.issue(keys, "Честный", days=5)
    body = key[len(L.PREFIX):].replace("-", "")
    forged = L.PREFIX + ("A" if body[0] != "A" else "B") + body[1:]
    with pytest.raises(L.LicenseError):
        L.verify(forged)
    other = Ed25519PrivateKey.generate()  # чужой «владелец»
    with pytest.raises(L.LicenseError, match="подпись"):
        L.verify(L.issue(other, "Подделка"))
    for bad in ("", "hello", "HLD-", "HLD-AAAA"):
        with pytest.raises(L.LicenseError):
            L.verify(bad)


def test_activate_current_and_owner(keys, tmp_path):
    with pytest.raises(L.LicenseError, match="не активирована"):
        L.current()
    key = L.issue(keys, "Клиент", hwid=L.machine_id(), days=3)
    L.activate(key)
    assert L.current().name == "Клиент"
    L.deactivate()
    with pytest.raises(L.LicenseError):
        L.current()
    # owner.key рядом с программой — режим владельца
    (tmp_path / "owner.key").write_text(L.owner_key_text(keys))
    lic = L.current()
    assert lic.owner and L.find_owner() is not None
    # owner.key от другой пары не даёт режим владельца
    (tmp_path / "owner.key").write_text(L.owner_key_text(Ed25519PrivateKey.generate()))
    assert L.find_owner() is None


def test_clock_rollback_detected(keys, tmp_path):
    key = L.issue(keys, "Часы", days=30)
    L.activate(key)
    L.SEEN_FILE.write_text(str(int(__import__("time").time() // 86400) + 5))
    with pytest.raises(L.LicenseError, match="часы"):
        L.current()


def test_cli_gate(keys, monkeypatch, root):
    from drop_pulse.main import main
    monkeypatch.setenv("HLD_LICENSE", "1")
    site = str(root / "sites" / "casebattle.yaml")
    assert main(["odds", "--site", site]) == 3            # без ключа — нельзя
    assert main(["hwid"]) == 0                             # ID компьютера — можно
    assert main(["keygen", "--name", "x", "--any"]) == 3   # без owner.key ключи не выдаются
    (L.owner_paths()[0]).write_text(L.owner_key_text(keys))
    assert main(["keygen", "--name", "x", "--any"]) == 0
    assert main(["odds", "--site", site]) == 1             # владелец проходит; данных нет — код 1
