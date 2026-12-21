# Моніторинг сайтів з алертами в Telegram

Скрипт на Python, який регулярно перевіряє список сайтів і API, записує результати в SQLite,
надсилає сповіщення в Telegram, коли сервіс перестав відповідати і коли запрацював знову,
та збирає статичну сторінку статусу `status.html` з аптаймом за 24 години, 7 і 90 днів.

![Сторінка статусу](../screenshots/uptime-status.png)

| Консоль під час демо | Сповіщення в чаті |
|---|---|
| ![Вивід у терміналі](../screenshots/uptime-terminal.png) | ![Тексти сповіщень](../screenshots/uptime-alert.png) |

Усі сервіси в прикладах вигадані: кав'ярня «Обжар» на доменах `*.example.com`, а в демо на `localhost`.

## Що вміє

- Перевіряє всі сервіси паралельно (asyncio + aiohttp): код відповіді, час відповіді, наявність потрібного тексту на сторінці.
- Стежить за TLS-сертифікатом і попереджає за N днів до закінчення (раз на добу, без спаму).
- Вважає сервіс «не працює» лише після K невдалих перевірок поспіль, щоб одиночний збій мережі не будив вас уночі.
- Надсилає в Telegram два повідомлення на інцидент: коли сервіс упав (що сталося і з якого часу) і коли піднявся (скільки тривав простій). Ті самі тексти друкує в консоль.
- Зберігає кожну перевірку та інциденти в SQLite; стан переживає перезапуск, тож працює і з планувальником (`--once`).
- Генерує одну HTML-сторінку без зовнішніх скриптів: загальний статус, смужка з 90 днів з підказками, графік часу відповіді за добу, список інцидентів, таблиця по днях для читачів екрана.

## Швидкий старт: демо без інтернету

Демо піднімає локальні «сервіси» кав'ярні, заповнює базу історією за 90 днів і запускає моніторинг
на 35 секунд. За цей час API на кілька секунд стає повільним, сторінка оплати падає і піднімається.

```bash
pip install -r requirements-dev.txt
python demo/run_demo.py
```

Потім відкрийте `demo/status.html` у браузері. Telegram у демо вимкнено, сповіщення друкуються в консоль.

Те саме вручну, у трьох терміналах:

```bash
python demo/demo_server.py                     # 1: сервіси на localhost:8765 і :8766
python demo/seed_history.py                    # 2: історія за 90 днів у demo/demo.db
python monitor.py --config demo/sites.demo.json --db demo/demo.db --status-page demo/status.html
python demo/flip.py checkout down              # 3: зламати сторінку оплати
python demo/flip.py checkout up                #    і полагодити
```

Режими для `flip.py`: `up`, `down` (503), `error` (500), `slow` (1,8 с), `timeout` (10 с), `wrong` (200, але без потрібного тексту).
Сервіси: `shop`, `api`, `checkout`, `admin`, `img`. Те саме можна перемикати в браузері: http://localhost:8765/_demo/

## Встановлення

Потрібен Python 3.10 або новіший.

**Windows** (PowerShell або cmd):

```bat
cd uptime-monitor
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
notepad .env
python monitor.py --once
```

**Linux / macOS**:

```bash
cd uptime-monitor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env
python monitor.py --once
```

## Бот у Telegram: токен і chat id

