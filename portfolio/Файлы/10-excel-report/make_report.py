"""Перетворює «брудну» вигрузку замовлень (CSV) на охайний звіт Excel.

Що робить скрипт:
  * прибирає порожні рядки й дублікати замовлень;
  * розпізнає дати в різних форматах (2026-07-29, 29.07.2026, 29/07/26);
  * перетворює суми на числа («1 499 грн», «₴358», «179,00»);
  * зводить назви товарів і статуси до одного вигляду;
  * будує лист зі зведенням на формулах (виручка, середній чек, по місяцях,
    категоріях і товарах) та двома діаграмами;
  * записує на окремий лист, що саме було виправлено, і рядки, які не вдалося прочитати.

Запуск:
  python make_report.py orders_raw.csv report.xlsx
  python make_report.py orders_raw.csv report.xlsx --theme light   (білий аркуш для друку)
"""
import argparse
import csv
import re
import sys
from collections import Counter
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.dimensions import ColumnDimension
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y")
STATUS_MAP = {"виконано": "Виконано", "completed": "Виконано", "скасовано": "Скасовано", "повернення": "Повернення"}
MONTHS_UK = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",
             "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]

FONT = "Arial"
LAST_COLUMN = 16384
THEMES = {
    "dark": {  # за замовчуванням: темний аркуш, фон зафарбовано на всіх стовпцях
        "bg": "0F141C", "ink": "E6EBF2", "title": "FFFFFF", "muted": "93A0B4",
        "head": ("16352A", "5BD38E"), "line": "263042", "stripe": "141B26", "bar": "3DD68C",
    },
    "light": {  # білий аркуш для друку
        "bg": None, "ink": None, "title": "1F2A44", "muted": "5A6577",
        "head": ("1F2A44", "FFFFFF"), "line": "C9D3DF", "stripe": None, "bar": "2F5D8C",
    },
}
T = dict(THEMES["dark"])


def font(**kw):
    kw.setdefault("color", T["ink"])
    return Font(name=FONT, **kw)


def solid(color):
    return PatternFill("solid", fgColor=color) if color else PatternFill()


def paint_sheet(ws):
    """Темна тема: фон на кожній клітинці й на всіх стовпцях, щоб довкола таблиць не було білого."""
    if not T["bg"]:
        return
    ws.sheet_view.showGridLines = False
    for row in ws.iter_rows():
        for c in row:
            if c.fill.fill_type is None:
                c.fill = solid(T["bg"])
    last = ws.max_column
    for i in range(1, last + 1):
        ws.column_dimensions[get_column_letter(i)].fill = solid(T["bg"])
    rest = get_column_letter(last + 1)
    ws.column_dimensions[rest] = ColumnDimension(ws, index=rest, min=last + 1, max=LAST_COLUMN, width=9)
    ws.column_dimensions[rest].fill = solid(T["bg"])


def chart_text(color, size=900, bold=False):
    cp = CharacterProperties(sz=size, b=bold, solidFill=color)
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])


def parse_date(text):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_money(text):
    cleaned = re.sub(r"[^\d,.\-]", "", text.replace("\u00a0", " "))
    if not cleaned:
        return None
    cleaned = cleaned.replace(",", ".")
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return None


def canonical_names(raw_names):
    """Для кожної назви без урахування регістру обирає найчастіший «нормальний» запис."""
    variants = {}
    for name in raw_names:
        clean = " ".join(name.split())
        variants.setdefault(clean.lower(), Counter())[clean] += 1
    result = {}
    for key, counter in variants.items():
        normal = [v for v, _ in counter.most_common() if not (v.isupper() or v.islower())]
        result[key] = normal[0] if normal else key[:1].upper() + key[1:]
    return result


def read_orders(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)
        rows = [r for r in reader]
    return header, rows


