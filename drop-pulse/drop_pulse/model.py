"""Единое событие ленты и сырое сообщение источника."""
from __future__ import annotations

from dataclasses import dataclass

KINDS = ("case", "upgrade", "battle", "contract", "other")


@dataclass(frozen=True, slots=True)
class Drop:
    """Одно событие ленты. Ники и ID игроков сюда не попадают по построению."""

    ts: float            # unix-время события, секунды
    source: str          # имя сайта из sites/<site>.yaml
    kind: str            # case | upgrade | battle | contract | other
    case: str | None     # кейс (или режим) события
    item: str            # предмет
    price: float | None  # цена предмета в валюте сайта
    rarity: str | None = None
    uid: str | None = None  # хэш ID дропа для дедупликации (не ID игрока)


@dataclass(frozen=True, slots=True)
class RawMessage:
    """Сырое сообщение от адаптера: время получения и текст кадра."""

    t: float
    data: str
