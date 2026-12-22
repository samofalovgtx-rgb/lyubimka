# Тексти карток: English (Freelancer.com)

## 01. Turnkey CRM system

Category: Web applications

Cover: Скрины/Карточки EN/01-crm.png

Vuzol, a CRM for the sales team of the fictional IT company Tykhyi Port. Demo project: the company, clients, managers and amounts are made up, and the data stays in the browser.

A deal board with mouse and touch drag-and-drop plus keyboard moves; stage totals update instantly. A client profile with contacts, deals, tasks and a history of calls and meetings. Tasks with due dates and Today and Overdue filters, and per-manager reports: deals won, revenue, win rate, average deal.

CSV export of clients and deals for Excel, and client import that checks every row. Admin and manager roles, Ukrainian and English, works on phones from 360 px. A single HTML file with no libraries; a production version would add a server, a database and real sign-in.

#crm #javascript #html #css #webapp

## 02. Cyber security landing page

Category: Landing pages

Cover: Скрины/Карточки EN/02-security-landing.png

A one-page site for a fictional company that protects small businesses. Demo project: the company, contacts and prices are made up.

The hero has a terminal that types out a website check. Below are a services table (what we do, what you get, how long), six process steps, three priced packages and an excerpt of a report with findings, where the client's name is hidden behind redaction bars.

The form validates the name, an email or Telegram username, the message and consent, then shows a confirmation. The UA/EN switch remembers the choice. The page is responsive from 360 px, works with the keyboard and uses no libraries.

#landingpage #html #css #javascript #responsive

## 03. Barbershop booking bot

Category: Telegram bots

Cover: Скрины/Карточки EN/03-telegram-bot.png

A Telegram bot for booking at a fictional barbershop. Demo project: the shop, barbers and address are made up.

Booking takes a few button steps: service with price and duration, barber, date, free time and confirmation, with Back and Cancel on every step. Free times come from opening hours, service length and existing bookings, and the slot is checked again before saving, so two clients can't book the same time.

It has "My bookings" with cancellation, a reminder 2 hours before the visit, owner notifications for new and cancelled bookings, and a /today command. 76 automated tests, including the full booking flow against a fake Telegram API.

#telegrambot #python #aiogram #sqlite #automation

## 04. Price scraper with a change report

Category: Web scraping

Cover: Скрины/Карточки EN/04-price-scraper.png

A Python script that reads a shop page from a URL or a saved file and collects the SKU, name, category, price and stock of every product. Demo project: the shop is fictional and the scraping runs on its demo page.

Each run adds a price snapshot to the history. The Changes sheet compares with the previous run: price up or down, new and removed products, sold out and back in stock. Difference and percent are Excel formulas.

It adapts to another site by changing a few CSS selectors. If the page can't be opened, no products are found or the file is open in Excel, it prints a clear message.

#webscraping #python #beautifulsoup #excel #pricemonitoring

## 05. Uptime monitor with alerts

Category: Monitoring & automation

Cover: Скрины/Карточки EN/05-uptime-monitor.png

A Python script that watches the websites and APIs of the fictional service Obzhar. Demo project: the services run locally, the 90-day history is generated, and Telegram is mocked in the tests.

Concurrent checks: status code, response time, required text on the page, TLS certificate expiry. A service is marked down after several failures in a row; when it recovers, a second message gives the downtime.

The status page shows uptime for 24 hours, 7 and 90 days, a response-time chart and an incident list. The script runs as a loop or on a schedule (Task Scheduler, systemd, cron). 81 automated tests.

#monitoring #python #telegram #sqlite #uptime

## 06. Web server log analyzer

Category: Security & administration

Cover: Скрины/Карточки EN/06-log-analyzer.png

logsift reads nginx and Apache logs, including rotated .gz files, plus the SSH auth.log. Demo project: the logs are generated, every IP comes from documentation ranges, and the site is fictional.

