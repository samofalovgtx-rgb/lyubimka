# Монітор цін: сторінка магазину → Excel

Демо-проєкт. Скрипт `scrape.py` відкриває сторінку інтернет-магазину (за посиланням або з файлу), знаходить картки товарів і записує ціни в Excel. Кожен наступний запуск порівнюється з попереднім, і в окремому аркуші видно, що змінилось.

Для демонстрації використано вигаданий магазин кераміки з папки `../shop/`. Магазин, товари й ціни вигадані.

## Що робить

- Завантажує сторінку через `requests` або читає збережений HTML-файл.
- Через BeautifulSoup знаходить картки товарів (елементи з `data-sku`) і бере з них SKU, назву, категорію, ціну й наявність.
- Оновлює книгу Excel (`prices.xlsx` за замовчуванням):
  - **Snapshots**: історія, кожен запуск додає рядки з номером запуску й часом;
  - **Latest**: поточні ціни, товари без наявності позначені червоним;
  - **Changes**: порівняння з попереднім запуском. Ціна зросла (червоне), ціна знизилась (зелене), новий товар, товар зник, закінчився, знову в наявності. Різниця і відсоток рахуються формулами Excel.
- Оформлення: шрифт Arial, стилізовані заголовки, формат `$0.00`, закріплені заголовки, ширина колонок, автофільтр, друк альбомною орієнтацією на ширину сторінки.
- Зрозумілі повідомлення, якщо сторінка не відкрилась, товарів не знайдено або файл Excel відкритий і його не можна зберегти.

## Як запустити

Потрібен Python 3.9 або новіший.

```bash
pip install -r requirements.txt

# 1) запустити демо-магазин локально (в окремому вікні терміналу)
cd ../shop
python -m http.server 8000

# 2) перший запуск: зберігає поточні ціни
cd ../price-scraper
python scrape.py http://localhost:8000/index.html

# 3) другий запуск: копія магазину, де частина цін і наявність змінились
python scrape.py demo/index.html
```

Інший файл для результатів: `python scrape.py URL --out shop-prices.xlsx`.

Копію `demo/index.html` робить `demo/make_demo.py` з `../shop/index.html`: розмітка та сама, змінено 4 ціни, наявність двох товарів, один товар прибрано, один додано. Щоб перегенерувати: `python demo/make_demo.py`.

## Приклад виводу

Справжній вивід двох запусків:

```
$ python scrape.py http://localhost:8000/index.html
Price monitor
  Source:    http://localhost:8000/index.html
  Products:  12 found (2 sold out)
  Workbook:  prices.xlsx, run #1

First run: saved 12 prices. Run again later to see changes.

Saved prices.xlsx (sheets: Changes, Latest, Snapshots)

$ python scrape.py demo/index.html
Price monitor
  Source:    demo/index.html
  Products:  12 found (2 sold out)
  Workbook:  prices.xlsx, run #2, compared with run #1 (2026-12-21 20:23:29)

Changes: 8
  Price up       FK-B01  Ramen bowl                  $56.00 -> $59.00    +5.4%
  Price up       FK-P03  Serving platter             $88.00 -> $94.00    +6.8%
  Price down     FK-M01  Morning mug                 $34.00 -> $31.00    -8.8%
  Price down     FK-V03  Small moon jar             $120.00 -> $112.00   -6.7%
  New product    FK-V04  Bottle vase in nuka         $58.00
  Removed        FK-P01  Side plate                  $24.00
  Sold out       FK-B03  Nesting bowls, set of 3     $78.00
  Back in stock  FK-M03  Stacking cups, set of 2     $42.00

Saved prices.xlsx (sheets: Changes, Latest, Snapshots)
```

Готова книга після цих двох запусків лежить поруч: `prices.xlsx`. Скріншоти: `../screenshots/scraper-changes.png` (аркуш Changes) і `../screenshots/scraper-terminal.png`.

## Як пристосувати під інший сайт

Селектори зібрані у функції `parse_products()` у `scrape.py`: картка `[data-sku]`, назва `.product__name`, ціна `.product__price`, категорія `.product__category`, наявність `.product__stock`. Для іншого магазину достатньо замінити їх на селектори його розмітки. Перед збором даних з чужого сайту варто перевірити його правила (robots.txt, умови використання) і не робити запити частіше, ніж потрібно.

## Файли

| Файл | Що це |
|---|---|
| `scrape.py` | скрипт |
| `requirements.txt` | залежності: requests, beautifulsoup4, openpyxl |
| `demo/make_demo.py` | робить копію магазину зі зміненими цінами |
| `demo/index.html` | ця копія |
| `prices.xlsx` | результат двох запусків з прикладу |
