"""Довідник барбершопу: послуги, майстри, графік роботи.

Барбершоп «Гострий кут» вигаданий, це демо-проєкт.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class Service:
    code: str
    title: str
    price: int  # грн
    duration: int  # хвилини


@dataclass(frozen=True)
class Master:
    code: str
    name: str
    about: str


SHOP_NAME = "Гострий кут"
SHOP_ADDRESS = "вул. Прикладна, 12"
# Рядок під привітанням у /start. Для справжнього клієнта залиште порожнім: DEMO_NOTE = ""
DEMO_NOTE = "Це демо-бот для портфоліо: барбершоп вигаданий, записи не справжні."

SERVICES: dict[str, Service] = {
    s.code: s
    for s in (
        Service("haircut", "Чоловіча стрижка", 450, 45),
        Service("combo", "Стрижка + борода", 650, 75),
        Service("beard", "Оформлення бороди", 300, 30),
        Service("kids", "Дитяча стрижка", 350, 30),
    )
}

MASTERS: dict[str, Master] = {
    m.code: m
    for m in (
        Master("andrii", "Андрій", "класичні стрижки й фейди"),
        Master("oleh", "Олег", "борода й короткі стрижки"),
        Master("marta", "Марта", "дитячі стрижки"),
    )
}

# Графік: номер дня тижня (0 = понеділок) -> (відкриття, закриття).
# Неділі (6) тут немає, отже це вихідний.
WORKING_HOURS: dict[int, tuple[time, time]] = {
    0: (time(10, 0), time(20, 0)),
    1: (time(10, 0), time(20, 0)),
    2: (time(10, 0), time(20, 0)),
    3: (time(10, 0), time(20, 0)),
    4: (time(10, 0), time(20, 0)),
    5: (time(10, 0), time(18, 0)),
}

SLOT_STEP_MINUTES = 30  # крок, з яким пропонуємо час початку
MIN_LEAD_MINUTES = 30  # не можна записатися менш ніж за 30 хв до початку
DAYS_AHEAD = 7  # скільки днів показувати для вибору дати
REMIND_BEFORE_MINUTES = 120  # нагадування за 2 години
