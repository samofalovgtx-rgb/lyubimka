"""Кроки запису й клавіатури: перевіряємо, що бачить користувач (без мережі)."""

from datetime import timedelta

from barbershop import catalog, flow, keyboards, texts
from barbershop.keyboards import DayCb, NoopCb, ServiceCb
from conftest import TUESDAY, at

MONDAY_MORNING = at(TUESDAY - timedelta(days=1), "11:20")


def buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_day_step_marks_sunday_as_closed(db):
    data = {"service": "combo", "master": "andrii"}
    _, markup = flow.render("day", data, db, MONDAY_MORNING)
    sunday = next(b for b in buttons(markup) if b.text.startswith("Нд"))
    assert sunday.text == "Нд 27.12 · вихідний"
    assert sunday.callback_data == NoopCb(reason="sunday").pack()
    tuesday = next(b for b in buttons(markup) if b.text.startswith("Завтра"))
    assert tuesday.callback_data == DayCb(day=TUESDAY.isoformat()).pack()


def test_day_without_free_time_is_not_clickable(db):
    data = {"service": "combo", "master": "andrii"}
    late_evening = at(TUESDAY, "19:00")  # сьогодні 75-хвилинна послуга вже не вміститься
    _, markup = flow.render("day", data, db, late_evening)
    today = buttons(markup)[0]
    assert today.text == "Сьогодні, 22.12 · немає часу"
    assert today.callback_data == NoopCb(reason="full").pack()


def test_time_step_shows_only_free_slots(db):
    db.create_booking(
        user_id=1, user_name="", service_code="haircut", master_code="andrii",
        start=at(TUESDAY, "10:00"), now=MONDAY_MORNING,
    )
    data = {"service": "haircut", "master": "andrii", "day": TUESDAY.isoformat()}
    text, markup = flow.render("time", data, db, MONDAY_MORNING)
    labels = [b.text for b in buttons(markup)]
    assert "10:00" not in labels
    assert "10:30" not in labels  # 10:30–11:15 перетинається з 10:00–10:45
    assert labels[0] == "11:00"
    assert texts.BTN_BACK in labels and texts.BTN_CANCEL_FLOW in labels
    assert "Крок 4 з 4" in text


def test_lock_marks_choice_and_disables_buttons():
    markup = keyboards.services()
    chosen = ServiceCb(code="combo").pack()
    locked = keyboards.lock(markup, chosen)
    labels = [b.text for b in buttons(locked)]
    assert texts.CHOSEN_MARK + texts.service_line(catalog.SERVICES["combo"]) in labels
    assert texts.BTN_CANCEL_FLOW not in labels  # ряд навігації прибрано
    assert {b.callback_data for b in buttons(locked)} == {NoopCb(reason="done").pack()}


def test_previous_choices_are_dropped_when_going_back(db):
    # Повернулися з кроку «дата» на «майстер»: обраний раніше майстер не має показуватися.
    assert flow.keys_before("master") == ["service"]
    text, _ = flow.render("master", {"service": "combo"}, db, MONDAY_MORNING)
    assert "Майстер:" not in text
