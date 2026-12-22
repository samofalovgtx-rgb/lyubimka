"""Справжні обробники aiogram з імітацією Telegram (див. fake_telegram.py)."""

import asyncio
from datetime import timedelta

import pytest

from barbershop import texts
from barbershop.keyboards import CancelCb, DayCb, NavCb, ServiceCb, TimeCb
from barbershop.reminders import send_due_reminders
from conftest import TUESDAY, at
from fake_telegram import FakeTelegram

MONDAY = TUESDAY - timedelta(days=1)
USER = 555
ADMIN = 999


@pytest.fixture
def tg(db):
    return FakeTelegram(db=db, now=at(MONDAY, "11:20"), admin_id=ADMIN)


def run(coro):
    return asyncio.run(coro)


async def book_combo_with_andrii(tg, time_label="13:30"):
    await tg.send(USER, "/start")
    await tg.press(USER, texts.BTN_BOOK)
    await tg.press(USER, "Стрижка + борода · 650 грн · 75 хв")
    await tg.press(USER, "Андрій — класичні стрижки й фейди")
    await tg.press(USER, "Завтра, 22.12")
    await tg.press(USER, time_label)
    await tg.press(USER, texts.BTN_CONFIRM)


def test_start_shows_main_menu(tg):
    run(tg.send(USER, "/start"))
    reply = tg.last_bot_message(USER)
    assert reply.text == texts.GREETING
    assert reply.buttons() == ["Записатися", "Мої записи", "Ціни й адреса"]


def test_full_booking_flow_saves_booking_and_notifies_admin(tg, db):
    run(book_combo_with_andrii(tg))

    saved = db.user_upcoming(USER, tg.config.now())
    assert len(saved) == 1
    b = saved[0]
    assert (b.service_code, b.master_code, b.start) == ("combo", "andrii", at(TUESDAY, "13:30"))
    assert b.end == at(TUESDAY, "14:45")

    final = tg.last_bot_message(USER)
    assert "Готово, ви записані!" in final.text
    assert final.buttons() == ["Мої записи", "Головне меню"]

    # пройдені кроки «заморожені»: вибір позначено, кнопки неактивні
    locked = [m for m in tg.chat(USER) if any(t.startswith(texts.CHOSEN_MARK) for t in m.buttons())]
    assert len(locked) == 4

    admin_msgs = tg.chat(ADMIN)
    assert len(admin_msgs) == 1 and "Новий запис" in admin_msgs[0].text


def test_back_button_returns_to_previous_step(tg):
    run(tg.send(USER, "/start"))
    run(tg.press(USER, texts.BTN_BOOK))
    run(tg.press(USER, "Чоловіча стрижка · 450 грн · 45 хв"))
    run(tg.press(USER, "Олег — борода й короткі стрижки"))
    day_step = tg.last_bot_message(USER)
    assert "Крок 3 з 4" in day_step.text

    run(tg.press(USER, texts.BTN_BACK))
    same = tg.last_bot_message(USER)
    assert same.id == day_step.id  # те саме повідомлення змінилося на попередній крок
    assert "Крок 2 з 4" in same.text and "Майстер:" not in same.text

    run(tg.press(USER, "Марта — дитячі стрижки"))
    assert "Майстер: Марта" in tg.last_bot_message(USER).text


def test_cancel_during_flow_saves_nothing(tg, db):
    run(tg.send(USER, "/start"))
    run(tg.press(USER, texts.BTN_BOOK))
    run(tg.press(USER, "Дитяча стрижка · 350 грн · 30 хв"))
    run(tg.press(USER, texts.BTN_CANCEL_FLOW))
    assert tg.last_bot_message(USER).text == texts.FLOW_CANCELLED
    assert db.user_upcoming(USER, tg.config.now()) == []


