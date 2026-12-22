#!/usr/bin/env python3
"""Робить demo/index.html: копію сторінки магазину, де частина цін і наявність змінились.

Розмітка карток лишається такою самою, як у demo/shop/index.html,
міняються лише значення. Так можна показати два запуски scrape.py.
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "shop" / "index.html"
OUT = HERE / "index.html"

NEW_PRICES = {"FK-M01": 31, "FK-B01": 59, "FK-V03": 112, "FK-P03": 94}
NEW_STOCK = {"FK-M03": True, "FK-B03": False}
REMOVED = ["FK-P01"]
# новий товар: копія картки FK-V02 з іншими SKU, назвою, глазур'ю і ціною
NEW_ITEM = {"from": "FK-V02", "after": "FK-V03", "sku": "FK-V04", "name": "Bottle vase in nuka",
            "price": 58, "in_stock": True, "glaze": ("celadon", "Celadon", "nuka", "Nuka")}

CARD_RE = re.compile(r'\n[ \t]*<li class="product" data-sku="(?P<sku>[^"]+)".*?</li>', re.S)


def set_price(card, price):
    card = re.sub(r'data-price="[^"]*"', f'data-price="{price:.2f}"', card)
    return re.sub(r'(<p class="product__price">)[^<]*(</p>)', rf'\g<1>${price:,.2f}\g<2>', card)


def set_stock(card, in_stock):
    state, text = ("in", "In stock") if in_stock else ("out", "Sold out")
    card = re.sub(r'data-stock="\w+"', f'data-stock="{state}"', card)
    card = re.sub(r'class="product__stock product__stock--\w+">[^<]*<',
                  f'class="product__stock product__stock--{state}">{text}<', card)
    button = '<button type="button" class="product__add">' if in_stock else \
             '<button type="button" class="product__add" disabled>'
    return re.sub(r'<button type="button" class="product__add"[^>]*>', button, card)


def build():
    """Повертає HTML зміненої копії."""
    html = SRC.read_text(encoding="utf-8")
    cards = {m.group("sku"): m.group(0) for m in CARD_RE.finditer(html)}
    missing = [s for s in [*NEW_PRICES, *NEW_STOCK, *REMOVED, NEW_ITEM["from"], NEW_ITEM["after"]] if s not in cards]
    if missing:
        raise SystemExit(f"SKU not found in {SRC}: {', '.join(missing)}")

    for sku, price in NEW_PRICES.items():
        html = html.replace(cards[sku], set_price(cards[sku], price))
    for sku, in_stock in NEW_STOCK.items():
        card = next(m.group(0) for m in CARD_RE.finditer(html) if m.group("sku") == sku)
        html = html.replace(card, set_stock(card, in_stock))
    for sku in REMOVED:
        html = html.replace(cards[sku], "")

    old_key, old_label, new_key, new_label = NEW_ITEM["glaze"]
    item = cards[NEW_ITEM["from"]].replace(f'data-sku="{NEW_ITEM["from"]}"', f'data-sku="{NEW_ITEM["sku"]}"')
    item = re.sub(r'(<button type="button" class="product__open">)[^<]*', rf'\g<1>{NEW_ITEM["name"]}', item)
    item = item.replace(f"glaze-{old_key}", f"glaze-{new_key}").replace(f"</span>{old_label}</span>", f"</span>{new_label}</span>")
    item = item.replace("The glaze pools darker at the shoulder.", "A new glaze for this firing.")
    item = set_stock(set_price(item, NEW_ITEM["price"]), NEW_ITEM["in_stock"])
    after = next(m.group(0) for m in CARD_RE.finditer(html) if m.group("sku") == NEW_ITEM["after"])
    html = html.replace(after, after + item)

    return html.replace("<title>", "<title>[Demo copy, changed prices] ", 1)


def main():
    # newline="\n": на Windows файл виходить таким самим, як на Linux
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        f.write(build())
    print(f"Wrote {OUT.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
