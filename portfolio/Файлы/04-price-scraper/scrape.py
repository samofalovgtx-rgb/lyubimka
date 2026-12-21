#!/usr/bin/env python3
"""Price monitor: reads a shop page and keeps a price history in Excel.

Usage:
    python scrape.py URL_OR_FILE [--out prices.xlsx]

Every run adds a snapshot to the "Snapshots" sheet, rewrites "Latest"
with current prices and rewrites "Changes" with what changed since the
previous run (price up / down, new, removed, sold out, back in stock).
"""
import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

SNAPSHOTS, LATEST, CHANGES = "Snapshots", "Latest", "Changes"
SNAP_HEADERS = ["Run", "Checked at", "SKU", "Name", "Category", "Price, USD", "In stock", "Source"]

# Excel formatting
FONT = "Arial"
USD = '"$"#,##0.00'
USD_DIFF = '+"$"#,##0.00;-"$"#,##0.00;"$"0.00'
PCT_DIFF = '+0.0%;-0.0%;0.0%'
DATETIME = "yyyy-mm-dd hh:mm:ss"
HEADER_FILL = PatternFill("solid", fgColor="33414A")
THIN = Side(style="thin", color="C9CED2")

# Colours for each kind of change: (fill, font colour)
STYLE = {
    "Price up": ("F8D7DA", "9C1C28"),
    "Price down": ("D6EDDA", "1E6B34"),
    "New product": ("DCE8F7", "1F4E8C"),
    "Removed": ("ECECEC", "6B6B6B"),
    "Sold out": ("FCE4C4", "8A4B08"),
    "Back in stock": ("D6EDDA", "1E6B34"),
}
ORDER = list(STYLE)


# ---------- reading the page ----------

def load_html(source):
    """Return raw HTML bytes from a URL or a local file."""
    if re.match(r"^https?://", source, re.I):
        resp = requests.get(source, timeout=20, headers={"User-Agent": "price-monitor-demo/1.0"})
        resp.raise_for_status()
        return resp.content
    path = Path(source)
    if not path.is_file():
        raise FileNotFoundError(f"file not found: {source}")
    return path.read_bytes()


def parse_price(text):
    """'$1,234.50' -> 1234.5; returns None if there is no number."""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text.replace("\u00a0", " "))
    return round(float(m.group(0).replace(",", "")), 2) if m else None


def parse_products(html):
    """Find product cards (elements with data-sku) and read their fields."""
    soup = BeautifulSoup(html, "html.parser")
    products = {}
    for card in soup.select("[data-sku]"):
        sku = card.get("data-sku", "").strip()
        name_el = card.select_one(".product__name")
        price_el = card.select_one(".product__price")
        if not (sku and name_el and price_el):
            continue  # not a product card
        price = parse_price(price_el.get_text())
        if price is None:
            print(f"  warning: no price for {sku}, skipped")
            continue
        if sku in products:
            print(f"  warning: duplicate SKU {sku}, kept the first one")
            continue
        cat_el = card.select_one(".product__category")
        stock_el = card.select_one(".product__stock")
        in_stock = True
        if stock_el is not None:
            text = stock_el.get_text(" ", strip=True).lower()
            in_stock = not ("product__stock--out" in stock_el.get("class", [])
                            or "sold out" in text or "out of stock" in text)
        products[sku] = {
            "sku": sku,
            "name": name_el.get_text(" ", strip=True),
            "category": cat_el.get_text(" ", strip=True) if cat_el else "",
            "price": price,
            "in_stock": in_stock,
        }
    return products


# ---------- comparing runs ----------

def compare(prev, cur):
    """List of changes between two {sku: product} dicts."""
    rows = []
    for sku, c in cur.items():
        p = prev.get(sku)
        if p is None:
            rows.append({"sku": sku, "name": c["name"], "kinds": ["New product"], "old": None, "new": c})
            continue
        kinds = []
        if c["price"] > p["price"]:
            kinds.append("Price up")
        elif c["price"] < p["price"]:
            kinds.append("Price down")
        if p["in_stock"] and not c["in_stock"]:
            kinds.append("Sold out")
        elif not p["in_stock"] and c["in_stock"]:
            kinds.append("Back in stock")
        if kinds:
            rows.append({"sku": sku, "name": c["name"], "kinds": kinds, "old": p, "new": c})
    for sku, p in prev.items():
        if sku not in cur:
            rows.append({"sku": sku, "name": p["name"], "kinds": ["Removed"], "old": p, "new": None})
    rows.sort(key=lambda r: (ORDER.index(r["kinds"][0]), r["sku"]))
    return rows


# ---------- workbook ----------

def font(**kw):
    return Font(name=FONT, size=kw.pop("size", 10), **kw)


def style_header(ws, row, ncols):
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
    ws.row_dimensions[row].height = 20


def set_widths(ws, widths):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w


def print_setup(ws):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.4


