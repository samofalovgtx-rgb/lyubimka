"""Англійські екрани для ролика: python3 en_projects.py <папка portfolio>

Копіює сім демо-проєктів у enproj/, перекладає там написи й демо-дані та збирає звіти англійською.
Логіка проєктів не змінюється, оригінали в портфоліо теж. Результат: enproj/, src_en/, inv_en/.
Потрібні пакети: aiogram, python-dotenv, tzdata, aiohttp, cryptography, requests, openpyxl, python-docx; ще LibreOffice і poppler-utils."""
import glob, os, pathlib, re, shutil, subprocess, sys
from PIL import Image, ImageChops
P = pathlib.Path(sys.argv[1]); R = pathlib.Path('enproj')
if R.exists(): sys.exit('Папка enproj вже є: приберіть її або запустіть з іншої папки')
for d in ('01-crm', '03-telegram-bot', '05-uptime-monitor', '06-log-analyzer', '07-headers-scanner', '10-excel-report', '11-doc-generator'):
    shutil.copytree(P / 'Файлы' / d, R / d)
def sub(path, pairs):
    p = R / path; s = p.read_text(encoding='utf-8')
    for a, b in pairs:
        if a not in s: sys.exit(f'{path}: немає рядка {a!r}')
        s = s.replace(a, b)
    p.write_text(s, encoding='utf-8')

# ---- бот барбершопу ----
sub('03-telegram-bot/barbershop/catalog.py', [
    ('"Гострий кут"\n', '"Sharp Corner"\n'), ('вул. Прикладна, 12', '12 Sample St'), ('Це демо-бот для портфоліо: барбершоп вигаданий, записи не справжні.', 'This is a portfolio demo bot: the barbershop is fictional, the bookings are not real.'),
    ('Чоловіча стрижка', "Men's haircut"), ('Стрижка + борода', 'Haircut + beard'), ('Оформлення бороди', 'Beard trim'), ('Дитяча стрижка', "Kids' haircut"),
    ('"Андрій"', '"Andrii"'), ('класичні стрижки й фейди', 'classic cuts and fades'), ('"Олег"', '"Oleh"'), ('борода й короткі стрижки', 'beards and short cuts'), ('"Марта"', '"Marta"'), ('дитячі стрижки', "kids' haircuts")])
