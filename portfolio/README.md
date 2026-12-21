# Портфоліо: демо-проєкти

Три невеликі роботи для профілю на біржах фрилансу. Усі три є демо-проєктами: бізнеси, учні й замовлення вигадані.

| Папка | Що це | Скріншоти |
|---|---|---|
| `velo-landing/` | Лендинг веломайстерні «Спиця» | `screenshots/1-landing-desktop.png`, `screenshots/2-landing-mobile.png` |
| `tutor-app/` | Мінізастосунок «Уроки» для репетитора | `screenshots/3-app-desktop.png`, `screenshots/4-app-mobile.png` |
| `excel-report/` | Python-скрипт: звіт Excel з вигрузки замовлень | `screenshots/5-excel-before-after.png` |

Сайт і застосунок відкриваються простим подвійним кліком по `index.html`, сервер не потрібен.

## Описи для портфоліо

### 1. Лендинг веломайстерні

**UA.** Односторінковий сайт для веломайстерні: послуги з цінами, кроки роботи, форма запису з перевіркою полів і перемикач мови UA/EN. Сайт адаптований під телефон і працює без сторонніх бібліотек. Демо-проєкт, майстерня вигадана.
Технології: HTML, CSS, JavaScript.

**EN.** A one-page website for a bike repair shop: services and prices, how it works, a booking form with field validation, and a UA/EN language switch. It works on phones and uses no third-party libraries. Demo project; the workshop is fictional.
Tech: HTML, CSS, JavaScript.

### 2. Мінізастосунок «Уроки»

**UA.** Облік уроків і оплат для репетитора: урок додається за кілька секунд, видно, хто і скільки ще винен, скільки зароблено за місяць і по тижнях. Можна вивантажити місяць у CSV для Excel. Дані зберігаються в браузері, на телефоні все працює так само. Демо-проєкт, учні вигадані.
Технології: HTML, CSS, JavaScript, localStorage.

**EN.** A lesson and payment tracker for a private tutor: add a lesson in seconds, see who still owes what, and how much you earned this month and each week. A month can be exported to CSV for Excel. Data stays in the browser, and it works the same on a phone. Demo project; the students are fictional.
Tech: HTML, CSS, JavaScript, localStorage.

### 3. Звіт Excel з «брудної» вигрузки замовлень

**UA.** Python-скрипт бере вигрузку замовлень інтернет-магазину з типовими проблемами (три формати дат, суми з «грн» і «₴», дублікати, назви товарів у різному регістрі) і за один запуск робить звіт Excel. У звіті є зведення на формулах, виручка по місяцях і категоріях, топ-5 товарів, дві діаграми та окремий лист із переліком виправлень і рядками, які не вдалося прочитати. Демо-дані згенеровані.
Технології: Python, openpyxl, Excel.

**EN.** A Python script that takes a messy online-shop order export (three date formats, amounts with "грн" and "₴", duplicates, product names in mixed case) and builds an Excel report in one run. The report has a formula-based summary, revenue by month and category, the top 5 products, two charts, and a separate sheet listing every fix and the rows that couldn't be read. Demo data is generated.
Tech: Python, openpyxl, Excel.