def test_sunday_button_shows_alert(tg):
    run(tg.send(USER, "/start"))
    run(tg.press(USER, texts.BTN_BOOK))
    run(tg.press(USER, "Оформлення бороди · 300 грн · 30 хв"))
    run(tg.press(USER, "Андрій — класичні стрижки й фейди"))
    run(tg.press(USER, "Нд 27.12 · вихідний"))
    assert tg.alerts[-1].text == texts.SUNDAY_CLOSED
    assert "Крок 3 з 4" in tg.last_bot_message(USER).text  # залишились на кроці дати


def test_slot_taken_while_confirming(tg, db):
    async def scenario():
        await tg.send(USER, "/start")
        await tg.press(USER, texts.BTN_BOOK)
        await tg.press(USER, "Стрижка + борода · 650 грн · 75 хв")
        await tg.press(USER, "Андрій — класичні стрижки й фейди")
        await tg.press(USER, "Завтра, 22.12")
        await tg.press(USER, "13:30")
        # поки людина думала, цей час зайняли через іншого клієнта
        db.create_booking(user_id=777, user_name="Інший", service_code="haircut",
                          master_code="andrii", start=at(TUESDAY, "13:30"), now=tg.config.now())
        await tg.press(USER, texts.BTN_CONFIRM)

    run(scenario())
    assert tg.alerts[-1].text == texts.SLOT_TAKEN
    step = tg.last_bot_message(USER)
    assert "Крок 4 з 4" in step.text
    assert "13:30" not in step.buttons()
    assert len(db.user_upcoming(USER, tg.config.now())) == 0


def test_confirm_is_rejected_when_the_time_has_passed(tg, db):
    async def scenario():
        await tg.send(USER, "/start")
        await tg.press(USER, texts.BTN_BOOK)
        await tg.press(USER, "Чоловіча стрижка · 450 грн · 45 хв")
        await tg.press(USER, "Олег — борода й короткі стрижки")
        await tg.press(USER, "Сьогодні, 21.12")
        await tg.press(USER, "12:00")
        # екран підтвердження лишився відкритим, людина повернулася о 11:45
        tg.config.set_now(at(MONDAY, "11:45"))
        await tg.press(USER, texts.BTN_CONFIRM)

    run(scenario())
    assert tg.alerts[-1].text == texts.SLOT_TOO_LATE
    step = tg.last_bot_message(USER)
    assert "Крок 4 з 4" in step.text
    assert "12:00" not in step.buttons() and "12:30" in step.buttons()
    assert db.bookings_on_day(MONDAY) == []


def test_double_press_on_confirm_creates_one_booking(tg, db):
    async def scenario():
        await tg.send(USER, "/start")
        await tg.press(USER, texts.BTN_BOOK)
        await tg.press(USER, "Стрижка + борода · 650 грн · 75 хв")
        await tg.press(USER, "Андрій — класичні стрижки й фейди")
        await tg.press(USER, "Завтра, 22.12")
        await tg.press(USER, "13:30")
        screen = tg.last_bot_message(USER)
        confirm = NavCb(action="confirm").pack()
        await asyncio.gather(tg.callback(USER, confirm, screen), tg.callback(USER, confirm, screen))

    run(scenario())
    assert len(db.user_upcoming(USER, tg.config.now())) == 1
    assert "Готово, ви записані!" in tg.last_bot_message(USER).text
    assert texts.SLOT_TAKEN not in [a.text for a in tg.alerts]
    assert len(tg.chat(ADMIN)) == 1


def test_forged_day_and_time_are_not_accepted(tg, db):
    async def scenario():
        await tg.send(USER, "/start")
        await tg.press(USER, texts.BTN_BOOK)
        await tg.press(USER, "Оформлення бороди · 300 грн · 30 хв")
        await tg.press(USER, "Марта — дитячі стрижки")
        for day in ("2030-01-07", "2026-12-19", "не дата"):  # через три роки, позавчора, сміття
            await tg.callback(USER, DayCb(day=day).pack())
            assert tg.alerts[-1].text == texts.DAY_FULL
            assert "Крок 3 з 4" in tg.last_bot_message(USER).text
        await tg.press(USER, "Завтра, 22.12")
        for hhmm in ("1015", "2330", "25xx"):  # поза сіткою, після закриття, сміття
            await tg.callback(USER, TimeCb(hhmm=hhmm).pack())
            assert "Крок 4 з 4" in tg.last_bot_message(USER).text

    run(scenario())
    assert db.user_upcoming(USER, tg.config.now()) == []