sub('03-telegram-bot/barbershop/texts.py', [
    ('["понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота", "неділя"]', '["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]'),
    ('["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Нд"]', '["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]'),
    ('"січня", "лютого", "березня", "квітня", "травня", "червня",', '"January", "February", "March", "April", "May", "June",'), ('"липня", "серпня", "вересня", "жовтня", "листопада", "грудня",', '"July", "August", "September", "October", "November", "December",'),
    ('BTN_BOOK = "Записатися"', 'BTN_BOOK = "Book a visit"'), ('"Мої записи"', '"My bookings"'), ('"Ціни й адреса"', '"Prices & address"'), ('"Головне меню"', '"Main menu"'), ('"← Назад"', '"← Back"'), ('BTN_CANCEL_FLOW = "Скасувати"', 'BTN_CANCEL_FLOW = "Cancel"'), ('"Підтвердити запис"', '"Confirm booking"'), ('BTN_CANCEL_BOOKING = "Скасувати запис"', 'BTN_CANCEL_BOOKING = "Cancel booking"'),
    ('{amount}{NBSP}грн', '{amount}{NBSP}UAH'), ('{n}{NBSP}хв', '{n}{NBSP}min'), ('{service.price} грн · {service.duration} хв', '{service.price} UAH · {service.duration} min'),
    ('{day.day} {MONTHS_GEN[day.month - 1]}"', '{MONTHS_GEN[day.month - 1]} {day.day}"'),
    ('f"Сьогодні, {day:%d.%m}"', 'f"Today, {day:%b %d}"'), ('f"Завтра, {day:%d.%m}"', 'f"Tomorrow, {day:%b %d}"'), ('{WEEKDAYS_SHORT[day.weekday()]} {day:%d.%m}', '{WEEKDAYS_SHORT[day.weekday()]}, {day:%b %d}'), ('· вихідний"', '· closed"'), ('· немає часу"', '· fully booked"'),
    ('_plural(hours, "годину", "години", "годин")', '_plural(hours, "hour", "hours", "hours")'), ('_plural(mins, "хвилину", "хвилини", "хвилин")', '_plural(mins, "minute", "minutes", "minutes")'),
    ('Вітаємо в барбершопі <b>«{catalog.SHOP_NAME}»</b>!', 'Welcome to <b>{catalog.SHOP_NAME}</b> barbershop!'), ('Тут можна записатися на стрижку, переглянути або скасувати свої записи.', 'Here you can book a haircut, view your bookings or cancel them.'), ('Головне меню. Оберіть, що потрібно:', 'Main menu. What would you like to do?'),
    ('f"Послуга: {s.title}, ', 'f"Service: {s.title}, '), ('f"Майстер: {catalog.', 'f"Barber: {catalog.'), ('f"Дата: {fmt_day_long(date.', 'f"Date: {fmt_day_long(date.'),
    ('<b>Крок 1 з 4. Послуга</b>\\n\\nОберіть послугу:', '<b>Step 1 of 4. Service</b>\\n\\nChoose a service:'), ('Крок 2 з 4. Майстер', 'Step 2 of 4. Barber'), ('Оберіть майстра:', 'Choose a barber:'), ('Крок 3 з 4. Дата', 'Step 3 of 4. Date'), ('Оберіть день. У неділю ми не працюємо.', "Choose a day. We're closed on Sundays."), ('Крок 4 з 4. Час', 'Step 4 of 4. Time'), ('Оберіть вільний час:', 'Choose a free time:'),
    ('Перевірте запис', 'Check your booking'), ('f"Послуга: {s.title}\\n"\n        f"Майстер: {m.name}', 'f"Service: {s.title}\\n"\n        f"Barber: {m.name}'), ('f"Коли: ', 'f"When: '), ('Вартість: ', 'Price: '), ('Усе правильно?', 'Is everything correct?'),
    ('Нагадаю про візит за {time_before(catalog.REMIND_BEFORE_MINUTES)}. ', "I'll remind you {time_before(catalog.REMIND_BEFORE_MINUTES)} before the visit. "), ('Готово, ви записані!', "Done, you're booked!"), ('f"Послуга: {b.service.title}\\n"\n        f"Майстер: {b.master.name}\\n"\n        f"When', 'f"Service: {b.service.title}\\n"\n        f"Barber: {b.master.name}\\n"\n        f"When'), ('f"Адреса: ', 'f"Address: '), ('{promise}Скасувати можна в «{BTN_MY}».', '{promise}You can cancel in “{BTN_MY}”.'),
    ('⏰ <b>Нагадування</b>', '⏰ <b>Reminder</b>'), ('day = "Сьогодні" if', 'day = "Today" if'), ('{day} о {fmt_time(b.start)} у вас запис:', '{day} at {fmt_time(b.start)} you have a booking:'), ('{b.service.title}, майстер {b.master.name}.', '{b.service.title}, barber {b.master.name}.'), ('Не встигаєте? Скасуйте запис, щоб час звільнився для інших.', "Can't make it? Cancel the booking so someone else can take the slot.")])
sub('03-telegram-bot/preview/make_preview.py', [
    ('"Стрижка + борода · 650 грн · 75 хв"', '"Haircut + beard · 650 UAH · 75 min"'), ('"Андрій — класичні стрижки й фейди"', '"Andrii — classic cuts and fades"'), ('"Завтра, 22.12"', '"Tomorrow, Dec 22"'), ('>змінено<', '>edited<'), ('f"{last_day.day} {texts.MONTHS_GEN[last_day.month - 1]}"', 'f"{texts.MONTHS_GEN[last_day.month - 1]} {last_day.day}"'),
    ('<html lang="uk">', '<html lang="en">'), ('>ГК</div>', '>SC</div>'), ('{{SHOP}} · запис', '{{SHOP}}'), ('<small>бот</small>', '<small>bot</small>'), ('>демо</span>', '>demo</span>'), ('</svg>Меню</div>', '</svg>Menu</div>'), ('>Повідомлення</div>', '>Message</div>')])