def clean(rows):
    issues = []
    stats = Counter()
    names = canonical_names(r[2] for r in rows if len(r) > 2 and r[2].strip())
    seen = set()
    orders = []
    for line_no, r in enumerate(rows, start=2):
        if not any(cell.strip() for cell in r):
            stats["empty"] += 1
            continue
        oid, d, product, category, qty, total, city, status = (c.strip() for c in r[:8])
        key = (oid, d, product.lower(), qty, total)
        if key in seen:
            stats["duplicates"] += 1
            continue
        seen.add(key)

        when = parse_date(d)
        amount = parse_money(total)
        if when is None:
            issues.append((line_no, int(oid) if oid.isdigit() else oid, f"Не вдалося прочитати дату «{d}»"))
            continue
        if amount is None:
            issues.append((line_no, int(oid) if oid.isdigit() else oid, f"Не вдалося прочитати суму «{total}»"))
            continue

        name = names[" ".join(product.split()).lower()]
        if name != product:
            stats["names"] += 1
        st = STATUS_MAP.get(status.lower(), status.capitalize())
        if st != status:
            stats["statuses"] += 1
        if d != when.isoformat():
            stats["dates"] += 1
        if total != str(int(amount)):
            stats["sums"] += 1
        orders.append([int(oid), when, name, category, int(qty), amount, city, st])
    orders.sort(key=lambda o: (o[1], o[0]))
    return orders, issues, stats


def style_header(cells):
    for c in cells:
        c.font = font(bold=True, color=T["head"][1])
        c.fill = solid(T["head"][0])
        c.alignment = Alignment(vertical="center", wrap_text=True)