def open_workbook(path):
    if path.exists():
        wb = load_workbook(path)
        if SNAPSHOTS not in wb.sheetnames:
            raise ValueError(f'{path} has no "{SNAPSHOTS}" sheet; use another --out file')
        return wb
    wb = Workbook()
    ws = wb.active
    ws.title = SNAPSHOTS
    ws.append(SNAP_HEADERS)
    style_header(ws, 1, len(SNAP_HEADERS))
    ws.freeze_panes = "A2"
    set_widths(ws, [7, 20, 10, 28, 12, 12, 10, 44])
    print_setup(ws)
    return wb


def previous_run(ws):
    """Return (run number, time, {sku: product}) of the last run in Snapshots."""
    runs = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        run, when, sku, name, cat, price, stock = row[:7]
        runs.setdefault(int(run), {"time": when, "items": {}})["items"][sku] = {
            "sku": sku, "name": name, "category": cat,
            "price": float(price), "in_stock": stock == "Yes",
        }
    if not runs:
        return 0, None, {}
    last = max(runs)
    return last, runs[last]["time"], runs[last]["items"]


def append_snapshot(ws, run, when, products, source):
    for p in products.values():
        ws.append([run, when, p["sku"], p["name"], p["category"], p["price"],
                   "Yes" if p["in_stock"] else "No", source])
        r = ws.max_row
        for col in range(1, len(SNAP_HEADERS) + 1):
            ws.cell(row=r, column=col).font = font()
        ws.cell(row=r, column=2).number_format = DATETIME
        ws.cell(row=r, column=6).number_format = USD
    ws.auto_filter.ref = f"A1:{get_column_letter(len(SNAP_HEADERS))}{ws.max_row}"


def fresh_sheet(wb, title, index):
    if title in wb.sheetnames:
        wb.remove(wb[title])
    ws = wb.create_sheet(title, index)
    print_setup(ws)
    return ws


def write_latest(wb, when, products):
    ws = fresh_sheet(wb, LATEST, 0)
    headers = ["SKU", "Name", "Category", "Price, USD", "In stock", "Checked at"]
    ws.append(headers)
    style_header(ws, 1, len(headers))
    for p in sorted(products.values(), key=lambda x: x["sku"]):
        ws.append([p["sku"], p["name"], p["category"], p["price"], "Yes" if p["in_stock"] else "No", when])
        r = ws.max_row
        for col in range(1, len(headers) + 1):
            ws.cell(row=r, column=col).font = font()
        ws.cell(row=r, column=4).number_format = USD
        ws.cell(row=r, column=6).number_format = DATETIME
        if not p["in_stock"]:
            ws.cell(row=r, column=5).font = font(bold=True, color="9C1C28")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{ws.max_row}"
    set_widths(ws, [10, 28, 12, 12, 10, 20])


def write_changes(wb, run, when, prev_run, prev_time, products, prev, rows):
    ws = fresh_sheet(wb, CHANGES, 0)
    headers = ["SKU", "Name", "Change", "Old price", "New price", "Difference", "Change, %",
               "Was in stock", "In stock now"]
    ncols = len(headers)
    set_widths(ws, [16, 28, 22, 15, 15, 15, 15, 16, 16])

    ws["A1"] = "Price changes"
    ws["A1"].font = font(size=14, bold=True)
    ws["A2"] = f"Run #{run}: {when:%Y-%m-%d %H:%M:%S}, {len(products)} products"
    ws["A3"] = (f"Compared with run #{prev_run}: {prev_time:%Y-%m-%d %H:%M:%S}, {len(prev)} products"
                if prev_run else "Compared with: no earlier run in this workbook")
    for ref in ("A2", "A3"):
        ws[ref].font = font(color="4A4A4A")

    # Summary row doubles as a colour legend
    counts = {k: sum(k in r["kinds"] for r in rows) for k in ORDER}
    ws["A4"] = "Summary"
    ws["A4"].font = font(bold=True)
    for i, kind in enumerate(ORDER):
        cell = ws.cell(row=4, column=i + 3, value=f"{kind}: {counts[kind]}")
        fill, color = STYLE[kind]
        cell.fill = PatternFill("solid", fgColor=fill)
        cell.font = font(bold=True, color=color)
        cell.alignment = Alignment(horizontal="center")

    hr = 6
    for col, title in enumerate(headers, start=1):
        ws.cell(row=hr, column=col, value=title)
    style_header(ws, hr, ncols)
    for col in range(4, ncols + 1):
        ws.cell(row=hr, column=col).alignment = Alignment(horizontal="right", vertical="center", wrap_text=True, indent=1)
    ws.freeze_panes = ws.cell(row=hr + 1, column=1)

    if not prev_run or not rows:
        msg = ("First run: nothing to compare yet. Run the script again later to see changes."
               if not prev_run else "No changes since the previous run.")
        ws.cell(row=hr + 1, column=1, value=msg).font = font(italic=True, color="4A4A4A")
        ws.merge_cells(start_row=hr + 1, start_column=1, end_row=hr + 1, end_column=ncols)
        return

    for i, ch in enumerate(rows):
        r = hr + 1 + i
        old, new = ch["old"], ch["new"]
        values = [ch["sku"], ch["name"], ", ".join(ch["kinds"]),
                  old["price"] if old else None, new["price"] if new else None, None, None,
                  ("Yes" if old["in_stock"] else "No") if old else None,
                  ("Yes" if new["in_stock"] else "No") if new else None]
        for col, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=v)
            cell.font = font()
            cell.border = Border(bottom=THIN)
        if old and new:
            # live formulas, so the sheet stays correct if someone edits a price
            ws.cell(row=r, column=6, value=f"=E{r}-D{r}")
            ws.cell(row=r, column=7, value=f"=IF(D{r}=0,\"\",E{r}/D{r}-1)")
        for col in (4, 5, 6):
            ws.cell(row=r, column=col).number_format = USD if col < 6 else USD_DIFF
        ws.cell(row=r, column=7).number_format = PCT_DIFF
        for col in (8, 9):
            ws.cell(row=r, column=col).alignment = Alignment(horizontal="center")

        def paint(cols, kind, bold=False, whole=False):
            fill, color = STYLE[kind]
            for col in (range(1, ncols + 1) if whole else cols):
                cell = ws.cell(row=r, column=col)
                cell.fill = PatternFill("solid", fgColor=fill)
                cell.font = font(color=color, bold=bold or col == 3, italic=kind == "Removed")

        for kind in ch["kinds"]:
            if kind in ("Price up", "Price down"):
                paint((3, 5, 6, 7), kind)
            elif kind in ("Sold out", "Back in stock"):
                paint((3, 9), kind)
            else:  # New product / Removed: the whole row
                paint(None, kind, whole=True)
        ws.cell(row=r, column=3).font = font(bold=True, color=STYLE[ch["kinds"][0]][1])


