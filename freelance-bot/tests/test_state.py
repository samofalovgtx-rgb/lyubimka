"""State: one JSON document, encrypted with a key derived from the bot token."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from cryptography.fernet import InvalidToken

from freelance_bot.state import (
    MAX_SENT, State, decrypt_state, derive_key, encrypt_state, load_state, parse_iso, queue_sort_key,
    save_state,
)

from conftest import OWNER, TOKEN, make_job

OTHER_TOKEN = "987654321:" + "ZyXwVuTsRq" * 4


def test_round_trip_keeps_everything(tmp_path, now):
    path = tmp_path / "data" / "state.enc"
    state = State(None, now)
    state.owner_chat_id = OWNER
    state.mark_seen(make_job(1, now), now)
    state.data["earnings"].append({"ts": now.isoformat(), "amount": 500.0, "currency": "UAH", "note": "лендинг"})
    state.settings_overrides["paused"] = True
    save_state(path, TOKEN, state)

    loaded = load_state(path, TOKEN, now)
    assert loaded.origin == "loaded" and loaded.owner_chat_id == OWNER
    assert loaded.is_seen(make_job(1, now)) and not loaded.is_seen(make_job(2, now))
    assert loaded.data["earnings"][0]["note"] == "лендинг" and loaded.settings_overrides == {"paused": True}
    assert not (tmp_path / "data" / "state.enc.tmp").exists()


def test_only_ciphertext_reaches_the_disk(tmp_path, now):
    path = tmp_path / "state.enc"
    state = State(None, now)
    state.owner_chat_id = 5550001234
    state.sent["1"] = {"title": "Секретный заказ для Ивана", "url": "https://example.com/jobs/1", "ts": 1}
    state.data["earnings"].append({"amount": 98765.0, "currency": "UAH"})
    save_state(path, TOKEN, state)
    blob = path.read_bytes()
    for secret in ("5550001234", "Секретный", "example.com", "98765", TOKEN, "owner_chat_id", "earnings"):
        assert secret.encode("utf-8") not in blob
    assert blob.startswith(b"gAAAA")                                   # a Fernet token, nothing else
    assert json.dumps(decrypt_state(blob, TOKEN))                      # and it opens with the right token


def test_key_depends_on_the_token():
    assert derive_key(TOKEN) != derive_key(OTHER_TOKEN) and len(derive_key(TOKEN)) == 44
    blob = encrypt_state({"a": 1}, TOKEN)
    assert decrypt_state(blob, TOKEN) == {"a": 1}
    with pytest.raises(InvalidToken):
        decrypt_state(blob, OTHER_TOKEN)


def test_wrong_token_starts_fresh_and_keeps_the_old_file(tmp_path, now):
    path = tmp_path / "state.enc"
    state = State(None, now)
    state.owner_chat_id = OWNER
    save_state(path, TOKEN, state)

    fresh = load_state(path, OTHER_TOKEN, now)
    assert fresh.origin == "undecryptable" and fresh.owner_chat_id is None and fresh.bootstrapped is False
    assert not path.exists() and (tmp_path / "state.enc.unreadable").exists()
    save_state(path, OTHER_TOKEN, fresh)                               # the bot simply carries on
    assert load_state(path, OTHER_TOKEN, now).origin == "loaded"


@pytest.mark.parametrize("content", [b"", b"not a state file", b"gAAAAABthisisnotvalid", b"\x00\x01\x02" * 50])
def test_damaged_file_starts_fresh(tmp_path, now, content):
    path = tmp_path / "state.enc"
    path.write_bytes(content)
    state = load_state(path, TOKEN, now)
    assert state.origin in ("undecryptable", "corrupt") and state.data["queue"] == []


def test_valid_encryption_of_garbage_is_corrupt(tmp_path, now):
    from cryptography.fernet import Fernet

    path = tmp_path / "state.enc"
    path.write_bytes(Fernet(derive_key(TOKEN)).encrypt(b"this is not zlib"))
    assert load_state(path, TOKEN, now).origin == "corrupt"


def test_missing_file_is_simply_fresh(tmp_path, now):
    state = load_state(tmp_path / "nothing" / "state.enc", TOKEN, now)
    assert state.origin == "fresh" and state.data["created_at"] == now.isoformat()


def test_wrong_field_types_fall_back_to_defaults(now):
    state = State({"queue": "oops", "seen": [], "owner_chat_id": "12", "sent": {"a": {"ts": 1}}, "extra": 1}, now)
    assert state.queue == [] and state.data["seen"] == {} and state.owner_chat_id is None
    assert state.sent == {"a": {"ts": 1}} and "extra" not in state.data
    assert State({"owner_chat_id": True}, now).owner_chat_id is None


def test_duplicates_are_caught_by_id_and_by_content(now):
    state = State(None, now)
    job = make_job(1, now, source="freelancehunt", source_id="77")
    assert not state.is_seen(job)
    state.mark_seen(job, now)
    assert state.is_seen(job)
    same_elsewhere = make_job(1, now, source="freelance_ua", source_id="abc")   # same text, other site
    assert state.is_seen(same_elsewhere)
    renumbered = make_job(1, now, source="x", source_id="1",
                          title=job.title + " 2", description=job.description.replace("Small", "Small 3"))
    assert state.is_seen(renumbered)                                            # digits do not matter
    assert not state.is_seen(make_job(2, now))
    vague = make_job(3, now, title="Нужен сайт", description="")
    assert vague.fingerprint() is None                                          # too generic to compare
    state.mark_seen(vague, now)
    assert not state.is_seen(make_job(4, now, title="Нужен сайт", description="", source_id="other"))


def test_short_ids_are_unique_and_small(now):
    state = State(None, now)
    ids = [state.new_sid() for _ in range(2000)]
    assert len(set(ids)) == 2000 and ids[0] == "1" and ids[35] == "10" and max(map(len, ids)) <= 3


def test_weekly_counters(now):
    state = State(None, now)
    local = now
    state.bump("sent", local, 3)
    state.bump("applied", local)
    state.bump("applied", local, -5)                                   # never below zero
    assert state.week_key(local) == "2026-W52"
    assert state.week_stats("2026-W52") == {"fetched": 0, "new": 0, "matched": 0, "sent": 3, "saved": 0,
                                            "applied": 0, "dismissed": 0}
    assert state.week_stats("2020-W01")["sent"] == 0


def test_prune_forgets_old_things_but_keeps_saved_jobs(now):
    state = State(None, now)
    old, recent = now - timedelta(days=30), now - timedelta(days=2)
    state.mark_seen(make_job(1, now), old)
    state.mark_seen(make_job(2, now), recent)
    state.data["queue"] = [
        {"job": {}, "score": {"score": 60}, "queued_at": int((now - timedelta(hours=80)).timestamp())},
        {"job": {}, "score": {"score": 70}, "queued_at": int((now - timedelta(hours=5)).timestamp())},
        {"job": {}, "score": {"score": 90}, "queued_at": int((now - timedelta(hours=6)).timestamp())},
        "garbage",
    ]
    long_ago = int((now - timedelta(days=60)).timestamp())
    state.sent.update({
        "old": {"status": "new", "ts": long_ago, "draft": "text"},
        "kept": {"status": "saved", "ts": long_ago, "draft": "text"},
        "mid": {"status": "applied", "ts": int((now - timedelta(days=20)).timestamp()), "draft": "text"},
        "new": {"status": "new", "ts": int(now.timestamp()), "draft": "text"},
        "bad": "not a record",
    })
    state.prune(now, seen_ttl_days=21, queue_ttl_hours=72, queue_max=200)

    assert not state.is_seen(make_job(1, now)) and state.is_seen(make_job(2, now))
    assert [q["score"]["score"] for q in state.queue] == [90, 70]
    assert set(state.sent) == {"kept", "mid", "new"}
    assert state.sent["kept"]["draft"] == "" and state.sent["mid"]["draft"] == "" and state.sent["new"]["draft"] == "text"


def test_prune_caps_the_sizes(now):
    state = State(None, now)
    stamp = int(now.timestamp())
    state.data["sent"] = {str(i): {"status": "new", "ts": stamp - i} for i in range(MAX_SENT + 50)}
    state.data["queue"] = [{"job": {}, "score": {"score": i % 100}, "queued_at": stamp} for i in range(300)]
    state.data["stats"] = {f"2020-W{i:02d}": {"sent": 1} for i in range(1, 53)} | {f"2021-W{i:02d}": {"sent": 1} for i in range(1, 30)}
    state.prune(now, 21, 72, 200)
    assert len(state.sent) == MAX_SENT and "0" in state.sent and str(MAX_SENT + 49) not in state.sent
    assert len(state.queue) == 200 and state.queue[0]["score"]["score"] == 99
    assert len(state.data["stats"]) == 60 and "2020-W01" not in state.data["stats"]


def test_queue_order_is_best_score_then_freshest():
    entries = [
        {"score": {"score": 70}, "queued_at": 100}, {"score": {"score": 90}, "queued_at": 50},
        {"score": {"score": 70}, "queued_at": 200}, {"score": {}, "queued_at": 300},
    ]
    ordered = sorted(entries, key=queue_sort_key)
    assert [(e["score"].get("score"), e["queued_at"]) for e in ordered] == [(90, 50), (70, 200), (70, 100), (None, 300)]


def test_parse_iso():
    assert parse_iso("2026-12-22T10:00:00+00:00").year == 2026
    assert parse_iso("2026-12-22T10:00:00").tzinfo is not None
    assert parse_iso("") is None and parse_iso(None) is None and parse_iso("soon") is None and parse_iso(5) is None
