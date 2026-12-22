"""Робота із SQLite: створення, конфлікти, скасування, вибірки."""

import threading
from datetime import timedelta

import pytest

from barbershop.booking import free_slots
from barbershop.db import Database, SlotTakenError
from conftest import TUESDAY, at

NOW = at(TUESDAY - timedelta(days=1), "18:00")


def book(db, start, *, user_id=100, master="andrii", service="haircut", now=NOW):
    return db.create_booking(
        user_id=user_id,
        user_name="Клієнт",
        service_code=service,
        master_code=master,
        start=start,
        now=now,
    )


def andrii_slots(db, duration=45):
    busy = db.busy_intervals("andrii", TUESDAY)
    return [s.strftime("%H:%M") for s in free_slots(TUESDAY, duration, busy, NOW)]


def test_booking_takes_the_slot_and_cancel_frees_it(db):
    assert "14:30" in andrii_slots(db)
    booking = book(db, at(TUESDAY, "14:30"))
    assert booking.end == at(TUESDAY, "15:15")  # чоловіча стрижка триває 45 хв
    assert "14:30" not in andrii_slots(db)
    assert "14:00" not in andrii_slots(db)  # 14:00–14:45 теж перетинається

    cancelled = db.cancel_booking(booking.id, user_id=100)
    assert cancelled is not None and cancelled.status == "cancelled"
    assert "14:30" in andrii_slots(db)
    assert "14:00" in andrii_slots(db)


def test_overlapping_booking_is_rejected(db):
    book(db, at(TUESDAY, "14:30"))
    with pytest.raises(SlotTakenError):
        book(db, at(TUESDAY, "14:00"), user_id=200)  # 14:00–14:45 налазить на 14:30
    with pytest.raises(SlotTakenError):
        book(db, at(TUESDAY, "14:30"), user_id=200)


def test_parallel_requests_for_one_slot_give_one_booking(db):
    # Вісім потоків одночасно записуються до Андрія на 14:30, кожен зі своїм з'єднанням із базою.
    results = []
    barrier = threading.Barrier(8)

    def worker(user_id):
        barrier.wait()
        try:
            book(db, at(TUESDAY, "14:30"), user_id=user_id)
            results.append("ok")
        except SlotTakenError:
            results.append("taken")

    threads = [threading.Thread(target=worker, args=(100 + i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok"] + ["taken"] * 7
    assert len(db.busy_intervals("andrii", TUESDAY)) == 1


def test_other_master_can_take_the_same_time(db):
    book(db, at(TUESDAY, "14:30"), master="andrii")
    other = book(db, at(TUESDAY, "14:30"), master="oleh", user_id=200)
    assert other.master_code == "oleh"


def test_back_to_back_bookings_are_allowed(db):
    book(db, at(TUESDAY, "14:30"))  # до 15:15
    nxt = book(db, at(TUESDAY, "15:15"), service="beard", user_id=200)
    assert nxt.start == at(TUESDAY, "15:15")


def test_user_cannot_cancel_someone_elses_booking(db):
    booking = book(db, at(TUESDAY, "14:30"), user_id=100)
    assert db.cancel_booking(booking.id, user_id=999) is None
    assert db.get(booking.id).status == "active"


def test_cancel_twice_returns_none(db):
    booking = book(db, at(TUESDAY, "14:30"))
    assert db.cancel_booking(booking.id) is not None
    assert db.cancel_booking(booking.id) is None


def test_user_upcoming_lists_only_future_active_bookings(db):
    b1 = book(db, at(TUESDAY, "16:00"))
    b2 = book(db, at(TUESDAY, "11:00"))
    b3 = book(db, at(TUESDAY, "12:00"), master="oleh")
    db.cancel_booking(b3.id)
    book(db, at(TUESDAY, "13:00"), user_id=200)  # чужий запис

    now = at(TUESDAY, "11:30")  # запис о 11:00 вже минув
    assert [b.id for b in db.user_upcoming(100, now)] == [b1.id]
    assert [b.id for b in db.user_upcoming(100, NOW)] == [b2.id, b1.id]


def test_bookings_on_day_for_admin(db):
    book(db, at(TUESDAY, "16:00"))
    book(db, at(TUESDAY, "10:00"), master="marta", user_id=200)
    book(db, at(TUESDAY + timedelta(days=1), "10:00"))
    cancelled = book(db, at(TUESDAY, "12:00"), master="oleh")
    db.cancel_booking(cancelled.id)

    today = db.bookings_on_day(TUESDAY)
    assert [b.start.strftime("%H:%M") for b in today] == ["10:00", "16:00"]


def test_due_reminders_and_mark_reminded(db):
    soon = book(db, at(TUESDAY, "14:30"))
    book(db, at(TUESDAY, "18:00"), master="oleh")
    now = at(TUESDAY, "12:35")

    assert [b.id for b in db.due_reminders(now)] == [soon.id]
    db.mark_reminded(soon.id)
    assert db.due_reminders(now) == []


def test_init_creates_missing_folder(tmp_path):
    database = Database(str(tmp_path / "data" / "bookings.db"))  # наприклад, DB_PATH=data/bookings.db
    database.init()
    assert book(database, at(TUESDAY, "14:30")).id == 1