# ---- звіт Excel ----
names = {'зарядний пристрій 20w': 'Charger 20W', 'захисне скло': 'Screen protector', 'кабель usb-c': 'USB-C cable', 'колонка портативна': 'Portable speaker', 'навушники бездротові': 'Wireless earbuds', 'павербанк 10000 mah': 'Power bank 10000 mAh', 'смарт-годинник': 'Smartwatch', 'тримач у авто': 'Car mount', 'фітнес-браслет': 'Fitness band', 'чохол для телефону': 'Phone case',
         'живлення': 'Power', 'гаджети': 'Gadgets', 'аксесуари': 'Accessories', 'аудіо': 'Audio', 'виконано': 'Completed', 'completed': 'completed', 'скасовано': 'Cancelled', 'повернення': 'Returned'}
p = R / '10-excel-report/orders_raw.csv'; out = []
for i, line in enumerate(p.read_text(encoding='utf-8-sig').splitlines()):
    c = line.split(';')
    if i:
        for k in (2, 3, 7):
            if k < len(c) and c[k].strip():
                raw = c[k]; key = ' '.join(raw.split()).lower(); en = names[key]
                if raw.strip().isupper() and k == 2: en = en.upper()
                c[k] = raw.replace(raw.strip(), en)
    out.append(';'.join(c))
p.write_text('﻿' + '\n'.join(out) + '\n', encoding='utf-8')
sub('10-excel-report/make_report.py', [
    ('STATUS_MAP = {"виконано": "Виконано", "completed": "Виконано", "скасовано": "Скасовано", "повернення": "Повернення"}', 'STATUS_MAP = {"completed": "Completed", "cancelled": "Cancelled", "returned": "Returned"}'),
    ('["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",', '["Jan", "Feb", "Mar", "Apr", "May", "Jun",'), ('"Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]', '"Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]'),
    ('"Виконано"', '"Completed"'), ('"Скасовано"', '"Cancelled"'), ('"Повернення"', '"Returned"'),
    ('"Замовлення"\n', '"Orders"\n'), ("'Замовлення'!", "'Orders'!"), ('"Зведення"', '"Summary"'), ('"Звіт про продажі"', '"Sales report"'),
    ('Період: {first:%d.%m.%Y} – {last:%d.%m.%Y}. Виручка рахується лише за виконаними замовленнями.', '{first:%b %d, %Y} – {last:%b %d, %Y}. Revenue counts completed orders only.'),
    ('"Виконаних замовлень"', '"Completed orders"'), ('"Частка скасувань і повернень"', '"Cancelled and returned"'), ('"Середній чек, грн"', '"Average order, UAH"'), ('"Виручка, грн"', '"Revenue, UAH"'),
    ('"По місяцях", ["Місяць"', '"By month", ["Month"'), ('"Замовлень"', '"Orders"'), ('= "Разом"', '= "Total"'), ('"По категоріях", ["Категорія"', '"By category", ["Category"'), ('"Частка"]', '"Share"]'), ('"Топ-5 товарів", ["Товар"', '"Top 5 products", ["Product"'), ('"Продано, шт"', '"Units sold"'),
    ('"Виручка по місяцях, грн"', '"Revenue by month, UAH"'), ('"Виручка по категоріях, грн"', '"Revenue by category, UAH"')])

sub('10-excel-report/make_report.py', [('    s.sheet_view.showGridLines = False\n    s.column_dimensions["A"].width = 32', '    s.sheet_view.showGridLines = False\n    s.sheet_properties.pageSetUpPr = __import__("openpyxl").worksheet.properties.PageSetupProperties(fitToPage=True)\n    s.page_setup.orientation = "landscape"; s.print_area = "A1:O42"\n    s.column_dimensions["A"].width = 32')])