def test_repeated_press_on_passed_step_gives_quiet_hint(tg):
    run(tg.send(USER, "/start"))
    run(tg.press(USER, texts.BTN_BOOK))
    service_step = tg.last_bot_message(USER)
    run(tg.press(USER, "Дитяча стрижка · 350 грн · 30 хв"))
    # запізніле друге натискання: бот уже на кроці «майстер»
    run(tg.callback(USER, ServiceCb(code="kids").pack(), service_step))
    assert (tg.alerts[-1].text, tg.alerts[-1].show_alert) == (texts.STEP_DONE, False)
    assert len([m for m in tg.chat(USER) if "Крок 2 з 4" in m.text]) == 1


def test_my_bookings_and_cancel(tg, db):
    run(book_combo_with_andrii(tg))
    run(tg.press(USER, texts.BTN_MY))
    listing = tg.last_bot_message(USER)
    assert "Ваші записи" in listing.text
    run(tg.press(USER, "Скасувати: Вт 22.12, 13:30"))
    run(tg.press(USER, texts.BTN_CANCEL_YES))
    assert tg.last_bot_message(USER).text == texts.CANCELLED
    assert db.user_upcoming(USER, tg.config.now()) == []
    assert "Скасовано запис" in tg.chat(ADMIN)[-1].text


def test_nobody_can_cancel_someone_elses_booking(tg, db):
    run(book_combo_with_andrii(tg))
    booking = db.user_upcoming(USER, tg.config.now())[0]
    stranger = 777
    run(tg.send(stranger, "/start"))
    # сторонній користувач надсилає дані кнопки «Так, скасувати» з номером чужого запису
    run(tg.callback(stranger, CancelCb(booking_id=booking.id, step="yes").pack()))
    assert tg.alerts[-1].text == texts.CANCEL_NOT_FOUND
    assert db.get(booking.id).status == "active"
    assert len(tg.chat(ADMIN)) == 1  # адміну пішло лише сповіщення про новий запис


def test_reminder_arrives_and_can_cancel(tg, db):
    run(book_combo_with_andrii(tg))
    tg.config.set_now(at(TUESDAY, "11:30"))
    assert run(send_due_reminders(tg.bot, db, tg.config.now())) == 1
    reminder = tg.last_bot_message(USER)
    assert "Сьогодні о 13:30" in reminder.text
    run(tg.press(USER, texts.BTN_CANCEL_BOOKING))
    run(tg.press(USER, texts.BTN_CANCEL_NO))  # передумали скасовувати
    assert "Ваші записи" in tg.last_bot_message(USER).text
    assert len(db.user_upcoming(USER, tg.config.now())) == 1


def test_today_command_only_for_admin(tg, db):
    run(book_combo_with_andrii(tg))
    tg.config.set_now(at(TUESDAY, "09:00"))
    run(tg.send(USER, "/today"))
    assert tg.last_bot_message(USER).text == texts.ADMIN_ONLY
    run(tg.send(ADMIN, "/today"))
    report = tg.last_bot_message(ADMIN).text
    assert "13:30–14:45 · Андрій · Стрижка + борода" in report
    assert "Усього: 1, на суму 650\u00a0грн" in report


def test_id_command_shows_user_id(tg):
    run(tg.send(USER, "/id"))
    assert f"<code>{USER}</code>" in tg.last_bot_message(USER).text


def test_old_buttons_do_not_break_anything(tg):
    run(book_combo_with_andrii(tg))
    service_step = next(m for m in tg.chat(USER) if "Крок 1 з 4" in m.text)
    run(tg.press(USER, "✅ Стрижка + борода · 650 грн · 75 хв", message=service_step))
    assert tg.alerts[-1].text == texts.STEP_DONE
