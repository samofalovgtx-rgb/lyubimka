"""Сума прописом українською: гривні та копійки.

    >>> amount_in_words("21341.05")
    'Двадцять одна тисяча триста сорок одна гривня 05 копійок'
    >>> amount_in_words(2, kopecks_in_words=True)
    'Дві гривні нуль копійок'

Гривня, копійка й тисяча мають жіночий рід (одна, дві), мільйон і мільярд чоловічий (один, два).
Форма іменника залежить від останніх двох цифр: 1, 21, 101 -> гривня; 2-4, 22-24 -> гривні;
0, 5-20, 25-30, 111-114 -> гривень.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

APOS = "\u2019"  # апостроф у «п’ять», «дев’ять»

UNITS_M = ["", "один", "два", "три", "чотири", f"п{APOS}ять", "шість", "сім", "вісім", f"дев{APOS}ять"]
UNITS_F = ["", "одна", "дві", "три", "чотири", f"п{APOS}ять", "шість", "сім", "вісім", f"дев{APOS}ять"]
TEENS = [
    "десять", "одинадцять", "дванадцять", "тринадцять", "чотирнадцять",
    f"п{APOS}ятнадцять", "шістнадцять", "сімнадцять", "вісімнадцять", f"дев{APOS}ятнадцять",
]
TENS = ["", "", "двадцять", "тридцять", "сорок", f"п{APOS}ятдесят", "шістдесят", "сімдесят", "вісімдесят", f"дев{APOS}яносто"]
HUNDREDS = ["", "сто", "двісті", "триста", "чотириста", f"п{APOS}ятсот", "шістсот", "сімсот", "вісімсот", f"дев{APOS}ятсот"]

# (рід, форми для 1 / 2-4 / 5+)
HRYVNIA = ("f", ("гривня", "гривні", "гривень"))
KOPECK = ("f", ("копійка", "копійки", "копійок"))
SCALES = [  # від найбільшого до найменшого
    (10**9, "m", ("мільярд", "мільярди", "мільярдів")),
    (10**6, "m", ("мільйон", "мільйони", "мільйонів")),
    (10**3, "f", ("тисяча", "тисячі", "тисяч")),
]


def plural(n: int, forms: tuple) -> str:
    """Форма іменника для числа n: (одна гривня, дві гривні, п’ять гривень)."""
    n = abs(n) % 100
    if 11 <= n <= 14:
        return forms[2]
    last = n % 10
    if last == 1:
        return forms[0]
    if 2 <= last <= 4:
        return forms[1]
    return forms[2]


def _triad(n: int, gender: str) -> list:
    """Слова для числа 1..999."""
    words = []
    h, rest = divmod(n, 100)
    if h:
        words.append(HUNDREDS[h])
    if 10 <= rest <= 19:
        words.append(TEENS[rest - 10])
    else:
        t, u = divmod(rest, 10)
        if t:
            words.append(TENS[t])
        if u:
            words.append((UNITS_F if gender == "f" else UNITS_M)[u])
    return words


def number_in_words(n: int, gender: str = "m") -> str:
    """Ціле число словами: number_in_words(21, "f") -> 'двадцять одна'."""
    if n < 0:
        raise ValueError("Від’ємні числа не підтримуються")
    if n == 0:
        return "нуль"
    if n >= 10**12:
        raise ValueError("Число завелике (максимум 999 999 999 999)")
    words = []
    for size, g, forms in SCALES:
        chunk, n = divmod(n, size)
        if chunk:
            words += _triad(chunk, g)
            words.append(plural(chunk, forms))
    if n:
        words += _triad(n, gender)
    return " ".join(words)


def to_money(value) -> Decimal:
    """Число, рядок («1 234,50») або Decimal -> Decimal з двома знаками після коми."""
    if isinstance(value, float):
        value = repr(value)
    if isinstance(value, str):
        value = value.replace("\u00A0", "").replace(" ", "").replace(",", ".")
    try:
        d = Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"Не вдалося прочитати суму: {value!r}") from None
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def amount_in_words(value, kopecks_in_words: bool = False) -> str:
    """Сума прописом для рахунку.

    За замовчуванням копійки цифрами, як прийнято в бухгалтерських документах:
    «Сто одна гривня 05 копійок». З kopecks_in_words=True: «Сто одна гривня п’ять копійок».
    """
    d = to_money(value)
    if d < 0:
        raise ValueError("Сума не може бути від’ємною")
    hryvnias = int(d)
    kopecks = int((d - hryvnias) * 100)
    text = f"{number_in_words(hryvnias, HRYVNIA[0])} {plural(hryvnias, HRYVNIA[1])}"
    kop_number = number_in_words(kopecks, KOPECK[0]) if kopecks_in_words else f"{kopecks:02d}"
    text += f" {kop_number} {plural(kopecks, KOPECK[1])}"
    return text[0].upper() + text[1:]


if __name__ == "__main__":
    import sys

    for arg in sys.argv[1:] or ["21341.05"]:
        print(f"{arg}: {amount_in_words(arg)}")