# ---- рахунки ----
sub('11-doc-generator/generate.py', [
    ('["січня", "лютого", "березня", "квітня", "травня", "червня",', '["January", "February", "March", "April", "May", "June",'), ('"липня", "серпня", "вересня", "жовтня", "листопада", "грудня"]', '"July", "August", "September", "October", "November", "December"]'),
    ('"Демонстраційний документ для портфоліо. Продавець, покупець і реквізити вигадані, "\n               "оплата за ними неможлива."', '"Portfolio demo document. The seller, buyer and bank details are fictional; "\n               "no payment can be made."'),
    ('return s.replace(",", "\\u00A0").replace(".", ",")', 'return s'), ('return s.replace(".", ",")', 'return s'),
    ('{d.day} {MONTHS[d.month - 1]} {d.year} р.', '{MONTHS[d.month - 1]} {d.day}, {d.year}'),
    ('"До сплати"', '"Amount due"'), ('{money(c.total)} грн"', '{money(c.total)} UAH"'), ('f"до {c.due:%d.%m.%Y}"', 'f"by {c.due:%b %d, %Y}"'), ('f"Рахунок на оплату № {number} від {date_words(c.inv_date)}"', 'f"Invoice No. {number}, {date_words(c.inv_date)}"'),
    ('"Постачальник:"', '"Seller:"'), ('f"РНОКПП {seller', 'f"Tax ID {seller'), ('"Покупець:"', '"Buyer:"'), ('f"ЄДРПОУ {c.code}"', 'f"Company ID {c.code}"'), ('("Підстава:", f"Договір {c.contract}"', '("Basis:", f"Contract {c.contract}"'),
    ('"Найменування послуги / товару", "Од.", "К-сть", "Ціна, грн", "Сума, грн"]\n    items', '"Service / product", "Unit", "Qty", "Price, UAH", "Total, UAH"]\n    items'), ('["№", ', '["#", '),
    ('"Разом:"', '"Subtotal:"'), ('"ПДВ:", "без ПДВ"', '"VAT:", "not applied"'), ('"Всього до сплати:"', '"Total due:"'), ('f"{money(c.total)} грн"', 'f"{money(c.total)} UAH"') if False else ('"Оплатити до: "', '"Pay by: "'),
    ('f"Всього {n_items} {plural(n_items, (\'найменування\', \'найменування\', \'найменувань\'))} на суму {money(c.total)} грн."', 'f"{n_items} item{\'\' if n_items == 1 else \'s\'}, {money(c.total)} UAH in total."'),
    ('amount_in_words(c.total, kopecks_in_words)', 'words_en(c.total)'), ('"Призначення платежу: "', '"Payment details: "'), ('f"оплата за рахунком № {number} від {c.inv_date:%d.%m.%Y}, без ПДВ"', 'f"invoice No. {number} of {c.inv_date:%b %d, %Y}, no VAT"'),
    ('"Виписав(ла):"', '"Issued by:"'), ('(підпис)', '(signature)'), ('\\tСтор. ', '\\tPage '), ('" з "', '" of "'), ('f"Рахунок_{number}_', 'f"Invoice_{number}_'),
    ('class DataError(Exception):', '''def words_en(v) -> str:
    ones = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    tens = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()
    def tri(n):
        w = [ones[n // 100], "hundred"] if n >= 100 else []; n %= 100
        if n: w.append(ones[n] if n < 20 else tens[n // 10] + ("-" + ones[n % 10] if n % 10 else ""))
        return w
    d = to_money(v); n = int(d); kop = int((d - n) * 100)
    w = (tri(n // 1000) + ["thousand"] if n >= 1000 else []) + (tri(n % 1000) if n % 1000 or n == 0 else [])
    return f"{' '.join(w).capitalize()} hryvnias {kop:02d} kopiykas"


class DataError(Exception):''')])
import openpyxl
tr = {'ТОВ «Теплий Бублик»': 'Warm Bagel LLC', 'ТОВ «Квіткова майстерня Півонія»': 'Peony Flower Studio LLC', 'ПП «Сонячний Гвинт»': 'Sunny Screw Ltd', 'ТОВ «Студія Тиша»': 'Quiet Studio LLC', 'ТОВ «Сова на полиці»': 'Owl on the Shelf LLC', 'ТОВ «Ветклініка Лапа»': 'Paw Vet Clinic LLC', 'ТОВ «Ранкова Чашка»': 'Morning Cup LLC', 'ТОВ «Блиск 24»': 'Shine 24 LLC',
 'Розробка лендингу': 'Landing page development', 'Налаштування Google Analytics': 'Google Analytics setup', 'Технічна підтримка сайту': 'Website support', 'Наповнення каталогу товарів': 'Product catalogue entry', 'Обробка фото товарів': 'Product photo editing', 'Розробка сайту-візитки': 'Business card website', 'Реєстрація домену на 1 рік': 'Domain registration, 1 year', 'Хостинг на 1 рік': 'Hosting, 1 year', 'Банери для соцмереж': 'Social media banners', 'Консультація з просування': 'Promotion consulting', 'Підключення онлайн-оплати': 'Online payment setup', 'Форма онлайн-запису на прийом': 'Online appointment form', 'Telegram-бот для нагадувань': 'Telegram reminder bot', 'Навчання адміністраторів': 'Staff training', 'Електронне меню з QR-кодом': 'Digital menu with QR code', 'Макет друкованого меню': 'Printed menu layout', 'Обробка фото страв': 'Food photo editing', 'Правки на сайті': 'Website edits', 'SEO-аудит сайту': 'Website SEO audit',
 'посл.': 'job', 'міс.': 'mo.', 'шт.': 'pcs', 'год': 'h', 'ФОП Левченко Ірина Олегівна': 'Iryna Levchenko, sole trader', 'АТ «Демо Банк»': 'Demo Bank JSC', 'Платник єдиного податку 3 групи, не платник ПДВ': 'Single tax payer, group 3, not VAT registered', 'І. О. Левченко': 'I. Levchenko'}