# ---------- console output ----------

def money(v):
    return f"${v:,.2f}"


def report(rows):
    for ch in rows:
        old, new = ch["old"], ch["new"]
        if old and new and old["price"] != new["price"]:
            pct = (new["price"] / old["price"] - 1) * 100
            price = f"{money(old['price']):>9} -> {money(new['price']):<9} {pct:+.1f}%"
        else:
            price = f"{money((new or old)['price']):>9}"
        print(f"  {', '.join(ch['kinds']):<14} {ch['sku']:<7} {ch['name'][:24]:<24} {price}".rstrip())


def main():
    ap = argparse.ArgumentParser(description="Read product prices from a shop page and track them in Excel.")
    ap.add_argument("source", help="page URL (http/https) or path to a saved HTML file")
    ap.add_argument("--out", default="prices.xlsx", help="Excel workbook to update (default: prices.xlsx)")
    args = ap.parse_args()
    out = Path(args.out)

    try:
        html = load_html(args.source)
    except (requests.RequestException, OSError) as e:
        print(f"Could not read {args.source}: {e}", file=sys.stderr)
        return 1

    products = parse_products(html)
    if not products:
        print(f"No products found on {args.source}. Check the URL or the page markup.", file=sys.stderr)
        return 2

    try:
        wb = open_workbook(out)
    except Exception as e:  # damaged or foreign file
        print(f"Could not open {out}: {e}", file=sys.stderr)
        return 1

    snaps = wb[SNAPSHOTS]
    prev_run, prev_time, prev = previous_run(snaps)
    run = prev_run + 1
    when = datetime.now().replace(microsecond=0)
    rows = compare(prev, products) if prev_run else []

    append_snapshot(snaps, run, when, products, args.source)
    write_latest(wb, when, products)
    write_changes(wb, run, when, prev_run, prev_time, products, prev, rows)
    wb.move_sheet(SNAPSHOTS, offset=len(wb.sheetnames) - 1 - wb.sheetnames.index(SNAPSHOTS))
    wb.active = 0  # open on "Changes"
    for ws in wb.worksheets:
        ws.sheet_view.tabSelected = ws.title == CHANGES

    sold_out = sum(not p["in_stock"] for p in products.values())
    print("Price monitor")
    print(f"  Source:    {args.source}")
    print(f"  Products:  {len(products)} found ({sold_out} sold out)")
    if prev_run:
        print(f"  Workbook:  {out}, run #{run}, compared with run #{prev_run} ({prev_time:%Y-%m-%d %H:%M:%S})")
    else:
        print(f"  Workbook:  {out}, run #{run}")
    print()
    if not prev_run:
        print(f"First run: saved {len(products)} prices. Run again later to see changes.")
    elif not rows:
        print("No changes since the previous run.")
    else:
        print(f"Changes: {len(rows)}")
        report(rows)

    try:
        wb.save(out)
    except PermissionError:
        print(f"\nCould not save {out}: close it in Excel and run again.", file=sys.stderr)
        return 1
    print(f"\nSaved {out} (sheets: {', '.join(wb.sheetnames)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
