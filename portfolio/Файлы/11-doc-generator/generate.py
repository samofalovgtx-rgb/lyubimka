"""Пакетне створення рахунків на оплату з таблиці Excel.

    python generate.py clients.xlsx --out out/

Що робить:
  1. читає з clients.xlsx аркуші «Продавець», «Клієнти» і «Позиції»;
  2. для кожного клієнта створює «Рахунок на оплату» у DOCX (python-docx);
  3. конвертує всі DOCX у PDF через LibreOffice (якщо його знайдено);
  4. записує out/registry.xlsx — реєстр усіх рахунків із сумами та формулою підсумку.

Сума прописом рахується в amount_words.py (тести: test_amount_words.py).
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from amount_words import amount_in_words, plural, to_money

MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня",
          "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"]
NAVY = "1F3B57"
GREY = "5E6E7A"
LIGHT = "EEF2F6"
LINE = "C9D1D9"
DEMO_FOOTER = ("Демонстраційний документ для портфоліо. Продавець, покупець і реквізити вигадані, "
               "оплата за ними неможлива.")


class DataError(Exception):
    pass


@dataclass
class Item:
    name: str
    unit: str
    qty: Decimal
    price: Decimal

    @property
    def total(self) -> Decimal:
        return (self.qty * self.price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Client:
    cid: str
    name: str
    code: str
    address: str
    email: str
    contract: str
    inv_date: date
    pay_days: int
    items: list = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((i.total for i in self.items), Decimal("0.00"))

    @property
    def due(self) -> date:
        return self.inv_date + timedelta(days=self.pay_days)


# ---------------------------------------------------------------- читання Excel

def read_table(ws, required):
    """Знаходить рядок заголовків (у перших 10 рядках) і повертає [(номер рядка, {заголовок: значення})]."""
    for r in range(1, 11):
        heads = {str(c.value).strip(): c.column for c in ws[r] if c.value is not None}
        if all(h in heads for h in required):
            break
    else:
        raise DataError(f"Аркуш «{ws.title}»: не знайдено заголовків {', '.join(required)}")
    rows = []
    for row in ws.iter_rows(min_row=r + 1):
        values = {h: row[col - 1].value if col - 1 < len(row) else None for h, col in heads.items()}
        if all(v is None or str(v).strip() == "" for v in values.values()):
            continue
        rows.append((row[0].row, values))
    return rows


def as_text(v) -> str:
    return "" if v is None else str(v).strip()


def as_date(v, where) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(as_text(v), "%d.%m.%Y").date()
    except ValueError:
        raise DataError(f"{where}: дата «{v}» не в форматі ДД.ММ.РРРР") from None


def as_number(v, where) -> Decimal:
    try:
        d = Decimal(repr(v)) if isinstance(v, float) else Decimal(as_text(v).replace("\u00A0", "").replace(" ", "").replace(",", "."))
    except Exception:
        raise DataError(f"{where}: «{v}» не є числом") from None
    if d <= 0:
        raise DataError(f"{where}: число має бути більшим за нуль, а не {v}")
    return d


def load(path: Path):
    wb = load_workbook(path, data_only=True)
    for name in ("Продавець", "Клієнти", "Позиції"):
        if name not in wb.sheetnames:
            raise DataError(f"У файлі немає аркуша «{name}»")

    seller = {as_text(v["Поле"]): as_text(v["Значення"]) for _, v in read_table(wb["Продавець"], ["Поле", "Значення"])}
    for key in ("Назва", "IBAN", "Банк"):
        if not seller.get(key):
            raise DataError(f"Аркуш «Продавець»: не заповнено поле «{key}»")

    clients = OrderedDict()
    errors = []
    bad_ids = set()  # клієнти з помилкою: їхні позиції не перевіряємо, щоб не дублювати повідомлення
    for r, v in read_table(wb["Клієнти"], ["ID", "Покупець", "Дата рахунку"]):
        where = f"Клієнти, рядок {r}"
        cid = as_text(v["ID"])
        try:
            if not cid or not as_text(v["Покупець"]):
                raise DataError(f"{where}: порожній ID або назва покупця")
            if cid in clients:
                raise DataError(f"{where}: ID {cid} повторюється")
            days = v.get("Днів на оплату")
            clients[cid] = Client(
                cid=cid, name=as_text(v["Покупець"]), code=as_text(v.get("ЄДРПОУ / РНОКПП")),
                address=as_text(v.get("Адреса")), email=as_text(v.get("Email")), contract=as_text(v.get("Договір")),
                inv_date=as_date(v["Дата рахунку"], where), pay_days=int(days) if days not in (None, "") else 5,
            )
        except DataError as e:
            errors.append(str(e))
            bad_ids.add(cid)

    for r, v in read_table(wb["Позиції"], ["ID клієнта", "Послуга / товар", "Кількість", "Ціна, грн"]):
        where = f"Позиції, рядок {r}"
        try:
            cid = as_text(v["ID клієнта"])
            if cid in bad_ids:
                continue
            if cid not in clients:
                raise DataError(f"{where}: клієнта з ID «{cid}» немає на аркуші «Клієнти»")
            clients[cid].items.append(Item(
                name=as_text(v["Послуга / товар"]), unit=as_text(v.get("Од.")) or "шт.",
                qty=as_number(v["Кількість"], where), price=to_money(as_number(v["Ціна, грн"], where)),
            ))
        except DataError as e:
            errors.append(str(e))

    if errors:
        raise DataError("Помилки в даних:\n  - " + "\n  - ".join(errors))
    empty = [c.cid for c in clients.values() if not c.items]
    for cid in empty:
        print(f"Увага: у клієнта {cid} немає позицій, рахунок не створено", file=sys.stderr)
    return seller, [c for c in clients.values() if c.items]


# ---------------------------------------------------------------- форматування

def money(d: Decimal) -> str:
    """21341.05 -> «21 341,05» (з нерозривним пробілом)."""
    s = f"{d:,.2f}"
    return s.replace(",", "\u00A0").replace(".", ",")


def qty_text(d: Decimal) -> str:
    s = f"{d.normalize():f}"
    return s.replace(".", ",")


def date_words(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year} р."


def safe_name(text: str) -> str:
    text = re.sub(r"[«»\"'’<>:/\\|?*]", "", text)
    return re.sub(r"\s+", "_", text.strip())


# ---------------------------------------------------------------- DOCX-хелпери

def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def table_borders(table, color=LINE, size=4, inside=True):
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        on = inside or edge not in ("insideH", "insideV")
        el.set(qn("w:val"), "single" if on and size else "nil")
        if on and size:
            el.set(qn("w:sz"), str(size))
            el.set(qn("w:color"), color)
        borders.append(el)
    tbl_pr.append(borders)


def fixed_widths(table, widths_cm):
    table.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)
    for i, w in enumerate(widths_cm):
        table.columns[i].width = Cm(w)
        for cell in table.columns[i].cells:
            cell.width = Cm(w)


def keep_row(row, header=False):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit")
    tr_pr.append(el)
    if header:
        tr_pr.append(OxmlElement("w:tblHeader"))


def para_border_bottom(paragraph, color=NAVY, size=12):
    p_pr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", str(size)), ("space", "4"), ("color", color)):
        bottom.set(qn(f"w:{k}"), v)
    bdr.append(bottom)
    p_pr.append(bdr)


def write(cell_or_doc, text="", size=None, bold=False, color=None, align=None, italic=False,
          space_after=0, first=False):
    """Додає абзац (у клітинку або документ). first=True — використати перший порожній абзац клітинки."""
    p = cell_or_doc.paragraphs[0] if first else cell_or_doc.add_paragraph()
    p.paragraph_format.space_after = Pt(space_after)
    if align:
        p.alignment = align
    if text:
        add_run(p, text, size, bold, color, italic)
    return p


def add_run(p, text, size=None, bold=False, color=None, italic=False):
    run = p.add_run(text)
    run.bold, run.italic = bold, italic
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


def page_field(paragraph, code):
    """Поле Word (PAGE / NUMPAGES), яке рахується під час відкриття чи друку."""
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), code)
    run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    for tag, val in (("w:color", "9AA5AE"), ("w:sz", "15")):
        el = OxmlElement(tag)
        el.set(qn("w:val"), val)
        r_pr.append(el)
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(r_pr)
    run.append(text)
    fld.append(run)
    paragraph._p.append(fld)


# ---------------------------------------------------------------- рахунок

def build_invoice(seller: dict, c: Client, number: str, kopecks_in_words: bool) -> Document:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin, sec.right_margin = Cm(2), Cm(1.5)
    sec.top_margin, sec.bottom_margin = Cm(1.5), Cm(1.5)
    content_w = 17.5

    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(10)
    normal.element.rPr.rFonts.set(qn("w:cs"), "Arial")
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.1

    props = doc.core_properties
    props.title = f"Рахунок на оплату № {number}"
    props.author = props.last_modified_by = "doc-generator (демо)"
    props.comments = DEMO_FOOTER

    # шапка: продавець ліворуч, сума до сплати праворуч
    head = doc.add_table(rows=1, cols=2)
    fixed_widths(head, [11.0, 6.5])
    left, right = head.rows[0].cells
    write(left, seller["Назва"], 13, True, NAVY, first=True, space_after=3)
    for line in (seller.get("Податковий статус", ""), seller.get("Адреса", ""),
                 " · ".join(x for x in (seller.get("Телефон"), seller.get("Email")) if x)):
        if line:
            write(left, line, 8.5, color=GREY)
    shade(right, LIGHT)
    right.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    write(right, "До сплати", 8.5, color=GREY, align=WD_ALIGN_PARAGRAPH.RIGHT, first=True)
    write(right, f"{money(c.total)} грн", 16, True, NAVY, WD_ALIGN_PARAGRAPH.RIGHT)
    write(right, f"до {c.due:%d.%m.%Y}", 8.5, color=GREY, align=WD_ALIGN_PARAGRAPH.RIGHT)

    title = write(doc, f"Рахунок на оплату № {number} від {date_words(c.inv_date)}", 15, True, NAVY)
    title.paragraph_format.space_before = Pt(18)
    title.paragraph_format.space_after = Pt(10)
    para_border_bottom(title)

    # сторони
    parties = doc.add_table(rows=0, cols=2)
    rows = [
        ("Постачальник:", seller["Назва"], [
            f"РНОКПП {seller.get('РНОКПП', '')}",
            f"IBAN {seller['IBAN']}, {seller['Банк']}",
            seller.get("Адреса", ""),
            seller.get("Податковий статус", ""),
        ]),
        ("Покупець:", c.name, [
            f"ЄДРПОУ {c.code}" if c.code else "",
            c.address,
            c.email,
        ]),
    ]
    if c.contract:
        rows.append(("Підстава:", f"Договір {c.contract}", []))
    for label, name, lines in rows:
        cells = parties.add_row().cells
        write(cells[0], label, 9.5, color=GREY, first=True)
        write(cells[1], name, 10.5, True, first=True)
        for line in filter(None, lines):
            write(cells[1], line, 9.5)
        cells[1].paragraphs[-1].paragraph_format.space_after = Pt(7)
    fixed_widths(parties, [3.0, 14.5])

    write(doc, space_after=4)

    # позиції
    widths = [1.0, 8.2, 1.4, 1.8, 2.4, 2.7]
    heads = ["№", "Найменування послуги / товару", "Од.", "К-сть", "Ціна, грн", "Сума, грн"]
    items = doc.add_table(rows=1, cols=6)
    table_borders(items)
    for i, h in enumerate(heads):
        cell = items.rows[0].cells[i]
        shade(cell, NAVY)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        align = WD_ALIGN_PARAGRAPH.LEFT if i == 1 else WD_ALIGN_PARAGRAPH.CENTER if i in (0, 2) else WD_ALIGN_PARAGRAPH.RIGHT
        write(cell, h, 9, True, "FFFFFF", align, first=True)
    keep_row(items.rows[0], header=True)
    for n, it in enumerate(c.items, 1):
        row = items.add_row()
        keep_row(row)
        vals = [str(n), it.name, it.unit, qty_text(it.qty), money(it.price), money(it.total)]
        for i, v in enumerate(vals):
            align = WD_ALIGN_PARAGRAPH.LEFT if i == 1 else WD_ALIGN_PARAGRAPH.CENTER if i in (0, 2) else WD_ALIGN_PARAGRAPH.RIGHT
            cell = row.cells[i]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = write(cell, v, 9.5, align=align, first=True)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            if n % 2 == 0:
                shade(cell, "F7F9FB")
    fixed_widths(items, widths)

    # підсумки (порожній абзац між таблицями, інакше Word і LibreOffice зливають їх в одну)
    gap = write(doc)
    gap.paragraph_format.line_spacing = Pt(4)
    totals = doc.add_table(rows=0, cols=2)
    totals.alignment = WD_TABLE_ALIGNMENT.RIGHT
    for label, value, strong in (("Разом:", money(c.total), False), ("ПДВ:", "без ПДВ", False),
                                 ("Всього до сплати:", f"{money(c.total)} грн", True)):
        cells = totals.add_row().cells
        for cell, txt in zip(cells, (label, value)):
            p = write(cell, txt, 10.5 if strong else 9.5, strong, NAVY if strong else None, WD_ALIGN_PARAGRAPH.RIGHT, first=True)
            p.paragraph_format.space_before = Pt(3)
    fixed_widths(totals, [4.6, 3.5])

    n_items = len(c.items)
    p = write(doc, f"Всього {n_items} {plural(n_items, ('найменування', 'найменування', 'найменувань'))} на суму {money(c.total)} грн.", 9.5)
    p.paragraph_format.space_before = Pt(10)
    p = write(doc, amount_in_words(c.total, kopecks_in_words), 10.5, True, space_after=10)
    p.paragraph_format.space_before = Pt(2)

    p = write(doc, space_after=2)
    add_run(p, "Оплатити до: ", 9.5, color=GREY)
    add_run(p, date_words(c.due), 9.5, True)
    p = write(doc, space_after=2)
    add_run(p, "Призначення платежу: ", 9.5, color=GREY)
    add_run(p, f"оплата за рахунком № {number} від {c.inv_date:%d.%m.%Y}, без ПДВ", 9.5)

    # підпис
    sign = write(doc)
    sign.paragraph_format.space_before = Pt(40)
    sign.paragraph_format.tab_stops.add_tab_stop(Cm(4.5))
    sign.paragraph_format.tab_stops.add_tab_stop(Cm(10.5))
    add_run(sign, "Виписав(ла):", 10)
    add_run(sign, "\t____________________________\t")
    add_run(sign, seller.get("Підпис (ініціали)", ""), 10, True)
    cap = write(doc)
    cap.paragraph_format.tab_stops.add_tab_stop(Cm(7.0), WD_TAB_ALIGNMENT.CENTER)
    add_run(cap, "\t(підпис)", 8, color=GREY)

    doc.styles["Footer"].paragraph_format.tab_stops.clear_all()  # у шаблоні є свої табуляції на 8,25 і 16,5 см
    footer = sec.footer.paragraphs[0]
    footer.paragraph_format.tab_stops.add_tab_stop(Cm(content_w - 0.2), WD_TAB_ALIGNMENT.RIGHT)
    add_run(footer, DEMO_FOOTER, 7.5, color="9AA5AE", italic=True)
    add_run(footer, "\tСтор. ", 7.5, color="9AA5AE")
    page_field(footer, "PAGE")
    add_run(footer, " з ", 7.5, color="9AA5AE")
    page_field(footer, "NUMPAGES")
    return doc


# ---------------------------------------------------------------- PDF і реєстр

def find_soffice():
    for cand in (os.environ.get("SOFFICE"), shutil.which("soffice"), shutil.which("libreoffice"),
                 r"C:\Program Files\LibreOffice\program\soffice.exe",
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if cand and Path(cand).exists():
            return cand
    return None


def convert_to_pdf(docx_files, out_dir: Path):
    """Один виклик LibreOffice на всі файли; тимчасовий профіль, щоб не заважати відкритому LibreOffice."""
    soffice = find_soffice()
    if not soffice:
        print("LibreOffice не знайдено: PDF не створено. Вкажіть шлях у змінній SOFFICE або запустіть з --no-pdf.",
              file=sys.stderr)
        return False
    with tempfile.TemporaryDirectory(prefix="lo_profile_") as profile:
        cmd = [soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--norestore",
               "--convert-to", "pdf", "--outdir", str(out_dir)] + [str(f) for f in docx_files]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    missing = [f for f in docx_files if not f.with_suffix(".pdf").exists()]
    if res.returncode != 0 or missing:
        print(f"LibreOffice не зміг конвертувати: {', '.join(f.name for f in missing)}\n{res.stderr}", file=sys.stderr)
        return False
    return True


def write_registry(path: Path, records, with_pdf: bool):
    wb = Workbook()
    ws = wb.active
    ws.title = "Реєстр рахунків"
    heads = ["№ рахунку", "Дата", "Покупець", "ЄДРПОУ", "Позицій", "Сума, грн", "Оплатити до", "DOCX", "PDF"]
    thin = Side(style="thin", color=LINE)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    for i, h in enumerate(heads, 1):
        cell = ws.cell(row=1, column=i, value=h)
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(vertical="center")
        cell.border = box
    for r, (number, c, docx_name) in enumerate(records, 2):
        pdf_name = Path(docx_name).with_suffix(".pdf").name
        row = [int(number), c.inv_date, c.name, c.code, len(c.items), float(c.total), c.due, docx_name,
               pdf_name if with_pdf else "—"]
        for i, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=i, value=v)
            cell.border = box
        ws.cell(row=r, column=2).number_format = "DD.MM.YYYY"
        ws.cell(row=r, column=7).number_format = "DD.MM.YYYY"
        ws.cell(row=r, column=6).number_format = "#,##0.00"
        ws.cell(row=r, column=4).number_format = "@"
        for col, name in ((8, docx_name), (9, pdf_name if with_pdf else None)):
            if name:
                ws.cell(row=r, column=col).hyperlink = name
                ws.cell(row=r, column=col).font = Font(name="Calibri", color="1F5FA8", underline="single")
    last = len(records) + 1
    total_row = last + 1
    ws.cell(row=total_row, column=1, value="Разом")
    count = ws.cell(row=total_row, column=3, value=f"=COUNT(A2:A{last})")
    count.number_format, count.alignment = '"рахунків: "0', Alignment(horizontal="left")
    ws.cell(row=total_row, column=5, value=f"=SUM(E2:E{last})")
    ws.cell(row=total_row, column=6, value=f"=SUM(F2:F{last})").number_format = "#,##0.00"
    for i in range(1, len(heads) + 1):
        cell = ws.cell(row=total_row, column=i)
        cell.font = Font(name="Calibri", bold=True)
        cell.fill = PatternFill("solid", fgColor=LIGHT)
        cell.border = box
    for col, w in zip("ABCDEFGHI", [11, 12, 34, 12, 9, 14, 13, 44, 44]):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{last}"
    note = ws.cell(row=total_row + 2, column=1, value="Демо-дані: компанії та реквізити вигадані.")
    note.font = Font(name="Calibri", italic=True, color=GREY)
    wb.save(path)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Рахунки на оплату (DOCX + PDF) з таблиці Excel")
    ap.add_argument("xlsx", type=Path, help="файл із аркушами «Продавець», «Клієнти», «Позиції»")
    ap.add_argument("--out", type=Path, default=Path("out"), help="папка для результатів (за замовчуванням out/)")
    ap.add_argument("--first-number", type=int, default=101, help="номер першого рахунку (за замовчуванням 101)")
    ap.add_argument("--no-pdf", action="store_true", help="не створювати PDF")
    ap.add_argument("--kopecks-in-words", action="store_true", help="копійки теж словами («п’ять копійок»)")
    args = ap.parse_args(argv)

    try:
        seller, clients = load(args.xlsx)
    except (DataError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)

    records = []
    for i, c in enumerate(clients):
        number = str(args.first_number + i)
        doc = build_invoice(seller, c, number, args.kopecks_in_words)
        name = f"Рахунок_{number}_{safe_name(c.name)}.docx"
        doc.save(args.out / name)
        records.append((number, c, name))
        print(f"№ {number}  {c.inv_date:%d.%m.%Y}  {c.name:<34} {money(c.total):>12} грн  -> {name}")

    with_pdf = False
    if not args.no_pdf:
        with_pdf = convert_to_pdf([args.out / n for _, _, n in records], args.out)
        if with_pdf:
            print(f"PDF: {len(records)} файлів")

    write_registry(args.out / "registry.xlsx", records, with_pdf)
    grand = sum((c.total for _, c, _ in records), Decimal("0"))
    print(f"Реєстр: {args.out / 'registry.xlsx'}  ({len(records)} рахунків на {money(grand)} грн)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