city = {'Київ': 'Kyiv', 'Львів': 'Lviv', 'Дніпро': 'Dnipro', 'Одеса': 'Odesa', 'Харків': 'Kharkiv', 'Вінниця': 'Vinnytsia', 'Полтава': 'Poltava', 'Житомир': 'Zhytomyr'}
def t(v):
    if not isinstance(v, str): return v
    if v in tr: return tr[v]
    m = re.fullmatch(r'м\. (\S+), (?:вул\.|просп\.) Вигадан\w+, (\d+)(?:, кв\. (\d+))?', v)
    if m: return f"{m[2]} Fictional St{f', apt {m[3]}' if m[3] else ''}, {city[m[1]]}"
    m = re.fullmatch(r'№ (\S+) від (\d\d)\.(\d\d)\.(\d{4})', v)
    if m: return f"No. {m[1]} of {['','Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][int(m[3])]} {m[2]}, {m[4]}"
    return v
f = R / '11-doc-generator/clients.xlsx'; wb = openpyxl.load_workbook(f)
for ws in wb:
    for row in ws.iter_rows(min_row=4):
        for c in row: c.value = t(c.value)
wb.save(f)

# ---- моніторинг ----
sub('05-uptime-monitor/demo/sites.demo.json', [('"lang": "uk"', '"lang": "en"'), ('"brand": "Обжар"', '"brand": "Obzhar"'), ('Стан сервісів', 'Service status'), ("Демо. Кав'ярня «Обжар» і її сервіси вигадані, історію за 90 днів згенеровано скриптом.", 'Demo. The Obzhar coffee shop and its services are fictional; the 90-day history is generated by a script.'),
    ('Сайт магазину', 'Online store'), ('API каталогу', 'Catalogue API'), ('Сторінка оплати', 'Checkout page'), ('Адмін-панель', 'Admin panel'), ('Зображення товарів', 'Product images')])