1. Відкрийте в Telegram [@BotFather](https://t.me/BotFather) і надішліть `/newbot`.
2. Введіть назву бота (будь-яку) і username, що закінчується на `bot`, наприклад `obzhar_status_bot`.
3. BotFather відповість токеном вигляду `1234567890:AAH...`. Вставте його в `.env` як `TELEGRAM_BOT_TOKEN`. Токен нікому не показуйте: з ним будь-хто може писати від імені бота.
4. Знайдіть свого бота за username і натисніть **Start** (або надішліть будь-яке повідомлення). Без цього бот не має права писати вам першим.
5. Відкрийте в браузері `https://api.telegram.org/bot<ТОКЕН>/getUpdates`, підставивши свій токен.
   У відповіді знайдіть `"chat":{"id":123456789,...}`. Це число і є `TELEGRAM_CHAT_ID`.
   Якщо бачите порожній `"result":[]`, надішліть боту ще одне повідомлення й оновіть сторінку.
6. Для групи: додайте бота в групу, напишіть у групі повідомлення, яке згадує бота (`@obzhar_status_bot тест`), і знову відкрийте `getUpdates`. Id групи від'ємний і зазвичай починається з `-100`.

Файл `.env`:

```ini
TELEGRAM_BOT_TOKEN=1234567890:AAH...
TELEGRAM_CHAT_ID=123456789
```

Замість файлу можна задати ці дві змінні середовища. При старті монітор пише, чи увімкнено Telegram і куди надсилатиме.
Якщо надіслати не вдалося (немає мережі, неправильний токен), монітор пише помилку в консоль і працює далі.

## Список сервісів

`sites.json` (або `sites.yaml`, якщо встановлено `pyyaml`):

```json
{
  "lang": "uk",
  "timezone": "Europe/Kyiv",
  "page": { "brand": "Обжар", "title": "Стан сервісів" },
  "defaults": { "interval": 60, "timeout": 10, "fail_threshold": 3, "cert_warn_days": 14 },
  "services": [
    { "name": "Сайт магазину", "url": "https://shop.example.com/", "keyword": "Кава свіжого обсмаження" },
    { "name": "Адмін-панель", "url": "https://admin.example.com/login", "expected_status": [200, 401], "interval": 300 }
  ]
}
```

| Поле | Що означає | За замовчуванням |
|---|---|---|
| `name` | назва в сповіщеннях і на сторінці | обов'язкове |
| `url` | адреса, `http://` або `https://` | обов'язкове |
| `expected_status` | код відповіді або список кодів, які вважаються нормою | `200` |
| `keyword` | текст, який має бути у відповіді (з урахуванням регістру) | немає |
| `timeout` | скільки секунд чекати відповідь | `10` |
| `interval` | секунд між перевірками в режимі циклу | `60` |
| `fail_threshold` | скільки невдалих перевірок поспіль означає «не працює» | `3` |
| `cert_warn_days` | за скільки днів попереджати про сертифікат; `0` вимикає | `14` |
| `ca_file` | свій кореневий сертифікат для внутрішніх сайтів (шлях відносно конфігу) | системні |

`lang`: `uk` або `en`, мова сповіщень, консолі і сторінки статусу. `timezone`: у якому часовому поясі показувати час.
Помилки в конфігу (немає `url`, неправильний код, зламаний JSON) монітор показує одразу при старті, з назвою або номером сервісу.

## Запуск

```bash
python monitor.py                                   # цикл: кожен сервіс зі своїм інтервалом
python monitor.py --status-page status.html         # і перезбирати сторінку статусу щохвилини
python monitor.py --once                            # одна перевірка всіх сервісів (для планувальника)
python make_status_page.py --out status.html        # зібрати сторінку з бази окремо
```

| Прапорець | Що робить |
|---|---|
| `--config FILE` | файл зі списком сервісів (`sites.json`) |
| `--db FILE` | база SQLite (`monitor.db`) |
| `--env FILE` | файл з токеном і chat id (`.env`) |
| `--once` | перевірити все один раз і вийти; код виходу 1, якщо хоч одна перевірка невдала |
| `--status-page FILE` | також писати сторінку статусу у FILE |
| `--page-every SEC` | як часто перезбирати сторінку в режимі циклу (60) |
| `--no-telegram` | лише консоль, нічого не надсилати |
| `--quiet` | друкувати тільки сповіщення, без рядка на кожну перевірку |
| `--color auto/always/never` | кольори в консолі |

Сторінку статусу можна викласти на будь-який статичний хостинг або віддавати nginx: це один HTML-файл.

## Запуск за розкладом

Стан (скільки невдач поспіль, відкриті інциденти, коли востаннє попереджали про сертифікат) зберігається в базі,
тому `--once` можна запускати планувальником. При запуску щохвилини і `fail_threshold: 3` сповіщення прийде через
2–3 хвилини після падіння. У режимі `--once` поле `interval` не діє: кожен запуск перевіряє всі сервіси.

### Windows: Планувальник завдань

Командою в cmd (замініть шлях на свій; лапки потрібні, якщо в шляху є пробіли):

```bat
schtasks /Create /TN "Uptime monitor" /SC MINUTE /MO 1 /TR "\"C:\uptime-monitor\.venv\Scripts\pythonw.exe\" \"C:\uptime-monitor\monitor.py\" --once --status-page \"C:\uptime-monitor\status.html\""
```

`pythonw.exe` запускає скрипт без чорного вікна. Або через інтерфейс: «Планувальник завдань» → «Створити завдання»
→ вкладка «Тригери»: щодня, повторювати кожну 1 хвилину безстроково → вкладка «Дії»: програма
`C:\uptime-monitor\.venv\Scripts\pythonw.exe`, аргументи `monitor.py --once --status-page status.html`,
робоча папка `C:\uptime-monitor`. Щоб завдання працювало й без входу в систему, увімкніть
«Виконувати незалежно від входу користувача».

### Linux: systemd

Варіант 1, постійний процес (рекомендовано на сервері). `/etc/systemd/system/uptime-monitor.service`:

```ini
[Unit]
Description=Uptime monitor
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=/opt/uptime-monitor
ExecStart=/opt/uptime-monitor/.venv/bin/python monitor.py --quiet --status-page /var/www/status/index.html
Restart=always
RestartSec=10
User=uptime

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now uptime-monitor
journalctl -u uptime-monitor -f          # журнал
```

Варіант 2, таймер з `--once`. `uptime-check.service`:

```ini
[Unit]
Description=Uptime check (one pass)

[Service]
Type=oneshot
WorkingDirectory=/opt/uptime-monitor
ExecStart=/opt/uptime-monitor/.venv/bin/python monitor.py --once --quiet --status-page /var/www/status/index.html
# код 1 означає «є невдалі перевірки», а не збій самого скрипта
SuccessExitStatus=1
User=uptime
```

`uptime-check.timer`:

```ini
[Unit]
Description=Run uptime check every minute

[Timer]
OnBootSec=1min
OnUnitActiveSec=1min
AccuracySec=5s

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl enable --now uptime-check.timer
systemctl list-timers uptime-check.timer
```

### Linux / macOS: cron

```cron
* * * * * cd /opt/uptime-monitor && .venv/bin/python monitor.py --once --quiet --status-page /var/www/status/index.html >> monitor.log 2>&1
```

## Як це працює

- Кожна перевірка дає `ok` або помилку: неправильний код, немає тексту, тайм-аут, помилка з'єднання чи TLS.
- Невдача збільшує лічильник `[1/3]`, `[2/3]`. На K-й невдачі поспіль сервіс стає «не працює», відкривається інцидент
  і йде сповіщення з часом першої невдалої перевірки. Поки сервіс лежить, повторних сповіщень немає.
- Перша успішна перевірка закриває інцидент і надсилає сповіщення з тривалістю простою та останньою помилкою.
- Сертифікат перевіряється для `https://` сервісів раз на 12 годин; попередження надсилається не частіше разу на добу.
- Аптайм рахується як частка успішних перевірок за період. Колір дня на смужці: зелений, якщо простою не було;
  жовтий, якщо був збій до 30 хвилин або аптайм нижче 99,5%; червоний, якщо простій від 30 хвилин або аптайм нижче 97%.

## Тести

```bash
pip install -r requirements-dev.txt
python -m pytest
```

62 тести: машина станів (поріг, відновлення, без повторних алертів), перевірка тексту і кодів на локальному
HTTP/HTTPS-сервері, дати сертифіката, розрахунок аптайму і тривалостей, точні тексти сповіщень українською
та англійською, надсилання в Telegram через підмінену функцію (жодного справжнього запиту), сторінка статусу.

## Обмеження

- Перевіряється тільки HTTP(S). Ping, TCP-порти, DNS, перевірки з кількох країн не підтримуються.
- Пошук тексту чутливий до регістру і дивиться на перші 2 МБ відповіді.
- Аптайм рахується за перевірками, а не за секундами: при інтервалі 60 с простій коротший за хвилину може не потрапити в статистику.
- Сертифікат перевіряється, лише коли сервіс відповідає; самопідписані сертифікати потребують `ca_file`.
- Один процес і одна SQLite-база на машину. Якщо впаде сама машина з монітором, сповіщень не буде: для важливих сервісів варто мати другий, незалежний монітор.
- Повідомлення в Telegram надсилаються простим текстом, без кнопок і без підтвердження «я бачу».
- Сторінка статусу статична: вона оновлюється, коли монітор її перезбирає, а не в реальному часі.

## Структура

```
monitor.py            запуск: цикл або --once
make_status_page.py   зібрати status.html з бази
sites.json            приклад конфігу
uptime/               код: перевірки, стан, база, сповіщення, сторінка
demo/                 локальні сервіси, історія за 90 днів, сценарій демо
tests/                pytest
```
