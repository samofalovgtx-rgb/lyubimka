"""Тести суми прописом. Запуск: python -m unittest -v  (або pytest)."""

import unittest
from decimal import Decimal

from amount_words import amount_in_words, number_in_words, plural, to_money

A = "\u2019"


class HryvniaTest(unittest.TestCase):
    CASES = [
        ("0", "Нуль гривень 00 копійок"),
        ("1", "Одна гривня 00 копійок"),
        ("2", "Дві гривні 00 копійок"),
        ("4", "Чотири гривні 00 копійок"),
        ("5", f"П{A}ять гривень 00 копійок"),
        ("10", "Десять гривень 00 копійок"),
        ("11", "Одинадцять гривень 00 копійок"),
        ("12", "Дванадцять гривень 00 копійок"),
        ("14", "Чотирнадцять гривень 00 копійок"),
        ("19", f"Дев{A}ятнадцять гривень 00 копійок"),
        ("20", "Двадцять гривень 00 копійок"),
        ("21", "Двадцять одна гривня 00 копійок"),
        ("22", "Двадцять дві гривні 00 копійок"),
        ("25", f"Двадцять п{A}ять гривень 00 копійок"),
        ("40", "Сорок гривень 00 копійок"),
        ("90", f"Дев{A}яносто гривень 00 копійок"),
        ("100", "Сто гривень 00 копійок"),
        ("101", "Сто одна гривня 00 копійок"),
        ("111", "Сто одинадцять гривень 00 копійок"),
        ("112", "Сто дванадцять гривень 00 копійок"),
        ("200", "Двісті гривень 00 копійок"),
        ("999", f"Дев{A}ятсот дев{A}яносто дев{A}ять гривень 00 копійок"),
        ("1000", "Одна тисяча гривень 00 копійок"),
        ("1001", "Одна тисяча одна гривня 00 копійок"),
        ("2000", "Дві тисячі гривень 00 копійок"),
        ("4000", "Чотири тисячі гривень 00 копійок"),
        ("5000", f"П{A}ять тисяч гривень 00 копійок"),
        ("11000", "Одинадцять тисяч гривень 00 копійок"),
        ("12000", "Дванадцять тисяч гривень 00 копійок"),
        ("21000", "Двадцять одна тисяча гривень 00 копійок"),
        ("22000", "Двадцять дві тисячі гривень 00 копійок"),
        ("100000", "Сто тисяч гривень 00 копійок"),
        ("111000", "Сто одинадцять тисяч гривень 00 копійок"),
        ("21341.05", "Двадцять одна тисяча триста сорок одна гривня 05 копійок"),
        ("1000000", "Один мільйон гривень 00 копійок"),
        ("2000000", "Два мільйони гривень 00 копійок"),
        ("2000001", "Два мільйони одна гривня 00 копійок"),
        ("5000000", f"П{A}ять мільйонів гривень 00 копійок"),
        ("1234567.89", f"Один мільйон двісті тридцять чотири тисячі п{A}ятсот шістдесят сім гривень 89 копійок"),
        ("1000000000", "Один мільярд гривень 00 копійок"),
        ("2001002003", "Два мільярди один мільйон дві тисячі три гривні 00 копійок"),
    ]

    def test_hryvnias(self):
        for value, expected in self.CASES:
            with self.subTest(value=value):
                self.assertEqual(amount_in_words(value), expected)


class KopeckTest(unittest.TestCase):
    def test_kopeck_digits_and_forms(self):
        self.assertEqual(amount_in_words("0.01"), "Нуль гривень 01 копійка")
        self.assertEqual(amount_in_words("0.02"), "Нуль гривень 02 копійки")
        self.assertEqual(amount_in_words("0.05"), "Нуль гривень 05 копійок")
        self.assertEqual(amount_in_words("1.11"), "Одна гривня 11 копійок")
        self.assertEqual(amount_in_words("1.21"), "Одна гривня 21 копійка")
        self.assertEqual(amount_in_words("3.50"), "Три гривні 50 копійок")
        self.assertEqual(amount_in_words("2.99"), f"Дві гривні 99 копійок")

    def test_kopecks_in_words(self):
        self.assertEqual(amount_in_words("1.01", kopecks_in_words=True), "Одна гривня одна копійка")
        self.assertEqual(amount_in_words("2.02", kopecks_in_words=True), "Дві гривні дві копійки")
        self.assertEqual(amount_in_words("5.05", kopecks_in_words=True), f"П{A}ять гривень п{A}ять копійок")
        self.assertEqual(amount_in_words("11.11", kopecks_in_words=True), "Одинадцять гривень одинадцять копійок")
        self.assertEqual(amount_in_words("21.21", kopecks_in_words=True), "Двадцять одна гривня двадцять одна копійка")
        self.assertEqual(amount_in_words("21341.05", kopecks_in_words=True),
                         f"Двадцять одна тисяча триста сорок одна гривня п{A}ять копійок")
        self.assertEqual(amount_in_words("7", kopecks_in_words=True), "Сім гривень нуль копійок")


class InputTest(unittest.TestCase):
    def test_input_formats(self):
        self.assertEqual(to_money("21 341,05"), Decimal("21341.05"))
        self.assertEqual(to_money("21\u00A0341,05"), Decimal("21341.05"))
        self.assertEqual(to_money(21341.05), Decimal("21341.05"))
        self.assertEqual(to_money(Decimal("10")), Decimal("10.00"))
        self.assertEqual(to_money(15), Decimal("15.00"))

    def test_rounding_half_up(self):
        self.assertEqual(to_money("2.005"), Decimal("2.01"))
        self.assertEqual(to_money(0.125), Decimal("0.13"))
        # 0.995 округлюється до 1.00, і копійки не повинні стати «100»
        self.assertEqual(amount_in_words("0.995"), "Одна гривня 00 копійок")
        self.assertEqual(amount_in_words("999.999"), "Одна тисяча гривень 00 копійок")

    def test_errors(self):
        with self.assertRaises(ValueError):
            amount_in_words("-1")
        with self.assertRaises(ValueError):
            amount_in_words("abc")
        with self.assertRaises(ValueError):
            number_in_words(10**12)


class HelpersTest(unittest.TestCase):
    def test_plural(self):
        forms = ("гривня", "гривні", "гривень")
        expected = {0: 2, 1: 0, 2: 1, 3: 1, 4: 1, 5: 2, 10: 2, 11: 2, 12: 2, 13: 2, 14: 2, 15: 2,
                    21: 0, 22: 1, 24: 1, 25: 2, 101: 0, 111: 2, 112: 2, 121: 0, 1011: 2, 1021: 0}
        for n, idx in expected.items():
            with self.subTest(n=n):
                self.assertEqual(plural(n, forms), forms[idx])

    def test_gender(self):
        self.assertEqual(number_in_words(1, "m"), "один")
        self.assertEqual(number_in_words(1, "f"), "одна")
        self.assertEqual(number_in_words(2, "m"), "два")
        self.assertEqual(number_in_words(2, "f"), "дві")
        self.assertEqual(number_in_words(1002, "m"), "одна тисяча два")


if __name__ == "__main__":
    unittest.main()