NM = [('Сайт магазину', 'Online store'), ('API каталогу', 'Catalogue API'), ('Сторінка оплати', 'Checkout page'), ('Адмін-панель', 'Admin panel'), ('Зображення товарів', 'Product images')]
sub('05-uptime-monitor/demo/seed_history.py', NM)

# ---- CRM: інтерфейс уже англійський, тут перекладено демо-дані (угоди, клієнти, задачі) ----
D = {}
def pairs(txt):
    for line in txt.strip().splitlines():
        a, b = line.split(' = '); D[a.strip()] = b.strip()
pairs('''
Стоматологія «Біла лілія» = White Lily Dental
Логістичний склад «Сім доріг» = Seven Roads Warehouse
Пекарня «Житній двір» = Rye Yard Bakery
Автосервіс «Гайка і ключ» = Nut & Wrench Auto
Нотаріальна контора Литвиненко = Lytvynenko Notary
Ветклініка «Добрий хвіст» = Good Tail Vet Clinic
Кав’ярня «Зерно і пара» = Bean & Steam Coffee
Фітнес-клуб «Пульс-7» = Pulse-7 Fitness
Друкарня «Літера» = Litera Print House
Юридична фірма «Право і справа» = Law & Case Legal
Бухгалтерське бюро «Баланс-Про» = Balance Pro Accounting
Готель «Тиха гавань» = Quiet Harbour Hotel
Хостел «Мандрівник» = Traveller Hostel
Будматеріали «Цегла+» = Brick+ Materials
Агенція нерухомості «Ключові метри» = Key Metres Realty
Мовна школа «Говори вільно» = Speak Freely School
Приватний садок «Сонячна галявина» = Sunny Meadow Nursery
Аптека на Липовій = Lime Street Pharmacy
Меблева фабрика «Дубова майстерня» = Oak Workshop Furniture
Сервісний центр «Ремонт за годину» = One Hour Repair
Студія дизайну «Пікселі» = Pixels Design Studio
Агрофірма «Зелений лан» = Green Field Farms
Медичний центр «Здорова родина» = Healthy Family Clinic
Оптика «Чіткий зір» = Clear Sight Optics
Квіткова база «Флора-Опт» = Flora Wholesale
Ресторан «Казан і жар» = Kazan & Fire Restaurant
Пральня «Чиста хвиля» = Clean Wave Laundry
Інтернет-магазин «Посилка за добу» = Parcel in a Day Shop
Ательє «Нитка» = Thread Atelier
Виробництво «ПласТех-Дніпро» = PlasTech Dnipro
Транспортна компанія «Вантаж-Захід» = Cargo West Transport
Автомийка «Блиск» = Shine Car Wash
Салон краси «Оксамит» = Velvet Beauty Salon
Ліцей «Перспектива» = Perspective Lyceum
Лабораторія «Аналіз-Експрес» = Express Analysis Lab
Ковбасний цех «Смак Полісся» = Polissia Taste Meats
Архітектурне бюро «Креслення» = Blueprint Architects
Ювелірна майстерня «Срібна нитка» = Silver Thread Jewellery
Склад-офіс «Схід-Логістик» = East Logistic Hub
Бізнес-центр «Пасаж» = Passage Business Centre
медицина = healthcare
склад = warehouse
виробництво = production
сервіс = services
офіс = office
рітейл = retail
освіта = education
Київ = Kyiv
Бровари = Brovary
Львів = Lviv
Дніпро = Dnipro
Вінниця = Vinnytsia
Харків = Kharkiv
Полтава = Poltava
Житомир = Zhytomyr
Одеса = Odesa
Черкаси = Cherkasy
Ірпінь = Irpin
Біла Церква = Bila Tserkva
Луцьк = Lutsk
Відеоспостереження для складу = Warehouse video surveillance
Відеонагляд для парковки = Parking lot cameras
Відеонагляд для торгової зали = Sales floor cameras
Налаштування VPN для офісу = Office VPN setup
Підключення філії через VPN = Branch office VPN link
Обслуговування серверів, річний договір = Server maintenance, annual contract
IT-підтримка, абонемент на рік = IT support, annual plan
Wi-Fi мережа на весь заклад = Wi-Fi for the whole venue
Гостьовий Wi-Fi для зали = Guest Wi-Fi for the hall
Кабельна мережа на 2 поверхи = Cabling for 2 floors
Серверна шафа та ДБЖ = Server rack and UPS
Резервне копіювання бухгалтерської бази = Accounting database backup
Корпоративна пошта на власному домені = Business email on own domain
Модернізація робочих місць, 12 ПК = Workstation upgrade, 12 PCs
Контроль доступу та домофонія = Access control and intercom
Аудит мережі та інформаційної безпеки = Network and security audit
Фаєрвол і сегментація мережі = Firewall and network segmentation
IP-телефонія для відділу продажів = IP telephony for the sales team
Мережеве сховище для архіву = Network storage for archives
Моніторинг серверів 24/7 = Server monitoring 24/7
Каси та мережа для нової точки = POS and network for a new shop
Перенесення серверів у нову серверну = Moving servers to a new room
Передзвонити щодо комерційної пропозиції = Call back about the quote
Уточнити кількість камер і місця монтажу = Confirm camera count and spots
Нагадати про оплату рахунку = Remind about the invoice
Підтвердити дату виїзду інженера = Confirm the engineer visit date
Обговорити продовження договору обслуговування = Discuss the contract renewal
Надіслати КП на відеонагляд = Send the camera quote
Надіслати договір на підпис = Send the contract to sign
Надіслати акт виконаних робіт = Send the completion certificate
Відповісти на питання щодо специфікації = Answer specification questions
Надіслати рахунок на передоплату = Send the prepayment invoice
Виїзд на об’єкт: замір кабельних трас = Site visit: measure cable routes
Зустріч з директором щодо кошторису = Meet the director about the estimate
Онлайн-демонстрація панелі моніторингу = Online demo of the monitoring panel
Огляд серверної перед монтажем = Inspect the server room
Приймання робіт з клієнтом на об’єкті = On-site handover with the client
Підготувати кошторис на обладнання = Prepare the equipment estimate
Узгодити з монтажниками дату робіт = Agree the work date with installers
Перевірити наявність комутаторів на складі = Check switches in stock
Оновити дані в картці клієнта = Update the client card
Підготувати схему розміщення камер = Prepare the camera layout
Дзвінок: обговорили кількість камер і місця встановлення. = Call: discussed camera count and placement.
Дзвінок: клієнт просить знижку на річне обслуговування. = Call: the client wants a discount on annual service.
Дзвінок: підтвердили дату виїзду інженера. = Call: confirmed the engineer visit date.
Дзвінок: уточнили, хто приймає роботи з боку клієнта. = Call: confirmed who signs off the work.
Дзвінок: клієнт скаржився на повільний Wi-Fi у залі. = Call: the client reported slow Wi-Fi in the hall.
Надіслано комерційну пропозицію (PDF, 3 варіанти). = Quote sent (PDF, 3 options).
Лист: уточнення щодо специфікації обладнання. = Email: equipment specification details.
Надіслано рахунок на передоплату 50%. = 50% prepayment invoice sent.
Отримали підписаний договір скан-копією. = Received a scan of the signed contract.
Надіслали звіт про стан серверів за місяць. = Sent the monthly server report.
Зустріч в офісі клієнта: огляд серверної. = Meeting at the client office: server room.
Виїзд на об’єкт, заміри приміщень. = Site visit, rooms measured.
Онлайн-зустріч: показали панель моніторингу. = Online meeting: showed the monitoring panel.
Зустріч з власником: погодили бюджет і терміни. = Met the owner: agreed budget and dates.
Клієнт порівнює нас з двома іншими підрядниками. = The client is comparing us with two others.
Бюджет погоджують до кінця місяця. = Budget approval by the end of the month.
Потрібен доступ у серверну лише в неробочий час. = Server room access after hours only.
Ключова особа у відпустці до наступного тижня. = The key contact is away until next week.
Олена = Olena
Коваль = Koval
Андрій = Andrii
Мельник = Melnyk
Ірина = Iryna
Бондар = Bondar
Тарас = Taras
Шевчук = Shevchuk
''')
p = R / '01-crm/index.html'; s = p.read_text(encoding='utf-8')
i = s.index("const managers = ["); j = s.index("return { v: 1, seededOn", i); j = s.index('\n', j); w = s[i:j]
for a, b in D.items(): w = w.replace(f"'{a}'", "'" + b.replace("'", "’") + "'")
s = (s[:i] + w + s[j:]).replace('brand-name">вузол<b>', 'brand-name">vuzol<b>').replace('brandish">вузол<', 'brandish">vuzol<')
p.write_text(s, encoding='utf-8')
print('CRM', len(re.findall(r"'[^'\n]*[А-Яа-яІіЇїЄє][^'\n]*'", w)), 'рядків лишилось українською (імена контактів, нотатки)')

