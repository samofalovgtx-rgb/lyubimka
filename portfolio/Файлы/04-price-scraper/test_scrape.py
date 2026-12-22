"""Tests for scrape.py. Run from the project folder:  python -m unittest -v

Only the standard library is used, and nothing is downloaded: the tests read
the demo pages from the demo/ folder and write workbooks to a temporary folder.
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

import scrape

HERE = Path(__file__).resolve().parent
SHOP = HERE / "demo" / "shop" / "index.html"   # run 1: the demo shop
CHANGED = HERE / "demo" / "index.html"         # run 2: its copy with changed prices
sys.path.insert(0, str(HERE / "demo"))
import make_demo  # noqa: E402


def run(*args):
    """Call scrape.main() and return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = scrape.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def card(sku, name="Mug", price="$10.00", stock=""):
    return (f'<li data-sku="{sku}"><h3 class="product__name">{name}</h3>'
            f'<p class="product__price">{price}</p>{stock}</li>')


def product(sku, price, in_stock=True):
    return {"sku": sku, "name": sku, "category": "", "price": price, "in_stock": in_stock}


class ParsePrice(unittest.TestCase):
    def test_formats(self):
        cases = {
            "$34.00": 34.0, "$1,234.50": 1234.5, "$1,234": 1234.0, "$1,234,567.89": 1234567.89,
            "1 299,50 грн": 1299.5, "1\u00a0050.00 ₴": 1050.0, "450 ₴": 450.0, "12 345 678 грн": 12345678.0,
            "1.234,50 €": 1234.5, "1.234.567 €": 1234567.0, "0,5": 0.5, "12.5 USD": 12.5,
            "Price: 34.": 34.0, "USD 19.999": 20.0,
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(scrape.parse_price(text), expected)

    def test_two_prices_take_the_first(self):
        self.assertEqual(scrape.parse_price("34.00 29.00"), 34.0)
        self.assertEqual(scrape.parse_price("$34.00 $29.00"), 34.0)

    def test_no_number(self):
        self.assertIsNone(scrape.parse_price("ціну уточнюйте"))
        self.assertIsNone(scrape.parse_price(""))


class ParseProducts(unittest.TestCase):
    def test_demo_shop(self):
        products = scrape.parse_products(SHOP.read_bytes())
        self.assertEqual(len(products), 12)
        self.assertEqual(products["FK-M01"], {"sku": "FK-M01", "name": "Morning mug", "category": "Mugs",
                                              "price": 34.0, "in_stock": True})
        self.assertEqual(sorted(s for s, p in products.items() if not p["in_stock"]), ["FK-M03", "FK-V02"])

    def test_sold_out_by_class_or_text(self):
        html = "<ul>" + "".join([
            card("A", stock='<p class="product__stock product__stock--out">Немає</p>'),
            card("B", stock='<p class="product__stock">Sold out</p>'),
            card("C", stock='<p class="product__stock">Out of stock</p>'),
            card("D", stock='<p class="product__stock">In stock</p>'),
            card("E"),
        ]) + "</ul>"
        stock = {s: p["in_stock"] for s, p in scrape.parse_products(html).items()}
        self.assertEqual(stock, {"A": False, "B": False, "C": False, "D": True, "E": True})

    def test_skips_broken_cards(self):
        html = (card("A") + card("A", name="Duplicate") + card("B", price="call us")
                + '<li data-sku="C"><p class="product__price">$5</p></li>' + '<div data-sku="">x</div>')
        with contextlib.redirect_stdout(io.StringIO()) as out:
            products = scrape.parse_products(html)
        self.assertEqual(list(products), ["A"])
        self.assertEqual(products["A"]["name"], "Mug")
        self.assertIn("duplicate SKU A", out.getvalue())
        self.assertIn("no price for B", out.getvalue())

    def test_empty_page(self):
        self.assertEqual(scrape.parse_products(b""), {})
        self.assertEqual(scrape.parse_products("<p>no cards here</p>"), {})

    def test_cyrillic_page_in_cp1251(self):
        html = ('<html><head><meta charset="windows-1251"></head><body>'
                + card("UA-1", name="Чашка «Ранкова»", price="1 299,50 грн") + "</body></html>").encode("cp1251")
        self.assertEqual(scrape.parse_products(html)["UA-1"]["name"], "Чашка «Ранкова»")
        self.assertEqual(scrape.parse_products(html)["UA-1"]["price"], 1299.5)


class Compare(unittest.TestCase):
    def test_every_kind_of_change(self):
        prev = {"UP": product("UP", 10), "DOWN": product("DOWN", 10), "GONE": product("GONE", 10),
                "OUT": product("OUT", 10), "BACK": product("BACK", 10, in_stock=False), "SAME": product("SAME", 10)}
        cur = {"UP": product("UP", 12), "DOWN": product("DOWN", 8), "NEW": product("NEW", 5),
               "OUT": product("OUT", 10, in_stock=False), "BACK": product("BACK", 10), "SAME": product("SAME", 10)}
        rows = scrape.compare(prev, cur)
        self.assertEqual([(r["sku"], r["kinds"]) for r in rows],
                         [("UP", ["Price up"]), ("DOWN", ["Price down"]), ("NEW", ["New product"]),
                          ("GONE", ["Removed"]), ("OUT", ["Sold out"]), ("BACK", ["Back in stock"])])

    def test_price_and_stock_change_together(self):
        rows = scrape.compare({"A": product("A", 10)}, {"A": product("A", 12, in_stock=False)})
        self.assertEqual(rows[0]["kinds"], ["Price up", "Sold out"])

    def test_no_changes(self):
        same = {"A": product("A", 10)}
        self.assertEqual(scrape.compare(same, dict(same)), [])

    def test_demo_pages_give_the_readme_changes(self):
        rows = scrape.compare(scrape.parse_products(SHOP.read_bytes()), scrape.parse_products(CHANGED.read_bytes()))
        self.assertEqual([(r["kinds"][0], r["sku"]) for r in rows],
                         [("Price up", "FK-B01"), ("Price up", "FK-P03"), ("Price down", "FK-M01"),
                          ("Price down", "FK-V03"), ("New product", "FK-V04"), ("Removed", "FK-P01"),
                          ("Sold out", "FK-B03"), ("Back in stock", "FK-M03")])


class DemoCopy(unittest.TestCase):
    def test_demo_copy_is_up_to_date(self):
        """demo/index.html is exactly what make_demo.py builds from demo/shop/index.html."""
        self.assertEqual(make_demo.build(), CHANGED.read_text(encoding="utf-8"))


class WorkbookCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "prices.xlsx"


class Workbook(WorkbookCase):
    def test_first_run(self):
        code, out, err = run(SHOP, "--out", self.out)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("12 found (2 sold out)", out)
        self.assertIn("First run: saved 12 prices", out)
        wb = load_workbook(self.out)
        self.assertEqual(wb.sheetnames, ["Changes", "Latest", "Snapshots"])
        self.assertEqual(wb["Snapshots"].max_row, 13)
        self.assertIn("First run", wb["Changes"]["A7"].value)

    def test_second_run_reports_changes(self):
        run(SHOP, "--out", self.out)
        code, out, err = run(CHANGED, "--out", self.out)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("run #2, compared with run #1", out)
        self.assertIn("Changes: 8", out)
        self.assertIn("  Price up       FK-B01  Ramen bowl                  $56.00 -> $59.00    +5.4%", out)
        self.assertIn("  Removed        FK-P01  Side plate                  $24.00", out)
        wb = load_workbook(self.out)
        self.assertEqual(wb["Snapshots"].max_row, 25)   # header + 12 + 12
        self.assertEqual(wb["Latest"].max_row, 13)
        ws = wb["Changes"]
        self.assertEqual([c.value for c in ws[7]][:5], ["FK-B01", "Ramen bowl", "Price up", 56, 59])
        self.assertEqual(ws["C4"].value, "Price up: 2")
        self.assertEqual(ws.max_row, 14)                # 6 rows of heading + 8 changes

    def test_difference_and_percent_are_formulas(self):
        run(SHOP, "--out", self.out)
        run(CHANGED, "--out", self.out)
        ws = load_workbook(self.out)["Changes"]
        self.assertEqual(ws["F7"].value, "=E7-D7")
        self.assertEqual(ws["G7"].value, '=IF(D7=0,"",E7/D7-1)')
        formulas = [c.coordinate for row in ws.iter_rows() for c in row if str(c.value).startswith("=")]
        self.assertEqual(len(formulas), 12)             # 6 rows have both prices; new and removed have one
        self.assertIsNone(ws["F11"].value)              # FK-V04, new product: nothing to subtract

    def test_same_page_twice_has_no_changes(self):
        run(SHOP, "--out", self.out)
        code, out, _ = run(SHOP, "--out", self.out)
        self.assertEqual(code, 0)
        self.assertIn("No changes since the previous run.", out)
        self.assertEqual(load_workbook(self.out)["Changes"]["A7"].value, "No changes since the previous run.")

    def test_price_change_from_zero(self):
        """A free item that gets a price: no percent to show, and no division by zero."""
        page = self.tmp / "page.html"
        for price in ("$0.00", "$5.00"):
            page.write_text(card("FREE-1", name="Sticker", price=price), encoding="utf-8")
            code, out, err = run(page, "--out", self.out)
            self.assertEqual((code, err), (0, ""))
        self.assertIn("  Price up       FREE-1  Sticker                      $0.00 -> $5.00\n", out)
        self.assertEqual(load_workbook(self.out)["Changes"]["G7"].value, '=IF(D7=0,"",E7/D7-1)')

    def test_history_keeps_every_run(self):
        for page in (SHOP, CHANGED, SHOP):
            run(page, "--out", self.out)
        runs = [r[0] for r in load_workbook(self.out)["Snapshots"].iter_rows(min_row=2, values_only=True)]
        self.assertEqual((runs.count(1), runs.count(2), runs.count(3)), (12, 12, 12))


class Theme(WorkbookCase):
    def cells(self, wb):
        return [c for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]

    def test_dark_is_default_and_leaves_no_white(self):
        run(SHOP, "--out", self.out)
        run(CHANGED, "--out", self.out)
        wb = load_workbook(self.out)
        for ws in wb:
            self.assertFalse(ws.sheet_view.showGridLines, ws.title)
            covered = sorted((d.min, d.max) for d in ws.column_dimensions.values() if d.fill.fill_type == "solid")
            self.assertEqual(covered[0][0], 1, ws.title)
            self.assertEqual(covered[-1][1], 16384, ws.title)   # filled up to the last column, XFD
            self.assertTrue(all(a[1] + 1 == b[0] for a, b in zip(covered, covered[1:])), ws.title)
        for c in self.cells(wb):
            self.assertEqual(c.fill.fill_type, "solid", f"{c.parent.title}!{c.coordinate} has no fill")
            self.assertNotIn(c.font.color.rgb if c.font.color else None, (None, "FF000000"),
                             f"{c.parent.title}!{c.coordinate} has dark text")

    def test_dark_status_colours_are_readable(self):
        def luminance(rgb):
            ch = [int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4)]
            ch = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
            return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]

        dark = scrape.THEMES["dark"]
        pairs = list(dark["status"].values()) + [dark["header"], (dark["bg"], dark["text"]), (dark["bg"], dark["muted"])]
        for fill, text in pairs:
            hi, lo = sorted((luminance(fill), luminance(text)), reverse=True)
            self.assertGreaterEqual((hi + 0.05) / (lo + 0.05), 4.5, f"{text} on {fill}")

    def test_light_has_gridlines_and_no_background(self):
        run(SHOP, "--out", self.out, "--theme", "light")
        run(CHANGED, "--out", self.out, "--theme", "light")
        wb = load_workbook(self.out)
        for ws in wb:
            self.assertTrue(ws.sheet_view.showGridLines, ws.title)
            self.assertFalse([d for d in ws.column_dimensions.values() if d.fill.fill_type], ws.title)
        self.assertIsNone(wb["Latest"]["A2"].fill.fill_type)
        self.assertEqual(wb["Changes"]["C7"].fill.fgColor.rgb, "00F8D7DA")   # "Price up" stays coloured

    def test_theme_can_be_switched_on_an_existing_workbook(self):
        run(SHOP, "--out", self.out, "--theme", "light")
        run(CHANGED, "--out", self.out, "--theme", "dark")
        ws = load_workbook(self.out)["Snapshots"]
        self.assertEqual({ws.cell(row=r, column=1).fill.fill_type for r in range(2, 26)}, {"solid"})
        run(SHOP, "--out", self.out, "--theme", "light")
        ws = load_workbook(self.out)["Snapshots"]
        self.assertEqual({ws.cell(row=r, column=1).fill.fill_type for r in range(2, 38)}, {None})
        self.assertFalse([d for d in ws.column_dimensions.values() if d.fill.fill_type])

    def test_columns_stay_valid_after_a_save_in_excel(self):
        """Excel stores neighbouring columns of the same width as one range; ranges must never overlap."""
        from openpyxl.worksheet.dimensions import ColumnDimension
        for theme in ("dark", "light"):
            with self.subTest(theme=theme):
                out = self.tmp / f"{theme}.xlsx"
                run(SHOP, "--out", out, "--theme", theme)
                wb = load_workbook(out)
                ws = wb["Snapshots"]
                ws.column_dimensions.clear()
                ws.column_dimensions["A"] = ColumnDimension(ws, index="A", min=1, max=4, width=12)
                ws.column_dimensions["E"] = ColumnDimension(ws, index="E", min=5, max=16384, width=9)
                wb.save(out)
                self.assertEqual(run(CHANGED, "--out", out, "--theme", theme)[0], 0)
                for ws in load_workbook(out):
                    spans = sorted((d.min, d.max) for d in ws.column_dimensions.values())
                    self.assertTrue(all(a[1] < b[0] for a, b in zip(spans, spans[1:])), f"{ws.title}: {spans}")
                    self.assertEqual(ws.column_dimensions["A"].width, {"Changes": 16, "Latest": 10, "Snapshots": 7}[ws.title])

    def test_print_area_is_the_table_only(self):
        run(SHOP, "--out", self.out)
        run(CHANGED, "--out", self.out)
        wb = load_workbook(self.out)
        self.assertEqual(wb["Changes"].print_area, "'Changes'!$A$1:$I$14")
        self.assertEqual(wb["Snapshots"].print_area, "'Snapshots'!$A$1:$H$25")


