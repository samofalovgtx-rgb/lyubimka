#!/usr/bin/env python3
"""Make a QR code for the online menu and a printable A6 table card.

Usage:
    python make_qr.py https://example.com/menu
    python make_qr.py https://example.com/menu --table 4 --out print/

Creates two files (next to this script unless --out is given):
    qr.png           the QR code, black on white, with the standard quiet zone
    table-card.html  an A6 card to print: open it in a browser and press Ctrl+P

Needs one package: pip install "qrcode[pil]"
"""
import argparse
import base64
import html
import io
import sys
from pathlib import Path
from urllib.parse import urlparse

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
except ImportError:
    sys.exit('Немає пакета qrcode. Встановіть його: pip install "qrcode[pil]"')

CAFE_UK = "Борщ і Бріош"
CAFE_EN = "Borshch & Brioche"
INK = "#2a1a1f"  # dark enough on white for any phone camera

# Same cross-stitch band as on the menu page.
STITCH = (
    '<pattern id="stitch" width="72" height="42" patternUnits="userSpaceOnUse">'
    '<path d="M37 1L41 5M41 1L37 5M31 7L35 11M35 7L31 11M43 7L47 11M47 7L43 11M25 13L29 17M29 13L25 17'
    'M49 13L53 17M53 13L49 17M19 19L23 23M23 19L19 23M55 19L59 23M59 19L55 23M25 25L29 29M29 25L25 29'
    'M49 25L53 29M53 25L49 29M31 31L35 35M35 31L31 35M43 31L47 35M47 31L43 35M37 37L41 41M41 37L37 41'
    'M37 19L41 23M41 19L37 23" class="st-r"/>'
    '<path d="M1 13L5 17M5 13L1 17M67 19L71 23M71 19L67 23M7 19L11 23M11 19L7 23M1 25L5 29M5 25L1 29'
    'M1 19L5 23M5 19L1 23" class="st-d"/></pattern>'
)


def make_qr_png(url: str) -> bytes:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=20, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color=INK, back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def card_html(url: str, png: bytes, table: str | None) -> str:
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    shown_url = urlparse(url)._replace(scheme="").geturl().lstrip("/")
    table_line = f'<p class="table">Стіл {html.escape(table)}</p>' if table else ""
    return f"""<!DOCTYPE html>
<html lang="uk">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Картка на стіл: {CAFE_UK} (демо)</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Commissioner:wght@400..700&family=Yeseva+One&display=swap" rel="stylesheet">
<style>
@page {{ size: A6 portrait; margin: 0; }}
:root {{ --beet: #7a1236; --ink: {INK}; --muted: #6f5a61; --paper: #faf3f2; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; }}
body {{ background: #d9cfd1; font-family: "Commissioner", system-ui, sans-serif; color: var(--ink);
  min-height: 100vh; display: grid; place-items: center; padding: 24px; }}
.card {{ width: 105mm; height: 148mm; background: var(--paper); display: flex; flex-direction: column;
  box-shadow: 0 12px 40px rgba(42, 26, 31, .25); overflow: hidden; }}
.top {{ background: var(--beet); color: #fbe9ee; padding: 7mm 8mm 6mm; }}
.top h1 {{ margin: 0; font-family: "Yeseva One", Georgia, serif; font-weight: 400; font-size: 26pt; line-height: 1.05; }}
.top p {{ margin: 1.5mm 0 0; font-size: 9pt; color: #e9b9c7; }}
.stitch {{ display: block; width: 100%; height: 42px; margin: 3mm 0 0; }}
.st-r {{ stroke: var(--beet); stroke-width: 1.7; stroke-linecap: round; fill: none; }}
.st-d {{ stroke: var(--ink); stroke-width: 1.7; stroke-linecap: round; fill: none; }}
.body {{ flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding: 0 8mm 2mm; }}
.cta {{ margin: 0; font-size: 15pt; font-weight: 700; line-height: 1.2; }}
.cta-en {{ margin: 1mm 0 0; font-size: 9.5pt; color: var(--muted); }}
.qr {{ width: 60mm; height: 60mm; margin: 4mm 0 2mm; image-rendering: pixelated; background: #fff; border-radius: 2mm; }}
.url {{ margin: 0; font-size: 8pt; color: var(--muted); word-break: break-all; }}
.table {{ margin: 2mm 0 0; font-size: 11pt; font-weight: 700; color: var(--beet); }}
.foot {{ margin: 0; padding: 0 8mm 5mm; font-size: 6.5pt; line-height: 1.35; color: var(--muted); text-align: center; }}
.foot span {{ display: block; }}
@media print {{
  body {{ background: none; padding: 0; display: block; min-height: 0; }}
  .card {{ box-shadow: none; }}
}}
</style>
</head>
<body>
<main class="card">
  <div class="top">
    <h1>{CAFE_UK}</h1>
    <p>Українська кухня і свіжа випічка</p>
  </div>
  <svg class="stitch" aria-hidden="true" focusable="false"><defs>{STITCH}</defs><rect width="100%" height="100%" fill="url(#stitch)"/></svg>
  <div class="body">
    <p class="cta">Скануйте, щоб відкрити меню</p>
    <p class="cta-en">Scan to open the menu</p>
    <img class="qr" src="{data_uri}" alt="QR-код з посиланням на меню: {html.escape(url)}">
    <p class="url">{html.escape(shown_url)}</p>
    {table_line}
  </div>
  <p class="foot"><span>Демо-макет: кафе «{CAFE_UK}» вигадане.</span><span lang="en">Demo layout: {CAFE_EN} is a fictional café.</span></p>
</main>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="QR code and A6 table card for the online menu")
    ap.add_argument("url", help="menu address, for example https://example.com/menu")
    ap.add_argument("--table", help="table number to print on the card (optional)")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent), help="folder for qr.png and table-card.html")
    args = ap.parse_args()

    parsed = urlparse(args.url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        sys.exit("Потрібна повна адреса, що починається з http:// або https://")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    png = make_qr_png(args.url)
    (out / "qr.png").write_bytes(png)
    (out / "table-card.html").write_text(card_html(args.url, png, args.table), encoding="utf-8")
    print(f"Готово: {out / 'qr.png'}")
    print(f"Готово: {out / 'table-card.html'} (відкрийте в браузері й надрукуйте на A6)")


if __name__ == "__main__":
    main()