# ---- збірка ----
def run(d, *cmd): subprocess.run([sys.executable, *cmd], cwd=R / d, check=True, stdout=subprocess.DEVNULL)
def office(f, out): subprocess.run(['soffice', '--headless', '--convert-to', 'pdf', '--outdir', str(out), str(f)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
run('03-telegram-bot', 'preview/make_preview.py')
run('10-excel-report', 'make_report.py', 'orders_raw.csv', 'report.xlsx')
run('11-doc-generator', 'generate.py', 'clients.xlsx', '--out', 'out_en')
run('06-log-analyzer', 'make_sample_logs.py')
run('06-log-analyzer', 'analyze.py', 'sample_logs/access.log*', '--auth', 'sample_logs/auth.log', '--blocklist', '--json', 'report.json', '--lang', 'en', '--out', 'examples_en')
run('07-headers-scanner', 'demo_server.py', '--scan', '--lang', 'en', '--out', 'examples_en')
run('05-uptime-monitor', 'demo/run_demo.py', '--color', 'never')

S = P / 'Скрины'; os.makedirs('src_en', exist_ok=True); os.makedirs('inv_en', exist_ok=True)
for f in glob.glob(str(S / 'Карточки EN' / '*.png')): Image.open(f).convert('RGB').resize((1400, 1050), Image.LANCZOS).save('src_en/card-' + os.path.basename(f)[:-4] + '.jpg', quality=93)
for n in range(101, 109): subprocess.run(['pdftoppm', '-r', '110', '-singlefile', '-jpeg', '-jpegopt', 'quality=93', glob.glob(str(R / f'11-doc-generator/out_en/Invoice_{n}_*.pdf'))[0], f'inv_en/{n}'], check=True)
office(R / '10-excel-report/report.xlsx', R)
for n in range(1, 30):
    if 'Sales report' in subprocess.run(['pdftotext', '-f', str(n), '-l', str(n), str(R / 'report.pdf'), '-'], capture_output=True, text=True).stdout: break
subprocess.run(['pdftoppm', '-r', '260', '-f', str(n), '-l', str(n), '-png', '-singlefile', str(R / 'report.pdf'), str(R / 'summary')], check=True)
m = Image.open(R / 'summary.png').convert('RGB'); x0, y0, x1, y1 = ImageChops.difference(m, Image.new('RGB', m.size, 'white')).getbbox()
m = m.crop((x0 + 2, y0 + 2, x0 + 2422, y1 - 2)); m = m.resize((1990, round(m.height * 1990 / m.width)), Image.LANCZOS)
bg = Image.new('RGB', (2090, 1250), m.getpixel((m.width - 3, 4))); bg.paste(m, (54, 46)); bg.save('src_en/excel-summary.jpg', quality=94)
print(len(os.listdir('src_en')), 'текстур,', len(os.listdir('inv_en')), 'рахунків')