class Errors(WorkbookCase):
    def test_missing_file(self):
        code, out, err = run(self.tmp / "nope.html", "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("file not found", err)
        self.assertFalse(self.out.exists())

    def test_page_without_products(self):
        page = self.tmp / "empty.html"
        page.write_text("<p>hello</p>", encoding="utf-8")
        code, _, err = run(page, "--out", self.out)
        self.assertEqual(code, 2)
        self.assertIn("No products found", err)
        self.assertFalse(self.out.exists())

    def test_out_must_be_xlsx(self):
        code, _, err = run(SHOP, "--out", self.tmp / "prices.csv")
        self.assertEqual(code, 1)
        self.assertIn("must be an .xlsx file", err)
        self.assertFalse((self.tmp / "prices.csv").exists())

    def test_out_is_not_a_workbook(self):
        self.out.write_text("not an Excel file", encoding="utf-8")
        code, _, err = run(SHOP, "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn("Could not open", err)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "not an Excel file")   # left untouched

    def test_out_folder_does_not_exist(self):
        code, _, err = run(SHOP, "--out", self.tmp / "no-such-folder" / "prices.xlsx")
        self.assertEqual(code, 1)
        self.assertIn("Could not save", err)

    def test_damaged_history_is_reported_not_crashed(self):
        run(SHOP, "--out", self.out)
        wb = load_workbook(self.out)
        wb["Snapshots"]["F5"] = None    # someone deleted a price by hand
        wb.save(self.out)
        code, _, err = run(CHANGED, "--out", self.out)
        self.assertEqual(code, 1)
        self.assertIn('"Snapshots" row 5 is damaged', err)

    def test_server_is_not_running(self):
        code, _, err = run("http://127.0.0.1:9/index.html", "--out", self.out)   # port 9: nothing listens
        self.assertEqual(code, 1)
        self.assertIn("could not connect", err)


class Console(WorkbookCase):
    def test_cyrillic_names_do_not_crash_a_legacy_console(self):
        """Windows: when output is piped, stdout may be cp1252 or cp866 and cannot show every letter."""
        page = self.tmp / "ua.html"
        for encoding in ("cp1252", "cp866", "cp1251"):
            with self.subTest(encoding=encoding):
                out = self.tmp / f"{encoding}.xlsx"
                for price in ("450 ₴", "480 ₴"):
                    page.write_text('<meta charset="utf-8">' + card("UA-1", name="Миска «Їжачок»", price=price),
                                    encoding="utf-8")
                    raw = io.BytesIO()
                    stdout = io.TextIOWrapper(raw, encoding=encoding)
                    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
                        code = scrape.main([str(page), "--out", str(out)])
                        stdout.flush()
                    self.assertEqual(code, 0)
                self.assertIn(b"Price up", raw.getvalue())
                self.assertEqual(load_workbook(out)["Latest"]["B2"].value, "Миска «Їжачок»")   # Excel gets the real name


if __name__ == "__main__":
    unittest.main()
