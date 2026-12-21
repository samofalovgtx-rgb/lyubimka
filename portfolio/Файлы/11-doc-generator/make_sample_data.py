"""Створює демо-файл clients.xlsx для generate.py.

Усі компанії, люди, коди та рахунки тут вигадані. IBAN навмисно складається з нулів:
контрольна сума такого номера неправильна, тому заплатити на нього неможливо.

    python make_sample_data.py            # -> clients.xlsx поруч зі скриптом
"""

import sys
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

DEMO_NOTE = "ДЕМО-ДАНІ: продавець, клієнти, коди та IBAN вигадані. Оплата за цими реквізитами неможлива."

SELLER = [
    ("Назва", "ФОП Левченко Ірина Олегівна"),
    ("РНОКПП", "0000000000"),
    ("IBAN", "UA00 0000 0000 0000 0000 0000 0000 0"),
    ("Банк", "АТ «Демо Банк»"),
    ("Адреса", "м. Київ, вул. Вигадана, 1, кв. 10"),
    ("Телефон", "+380 00 000 00 00"),
    ("Email", "invoice@levchenko-web.example"),
    ("Податковий статус", "Платник єдиного податку 3 групи, не платник ПДВ"),
    ("Підпис (ініціали)", "І. О. Левченко"),
]

CLIENTS = [
    # ID, покупець, код, адреса, email, договір, дата рахунку, днів на оплату
    ("C01", "ТОВ «Теплий Бублик»", "00000001", "м. Київ, вул. Вигадана, 12", "office@teplyi-bublyk.example", "№ 12/26 від 02.11.2026", date(2026, 12, 1), 5),
    ("C02", "ТОВ «Квіткова майстерня Півонія»", "00000002", "м. Львів, вул. Вигадана, 7", "hello@pivonia.example", "№ 14/26 від 10.11.2026", date(2026, 12, 2), 7),
    ("C03", "ПП «Сонячний Гвинт»", "00000003", "м. Дніпро, просп. Вигаданий, 40", "service@sonyachnyi-gvynt.example", "№ 15/26 від 12.11.2026", date(2026, 12, 3), 5),
    ("C04", "ТОВ «Студія Тиша»", "00000004", "м. Одеса, вул. Вигадана, 3", "studio@tysha.example", "№ 16/26 від 16.11.2026", date(2026, 12, 4), 10),
    ("C05", "ТОВ «Сова на полиці»", "00000005", "м. Харків, вул. Вигадана, 21", "books@sova.example", "№ 17/26 від 18.11.2026", date(2026, 12, 8), 5),
    ("C06", "ТОВ «Ветклініка Лапа»", "00000006", "м. Вінниця, вул. Вигадана, 9", "admin@lapa-vet.example", "№ 18/26 від 20.11.2026", date(2026, 12, 9), 7),
    ("C07", "ТОВ «Ранкова Чашка»", "00000007", "м. Полтава, вул. Вигадана, 15", "cafe@rankova-chashka.example", "№ 19/26 від 24.11.2026", date(2026, 12, 10), 5),
    ("C08", "ТОВ «Блиск 24»", "00000008", "м. Житомир, вул. Вигадана, 88", "info@blysk24.example", "№ 20/26 від 27.11.2026", date(2026, 12, 15), 10),
]

ITEMS = [
    # ID клієнта, послуга, од., кількість, ціна
    ("C01", "Розробка лендингу", "посл.", 1, 18000.00),
    ("C01", "Налаштування Google Analytics", "посл.", 1, 2500.00),
    ("C01", "Технічна підтримка сайту", "міс.", 3, 280.35),
    ("C02", "Наповнення каталогу товарів", "шт.", 120, 25.50),
    ("C02", "Обробка фото товарів", "шт.", 40, 35.00),
    ("C03", "Розробка сайту-візитки", "посл.", 1, 9500.00),
    ("C03", "Реєстрація домену на 1 рік", "шт.", 1, 450.00),
    ("C03", "Хостинг на 1 рік", "шт.", 1, 1990.00),
    ("C04", "Банери для соцмереж", "шт.", 6, 300.00),
    ("C04", "Консультація з просування", "год", 2.5, 800.00),
    ("C05", "Підключення онлайн-оплати", "посл.", 1, 6200.00),
    ("C05", "Технічна підтримка сайту", "міс.", 1, 1500.00),
    ("C06", "Форма онлайн-запису на прийом", "посл.", 1, 4800.00),
    ("C06", "Telegram-бот для нагадувань", "посл.", 1, 7300.00),
    ("C06", "Навчання адміністраторів", "год", 1.5, 600.00),
    ("C07", "Електронне меню з QR-кодом", "посл.", 1, 2200.00),
    ("C07", "Макет друкованого меню", "шт.", 1, 650.00),
    ("C07", "Обробка фото страв", "шт.", 15, 120.00),
    ("C08", "Технічна підтримка сайту", "міс.", 2, 1500.00),
    ("C08", "Правки на сайті", "год", 3, 450.00),
    ("C08", "SEO-аудит сайту", "посл.", 1, 1999.99),
]

HEAD_FILL = PatternFill("solid", fgColor="1F3B57")
HEAD_FONT = Font(name="Calibri", bold=True, color="FFFFFF")
NOTE_FONT = Font(name="Calibri", italic=True, color="B03A2E")
THIN = Side(style="thin", color="C9D1D9")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def table(ws, headers, rows, widths, formats=None, total_formula=None):
    """Рядок 1: примітка «демо», рядок 3: заголовки, з рядка 4: дані."""
    ws["A1"] = DEMO_NOTE
    ws["A1"].font = NOTE_FONT
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=3, column=c, value=h)
        cell.fill, cell.font, cell.border = HEAD_FILL, HEAD_FONT, BOX
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[3].height = 32
    for r, row in enumerate(rows, 4):
        for c, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.border = BOX
            if formats and formats.get(c):
                cell.number_format = formats[c]
        if total_formula:
            col, fmt, formula = total_formula
            cell = ws.cell(row=r, column=col, value=formula.format(r=r))
            cell.number_format, cell.border = fmt, BOX
            cell.font = Font(name="Calibri", color="5E6E7A")
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    ws.freeze_panes = "A4"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def main(out: Path):
    wb = Workbook()

    ws = wb.active
    ws.title = "Клієнти"
    table(ws, ["ID", "Покупець", "ЄДРПОУ / РНОКПП", "Адреса", "Email", "Договір", "Дата рахунку", "Днів на оплату"],
          CLIENTS, [6, 34, 15, 32, 32, 24, 13, 10], formats={3: "@", 7: "DD.MM.YYYY", 8: "0"})

    ws = wb.create_sheet("Позиції")
    table(ws, ["ID клієнта", "Послуга / товар", "Од.", "Кількість", "Ціна, грн", "Сума, грн (довідково)"],
          ITEMS, [11, 38, 8, 12, 13, 15], formats={5: "#,##0.00"},
          total_formula=(6, "#,##0.00", "=D{r}*E{r}"))
    dv = DataValidation(type="list", formula1="=Клієнти!$A$4:$A$100", allow_blank=False,
                        error="Такого ID немає на аркуші «Клієнти»", showErrorMessage=True)
    ws.add_data_validation(dv)
    dv.add(f"A4:A{3 + len(ITEMS) + 50}")

    ws = wb.create_sheet("Продавець")
    table(ws, ["Поле", "Значення"], SELLER, [22, 60], formats={2: "@"})

    wb.save(out)
    print(f"Збережено {out} (клієнтів: {len(CLIENTS)}, позицій: {len(ITEMS)})")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("clients.xlsx"))