def write_report(orders, issues, stats, path):
    wb = Workbook()

    # Лист 1: охайна таблиця замовлень
    ws = wb.active
    ws.title = "Замовлення"
    head = ["ID замовлення", "Дата", "Товар", "Категорія", "Кількість", "Сума, грн", "Місто", "Статус"]
    ws.append(head)
    for o in orders:
        ws.append(o)
    n = len(orders) + 1
    for row in ws.iter_rows(min_row=2, max_row=n):
        for c in row:
            c.font = font()
        row[1].number_format = "DD.MM.YYYY"
        row[5].number_format = "#,##0.00"
    style_header(ws[1])
    table = Table(displayName="Orders", ref=f"A1:H{n}")
    if T["bg"]:
        table.tableStyleInfo = TableStyleInfo(name="TableStyleDark1", showRowStripes=False)
        for row in ws.iter_rows(min_row=3, max_row=n):  # смуги через рядок
            if row[0].row % 2:
                for c in row:
                    c.fill = solid(T["stripe"])
    else:
        table.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(table)
    ws.freeze_panes = "A2"
    for col, width in zip("ABCDEFGH", (15, 12, 26, 14, 11, 13, 12, 13)):
        ws.column_dimensions[col].width = width

    rng = lambda col: f"'Замовлення'!${col}$2:${col}${n}"
    DATE, PROD, CAT, QTY, SUM, STATUS, ID = rng("B"), rng("C"), rng("D"), rng("E"), rng("F"), rng("H"), rng("A")

    # Лист 2: зведення на формулах, щоб воно перераховувалося при зміні даних
    s = wb.create_sheet("Зведення")
    s.sheet_view.showGridLines = False
    s.column_dimensions["A"].width = 32
    for col in "BCDE":
        s.column_dimensions[col].width = 16
    s["A1"] = "Звіт про продажі"
    s["A1"].font = font(size=18, bold=True, color=T["title"])
    first, last = orders[0][1], orders[-1][1]
    s["A2"] = f"Період: {first:%d.%m.%Y} – {last:%d.%m.%Y}. Виручка рахується лише за виконаними замовленнями."
    s["A2"].font = font(color=T["muted"])

    kpis = [
        ("Виручка, грн", f'=SUMIFS({SUM},{STATUS},"Виконано")', "#,##0"),
        ("Виконаних замовлень", f'=COUNTIFS({STATUS},"Виконано")', "#,##0"),
        ("Середній чек, грн", "=IFERROR(B4/B5,0)", "#,##0"),
        ("Частка скасувань і повернень", f'=IFERROR((COUNTIFS({STATUS},"Скасовано")+COUNTIFS({STATUS},"Повернення"))/COUNTA({ID}),0)', "0.0%"),
    ]
    for i, (label, formula, fmt) in enumerate(kpis, start=4):
        s[f"A{i}"] = label
        s[f"B{i}"] = formula
        s[f"A{i}"].font = font(color=T["muted"])
        s[f"B{i}"].font = font(size=14, bold=True, color=T["title"])
        s[f"B{i}"].number_format = fmt

    def block(top, title, headers):
        s.cell(row=top, column=1, value=title).font = font(size=13, bold=True, color=T["title"])
        for j, h in enumerate(headers, start=1):
            s.cell(row=top + 1, column=j, value=h)
        style_header([s.cell(row=top + 1, column=j) for j in range(1, len(headers) + 1)])
        return top + 2

    def body_style(r, fmts):
        for j, fmt in enumerate(fmts, start=1):
            c = s.cell(row=r, column=j)
            c.font = font()
            c.border = Border(bottom=Side(style="thin", color=T["line"]))
            if fmt:
                c.number_format = fmt

    # По місяцях
    months = sorted({date(o[1].year, o[1].month, 1) for o in orders})
    r = block(10, "По місяцях", ["Місяць", "Виручка, грн", "Замовлень", "Середній чек, грн"])
    month_top = r
    for m in months:
        nxt = date(m.year + m.month // 12, m.month % 12 + 1, 1)
        period = (f'{DATE},">="&DATE({m.year},{m.month},1),'
                  f'{DATE},"<"&DATE({nxt.year},{nxt.month},1)')
        s[f"A{r}"] = f"{MONTHS_UK[m.month - 1]} {m.year}"
        s[f"B{r}"] = f'=SUMIFS({SUM},{STATUS},"Виконано",{period})'
        s[f"C{r}"] = f'=COUNTIFS({STATUS},"Виконано",{period})'
        s[f"D{r}"] = f"=IFERROR(B{r}/C{r},0)"
        body_style(r, [None, "#,##0", "#,##0", "#,##0"])
        r += 1
    month_bottom = r - 1
    s[f"A{r}"] = "Разом"
    s[f"B{r}"] = f"=SUM(B{month_top}:B{month_bottom})"
    s[f"C{r}"] = f"=SUM(C{month_top}:C{month_bottom})"
    s[f"D{r}"] = f"=IFERROR(B{r}/C{r},0)"
    body_style(r, [None, "#,##0", "#,##0", "#,##0"])
    for j in range(1, 5):
        s.cell(row=r, column=j).font = font(bold=True)

    # По категоріях (відсортовано за виручкою в Python, значення рахують формули)
    rev = Counter()
    for o in orders:
        if o[7] == "Виконано":
            rev[o[3]] += o[5]
    r = block(month_bottom + 4, "По категоріях", ["Категорія", "Виручка, грн", "Частка"])
    cat_top = r
    for cat, _ in rev.most_common():
        s[f"A{r}"] = cat
        s[f"B{r}"] = f'=SUMIFS({SUM},{STATUS},"Виконано",{CAT},A{r})'
        s[f"C{r}"] = f"=IFERROR(B{r}/$B$4,0)"
        body_style(r, [None, "#,##0", "0.0%"])
        r += 1
    cat_bottom = r - 1

    # Топ товарів
    prod_rev = Counter()
    for o in orders:
        if o[7] == "Виконано":
            prod_rev[o[2]] += o[5]
    r = block(cat_bottom + 3, "Топ-5 товарів", ["Товар", "Виручка, грн", "Продано, шт"])
    for prod, _ in prod_rev.most_common(5):
        s[f"A{r}"] = prod
        s[f"B{r}"] = f'=SUMIFS({SUM},{STATUS},"Виконано",{PROD},A{r})'
        s[f"C{r}"] = f'=SUMIFS({QTY},{STATUS},"Виконано",{PROD},A{r})'
        body_style(r, [None, "#,##0", "#,##0"])
        r += 1

    # Діаграми
    def bar(title, cats_ref, data_ref, anchor, horizontal=False):
        ch = BarChart()
        ch.type = "bar" if horizontal else "col"
        ch.title = title
        ch.style = 2
        ch.add_data(data_ref, titles_from_data=True)
        ch.set_categories(cats_ref)
        ch.legend = None
        ch.height, ch.width = 7.5, 15
        ch.roundedCorners = False
        ch.title.overlay = False
        ch.x_axis.delete = False
        ch.y_axis.delete = False
        ch.y_axis.majorGridlines = None
        ch.y_axis.numFmt = "#,##0"
        ch.series[0].graphicalProperties.solidFill = T["bar"]
        ch.series[0].graphicalProperties.line.solidFill = T["bar"]
        if T["bg"]:  # темна діаграма: фон, осі й підписи в кольорах теми
            ch.graphical_properties = GraphicalProperties(solidFill=T["bg"])
            ch.graphical_properties.line.solidFill = T["line"]
            ch.plot_area.graphicalProperties = GraphicalProperties(solidFill=T["bg"])
            ch.plot_area.graphicalProperties.line.noFill = True
            para = ch.title.tx.rich.p[0]
            para.pPr = ParagraphProperties(defRPr=CharacterProperties(sz=1200, b=True, solidFill=T["title"]))
            for run in para.r:
                run.rPr = CharacterProperties(sz=1200, b=True, solidFill=T["title"])
            for axis in (ch.x_axis, ch.y_axis):
                axis.txPr = chart_text(T["muted"])
                axis.graphicalProperties = GraphicalProperties()
                axis.graphicalProperties.line.solidFill = T["line"]
        ch.gapWidth = 60
        if horizontal:
            ch.x_axis.scaling.orientation = "maxMin"  # найбільша категорія зверху
        s.add_chart(ch, anchor)

    bar("Виручка по місяцях, грн",
        Reference(s, min_col=1, min_row=month_top, max_row=month_bottom),
        Reference(s, min_col=2, min_row=month_top - 1, max_row=month_bottom), "F3")
    bar("Виручка по категоріях, грн",
        Reference(s, min_col=1, min_row=cat_top, max_row=cat_bottom),
        Reference(s, min_col=2, min_row=cat_top - 1, max_row=cat_bottom), "F20", horizontal=True)

    # Лист 3: що виправлено
    q = wb.create_sheet("Що виправлено")
    q.sheet_view.showGridLines = False
    q.column_dimensions["A"].width = 46
    q.column_dimensions["B"].width = 14
    q.column_dimensions["C"].width = 44
    q["A1"] = "Що змінено у вихідних даних"
    q["A1"].font = font(size=14, bold=True, color=T["title"])
    summary = [
        ("Порожніх рядків прибрано", stats["empty"]),
        ("Дублікатів замовлень прибрано", stats["duplicates"]),
        ("Дат переведено в один формат", stats["dates"]),
        ("Сум перетворено на числа", stats["sums"]),
        ("Назв товарів виправлено (регістр, пробіли)", stats["names"]),
        ("Статусів зведено до одного вигляду", stats["statuses"]),
        ("Замовлень у звіті", len(orders)),
    ]
    for i, (label, value) in enumerate(summary, start=3):
        q[f"A{i}"] = label
        q[f"B{i}"] = value
        q[f"A{i}"].font = font()
        q[f"B{i}"].font = font(bold=True)
    top = len(summary) + 5
    q[f"A{top - 1}"] = "Рядки, які не вдалося прочитати (не увійшли у звіт)"
    q[f"A{top - 1}"].font = font(size=12, bold=True, color=T["title"])
    for j, h in enumerate(["Рядок у CSV", "ID замовлення", "Причина"], start=1):
        q.cell(row=top, column=j, value=h)
    style_header([q.cell(row=top, column=j) for j in range(1, 4)])
    for k, (line_no, oid, reason) in enumerate(issues, start=top + 1):
        for j, v in enumerate((line_no, oid, reason), start=1):
            q.cell(row=k, column=j, value=v).font = font()

    # Друк і PDF: зведення на одній сторінці альбомом
    s.page_setup.orientation = "landscape"
    s.sheet_properties.pageSetUpPr.fitToPage = True
    s.page_setup.fitToWidth = 1
    s.page_setup.fitToHeight = 1

    for sheet in (ws, s, q):
        paint_sheet(sheet)

    wb.move_sheet("Зведення", offset=-1)
    wb.active = 0
    wb.save(path)


def main():
    ap = argparse.ArgumentParser(description="Звіт Excel з «брудної» вигрузки замовлень (CSV).")
    ap.add_argument("source", help="вхідний CSV")
    ap.add_argument("out", help="куди зберегти звіт .xlsx")
    ap.add_argument("--theme", choices=list(THEMES), default="dark",
                    help="dark (за замовчуванням) або light: білий аркуш для друку")
    args = ap.parse_args()
    T.clear()
    T.update(THEMES[args.theme])
    _, rows = read_orders(args.source)
    orders, issues, stats = clean(rows)
    write_report(orders, issues, stats, args.out)
    print(f"Готово. Замовлень у звіті: {len(orders)}. Дублікатів прибрано: {stats['duplicates']}. "
          f"Не вдалося прочитати рядків: {len(issues)}. Звіт: {args.out}")


if __name__ == "__main__":
    main()