It detects SSH and login-form password guessing, probes for sensitive paths (/.env, /.git, /wp-login.php), known scanner user agents and request spikes against the normal level. An incident becomes critical when a scanner got a 200 on /.git or /.env, meaning the file is actually exposed.

The output is a terminal summary, an HTML report with charts, a CSV of IPs and a draft nginx/ipset blocklist with a reminder to review it before blocking. No third-party libraries, runs on Windows and Linux, 56 automated tests.

#logs #python #security #nginx #ssh

## 07. Security headers scanner

Category: Security & administration

Cover: Скрины/Карточки EN/07-headers-scanner.png

hdrscan checks HTTPS and the HTTP-to-HTTPS redirect, HSTS, Content-Security-Policy, clickjacking protection, X-Content-Type-Options, Referrer-Policy, Permissions-Policy, cookie flags and version disclosure. Demo project: the example scans two local test sites, one with a bad and one with a good configuration.

Each check gets points and the site gets a grade from A to F. The CSP is parsed directive by directive and weak spots are explained in plain words. Every problem comes with a ready snippet for nginx and Apache.

The output is a terminal table, an HTML report and JSON for CI; --fail-under fails the build when the grade drops. The tool only makes ordinary requests and is meant for sites you own or are allowed to test. 90 automated tests against local servers.

#security #python #siteaudit #nginx #csp

## 08. Encrypted notes in the browser

Category: Web applications

Cover: Скрины/Карточки EN/08-vault.png

A notes vault in a single HTML file: everything is encrypted in the browser and nothing is sent to a server. Demo project: the sample notes are made up.

The key is derived from the master password with PBKDF2-SHA-256 (600,000 iterations, random salt), and notes are encrypted with AES-GCM 256 with a new IV on every save. It has auto-lock after inactivity, manual lock, and encrypted export and import.

Notes have tags, search and pinning, and a delete can be undone. The password and passphrase generator shows entropy. The vault protects against someone who copies the browser data; it does not protect against malware on the computer, and a forgotten master password cannot be recovered.

#encryption #javascript #webcrypto #security #html

## 09. Café chain sales dashboard

Category: Dashboards

Cover: Скрины/Карточки EN/09-dashboard.png

A sales analytics dashboard for a fictional chain of three coffee shops. Demo project: the locations and 360 days of data are generated.

KPIs with change vs the previous period, a daily revenue chart, a location comparison, the top 8 products and a heatmap of orders by weekday and hour. Period and location filters update every chart and the table together.

Every chart has a table view, and the filtered data exports to CSV. Charts are plain SVG with no libraries; there is a dark theme and keyboard navigation.

#dashboard #analytics #javascript #svg #dataviz

## 10. Excel report in one run

Category: Data processing

Cover: Скрины/Карточки EN/10-excel-report.png

A Python script that turns an online shop's order export into a ready Excel report. Demo project: the data is generated.

The export has the usual problems: three date formats and an impossible date, amounts with currency signs and decimal commas, the same product name in different cases, 14 duplicates and empty rows. The script fixes all of that and lists the rows it couldn't read, with the reason, on a separate sheet.

The report has revenue, average order value, cancellation rate, tables by month and category, the top 5 products and two charts. Everything is formula-based, so the report recalculates when the data changes.

#python #excel #openpyxl #automation #dataprocessing

## 11. Bulk invoices from Excel

Category: Automation

Cover: Скрины/Карточки EN/11-invoices.png

A Python script for a sole trader or a small studio: clients and services live in Excel, and invoices are created automatically, one per client, as Word and PDF. Demo project: the seller, clients and bank details are made up.

Each invoice has a number and date, both parties' details, a services table, a no-VAT total and the amount written out in Ukrainian words with correct grammar. The amount-in-words function is covered by unit tests.

It also builds an Excel registry of all invoices with links to the files and formula-based totals. If the input has a mistake, the script stops and names the sheet and row.

#python #automation #documents #excel #word #pdf
