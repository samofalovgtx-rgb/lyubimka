#!/usr/bin/env python3
"""Generate realistic sample logs for a fictional shop, kvitka-shop.example.

Only documentation address ranges are used (RFC 5737: 192.0.2.0/24, 198.51.100.0/24,
203.0.113.0/24 and RFC 3849: 2001:db8::/32), so the samples never point at a real host.

Planted incidents:
  * SSH password brute force from 203.0.113.66 (auth.log, day 2, night)
  * path scanner 192.0.2.147 with a browser-like User-Agent (day 1, afternoon)
  * path scanner 2001:db8:bad:7::17 using nuclei, which finds an exposed /.git (day 3, night)
  * traffic spike from 198.51.100.23-25 hammering search (day 4, late morning)

Usage:  python make_sample_logs.py [--out sample_logs] [--seed 42] [--days 4] [--start 2026-12-14]
"""
from __future__ import annotations

import argparse
import gzip
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=2))
SITE = "https://kvitka-shop.example"
HOST = "web-01"
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

BROWSERS = [
    (30, "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    (22, "Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"),
    (14, "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"),
    (8, "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0"),
    (7, "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"),
    (6, "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15"),
    (5, "Mozilla/5.0 (Linux; Android 13; SAMSUNG SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36"),
    (4, "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
]
CRAWLERS = [
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
    "Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)",
]
PRODUCTS = ["troyanda-chervona", "tulpany-miks", "pivonii-rozhevi", "khryzantemy-bili", "orkhideia-falenopsys",
            "bukiet-ranok", "bukiet-osinnii", "bukiet-nizhnist", "monstera-deliciosa", "sansevieriia",
            "fikus-lirovydnyi", "kaktus-mini", "lavanda-v-horshchyku", "hortenziia-blakytna", "eustoma-bila",
            "gerbery-yaskravi", "kala-bila", "khlorofitum", "zamiokulkas", "spatyfilum", "bukiet-sviatkovyi",
            "kompozytsiia-v-koshyku", "lilii-tihrovi", "romashky-polovi", "astry-fioletovi", "nartsysy-zhovti",
            "iris-synii", "bukiet-dlia-mamy", "mini-troiandy", "suhotsvity-boho"]
CATEGORIES = ["bouquets", "roses", "tulips", "plants", "gifts", "wedding"]
BLOG = ["yak-doglyadaty-za-orkhideieiu", "kvity-do-dnia-narodzhennia", "sezonni-kvity-hrudnia", "yak-prodovzhyty-zhyttia-bukieta"]
SEARCH = ["троянди", "тюльпани", "букет", "орхідея", "кактус", "доставка", "монстера", "півонії", "подарунок", "кошик"]

SENSITIVE_NOISE = ["/.env", "/wp-login.php", "/wp-admin/setup-config.php", "/.git/config", "/phpmyadmin/",
                   "/xmlrpc.php", "/admin/", "/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php", "/boaform/admin/formLogin"]
SCAN1_PATHS = [
    "/.env", "/.env.bak", "/.env.local", "/.env.production", "/.env.old", "/.git/config", "/.git/HEAD", "/.gitignore",
    "/.svn/entries", "/.hg/hgrc", "/.DS_Store", "/.htaccess", "/.htpasswd", "/.aws/credentials", "/.ssh/id_rsa",
    "/wp-login.php", "/wp-admin/", "/wp-admin/install.php", "/wp-config.php", "/wp-config.php.bak", "/wp-config.old",
    "/xmlrpc.php", "/wp-content/debug.log", "/phpmyadmin/", "/phpMyAdmin/", "/pma/", "/myadmin/", "/adminer.php",
    "/admin/", "/admin.php", "/admin/login", "/administrator/", "/manager/html", "/config.php", "/config.json",
    "/config.yml", "/configuration.php", "/settings.py", "/backup/", "/backup.zip", "/backup.tar.gz", "/site.zip",
    "/www.zip", "/db.sql", "/dump.sql", "/database.sql", "/data.sql", "/.bash_history", "/server-status",
    "/server-info", "/phpinfo.php", "/info.php", "/test.php", "/shell.php", "/cgi-bin/test.cgi",
    "/vendor/phpunit/phpunit/src/Util/PHP/eval-stdin.php", "/actuator/env", "/actuator/health", "/console/",
    "/solr/admin/", "/jenkins/login", "/telescope/requests", "/_profiler/phpinfo", "/.vscode/sftp.json",
    "/.idea/workspace.xml", "/owa/auth/logon.aspx", "/autodiscover/autodiscover.xml", "/remote/login",
]


def weighted(rng: random.Random, pairs):
    total = sum(w for w, _ in pairs)
    x = rng.uniform(0, total)
    for w, v in pairs:
        x -= w
        if x <= 0:
            return v
    return pairs[-1][1]


def access_line(ip: str, t: datetime, method: str, target: str, status: int, size: int, ref: str, ua: str) -> str:
    ts = f"{t.day:02d}/{MON[t.month - 1]}/{t.year}:{t:%H:%M:%S} +0200"
    size_s = "-" if size == 0 and status in (304, 204) else str(size)
    return f'{ip} - - [{ts}] "{method} {target} HTTP/1.1" {status} {size_s} "{ref}" "{ua}"'


def syslog_line(t: datetime, prog: str, pid: int, msg: str) -> str:
    return f"{MON[t.month - 1]} {t.day:2d} {t:%H:%M:%S} {HOST} {prog}[{pid}]: {msg}"


def traffic_shape(hour: float) -> float:
    """Relative visits by hour of day: quiet nights, lunch bump, evening peak."""
    night = 0.12
    lunch = 0.55 * math.exp(-((hour - 13.0) ** 2) / 4.0)
    evening = 1.0 * math.exp(-((hour - 20.0) ** 2) / 6.0)
    morning = 0.35 * math.exp(-((hour - 9.5) ** 2) / 3.0)
    return night + lunch + evening + morning


class Generator:
    def __init__(self, seed: int, start: datetime, days: int):
        self.rng = random.Random(seed)
        self.start = start
        self.days = days
        self.access: list[tuple[datetime, str]] = []
        self.auth: list[tuple[datetime, str]] = []
        r = self.rng
        reserved = {"192.0.2.147", "203.0.113.66", "198.51.100.23", "198.51.100.24", "198.51.100.25",
                    "198.51.100.10", "198.51.100.200"}
        v4 = [f"{net}.{i}" for net in ("192.0.2", "198.51.100", "203.0.113") for i in range(1, 255)]
        v4 = [ip for ip in v4 if ip not in reserved]
        v6 = [f"2001:db8:{r.randrange(0x1000, 0xffff):x}:{r.randrange(0, 0xffff):x}::{r.randrange(1, 0xfff):x}"
              for _ in range(180)]
        self.visitors = v4 + v6
        self.visitor_weights = [r.paretovariate(1.6) for _ in self.visitors]
        self.pid = 20000

    def next_pid(self) -> int:
        self.pid += self.rng.randint(1, 40)
        return self.pid

    # ---------- normal web traffic ----------
    def session(self, t: datetime) -> None:
        r = self.rng
        ip = r.choices(self.visitors, weights=self.visitor_weights)[0]
        ua = weighted(r, BROWSERS)
        first = True
        ref = r.choice(["https://www.google.com/", "https://www.google.com/", "-", "-", "https://www.instagram.com/",
                        "https://www.facebook.com/"])
        pages = max(1, int(r.expovariate(1 / 3.2)))
        for _ in range(min(pages, 14)):
            page = self.pick_page(first)
            status, size = 200, r.randint(9_000, 38_000)
            method = "GET"
            if page.startswith("/product/") and r.random() < 0.012:
                page, status, size = "/product/" + r.choice(["bukiet-litnii", "tulpan-chornyi", "old-item"]), 404, 1_312
            elif page == "/catalog/" :
                status, size = 301, 169
            elif page == "/checkout" and r.random() < 0.004:
                status, size = 500, 597
            self.access.append((t, access_line(ip, t, method, page, status, size, ref, ua)))
            # static assets: full download on the first page, revalidation afterwards
            for asset, asset_size in self.assets(page, first):
                at = t + timedelta(milliseconds=r.randint(40, 900))
                code = 200 if first or r.random() < 0.15 else 304
                self.access.append((at, access_line(ip, at, "GET", asset, code, asset_size if code == 200 else 0,
                                                    SITE + page, ua)))
            if page.startswith("/product/") and r.random() < 0.22:
                at = t + timedelta(seconds=r.randint(5, 40))
                self.access.append((at, access_line(ip, at, "POST", "/api/cart", 200, r.randint(180, 420), SITE + page, ua)))
            if page == "/login" and r.random() < 0.8:
                at = t + timedelta(seconds=r.randint(8, 30))
                ok = r.random() > 0.18
                self.access.append((at, access_line(ip, at, "POST", "/login", 302 if ok else 401,
                                                    0 if ok else 2_140, SITE + "/login", ua)))
            ref = SITE + page.split("?")[0]
            first = False
            t += timedelta(seconds=r.randint(8, 95))

    def pick_page(self, first: bool) -> str:
        r = self.rng
        roll = r.random()
        if first and roll < 0.45:
            return "/"
        if roll < 0.30:
            return "/product/" + r.choice(PRODUCTS)
        if roll < 0.50:
            return "/catalog/" + r.choice(CATEGORIES) + ("?page=2" if r.random() < 0.2 else "")
        if roll < 0.58:
            return "/search?q=" + "%D0" + r.choice(["%B1%D1%83%D0%BA%D0%B5%D1%82", "%BE%D1%80%D1%85%D1%96%D0%B4%D0%B5%D1%8F",
                                                     "%BA%D0%B0%D0%BA%D1%82%D1%83%D1%81", "%B4%D0%BE%D1%81%D1%82%D0%B0%D0%B2%D0%BA%D0%B0"])
        if roll < 0.64:
            return "/cart"
        if roll < 0.67:
            return "/checkout"
        if roll < 0.72:
            return "/delivery"
        if roll < 0.75:
            return "/contacts"
        if roll < 0.78:
            return "/about"
        if roll < 0.84:
            return "/blog/" + r.choice(BLOG)
        if roll < 0.86:
            return "/login"
        if roll < 0.87:
            return "/catalog/"
        return "/"

    def assets(self, page: str, first: bool):
        r = self.rng
        out = []
        if first:
            out += [("/static/css/main.3f9a1c.css", 48_212), ("/static/js/app.81c2e7.js", 121_904),
                    ("/static/img/logo.svg", 6_380)]
            if r.random() < 0.6:
                out.append(("/favicon.ico", 4_286))
        if page.startswith("/product/"):
            slug = page.split("/")[2]
            out.append((f"/static/img/products/{slug}.webp", r.randint(38_000, 142_000)))
        elif page.startswith("/catalog/") or page == "/":
            for slug in r.sample(PRODUCTS, k=r.randint(3, 6)):
                out.append((f"/static/img/products/{slug}-thumb.webp", r.randint(9_000, 24_000)))
        return out

    def web_background(self) -> None:
        r = self.rng
        minutes = self.days * 1440
        for m in range(minutes):
            t0 = self.start + timedelta(minutes=m)
            hour = t0.hour + t0.minute / 60
            rate = 1.6 * traffic_shape(hour) * (1.08 if t0.weekday() >= 5 else 1.0)
            n = self.poisson(rate)
            for _ in range(n):
                self.session(t0 + timedelta(seconds=r.uniform(0, 59.9)))
            if m % 5 == 0:  # uptime monitor
                self.access.append((t0, access_line("198.51.100.200", t0 + timedelta(seconds=3), "HEAD", "/", 200, 0, "-",
                                                    "Mozilla/5.0+(compatible; UptimeRobot/2.0; http://www.uptimerobot.com/)")))
            if r.random() < 0.045:  # search engine crawlers
                ip = r.choice(["198.51.100.66", "198.51.100.67", "192.0.2.80"])
                path = r.choice(["/robots.txt", "/sitemap.xml", "/product/" + r.choice(PRODUCTS), "/catalog/" + r.choice(CATEGORIES)])
                self.access.append((t0, access_line(ip, t0 + timedelta(seconds=r.randint(0, 59)), "GET", path, 200,
                                                    r.randint(800, 30_000), "-", r.choice(CRAWLERS))))
        # the internet's background noise: lots of IPs probing one or two paths each
        for _ in range(55):
            ip = r.choice(self.visitors)
            t = self.start + timedelta(seconds=r.uniform(0, self.days * 86400 - 600))
            ua = r.choice(["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
                           "-", "curl/8.5.0", "Go-http-client/1.1"])
            for path in r.sample(SENSITIVE_NOISE, k=r.randint(1, 3)):
                t += timedelta(seconds=r.randint(1, 5))
                self.access.append((t, access_line(ip, t, "GET", path, 404, 1_312, "-", ua)))

    def poisson(self, lam: float) -> int:
        r, L, k, p = self.rng, math.exp(-lam), 0, 1.0
        while True:
            p *= r.random()
            if p <= L:
                return k
            k += 1

    # ---------- planted incidents ----------
    def scanner_one(self) -> None:
        r = self.rng
        ip, ua = "192.0.2.147", BROWSERS[0][1]
        t = self.start + timedelta(days=0, hours=14, minutes=22, seconds=7)
        paths = SCAN1_PATHS[:]
        r.shuffle(paths)
        for path in paths + [p + "~" for p in r.sample(SCAN1_PATHS, 40)] + [p.upper() for p in r.sample(SCAN1_PATHS, 30)]:
            t += timedelta(milliseconds=r.randint(600, 4200))
            status = 403 if path in ("/.htaccess", "/.htpasswd", "/server-status") else 404
            self.access.append((t, access_line(ip, t, "GET", path, status, 1_312 if status == 404 else 548, "-", ua)))
        self.access.append((t, access_line(ip, t, "GET", "/", 200, 31_204, "-", ua)))

    def scanner_two(self) -> None:
        r = self.rng
        ip = "2001:db8:bad:7::17"
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0 Safari/537.36 Nuclei - Open-source project (github.com/projectdiscovery/nuclei)"
        t = self.start + timedelta(days=2, hours=2, minutes=5, seconds=41)
        targets = SCAN1_PATHS * 3 + [f"/{x}/{y}" for x in ("api", "v1", "admin", "old", "dev", "staging")
                                     for y in (".env", "config.json", "debug", "swagger.json", "graphql")]
        r.shuffle(targets)
        for path in targets:
            t += timedelta(milliseconds=r.randint(150, 2600))
            if path in ("/.git/HEAD", "/.git/config"):
                status, size = 200, (23 if path.endswith("HEAD") else 262)
            else:
                status, size = 404, 1_312
            self.access.append((t, access_line(ip, t, "GET", path, status, size, "-", ua)))

    def spike(self) -> None:
        r = self.rng
        bots = ["198.51.100.23", "198.51.100.24", "198.51.100.25"]
        start = self.start + timedelta(days=3, hours=11, minutes=2)
        profile = [180, 420, 610, 760, 820, 790, 640, 380, 140]   # requests per minute per the whole botnet
        for minute, total in enumerate(profile):
            for _ in range(total):
                ip = r.choices(bots, weights=[5, 3, 2])[0]
                t = start + timedelta(minutes=minute, seconds=r.uniform(0, 59.99))
                if r.random() < 0.7:
                    target = "/search?q=" + "".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(r.randint(3, 9)))
                else:
                    target = f"/catalog/{r.choice(CATEGORIES)}?page={r.randint(1, 400)}"
                status = 503 if total > 600 and r.random() < 0.18 else 200
                self.access.append((t, access_line(ip, t, "GET", target, status, 1_840 if status == 503 else r.randint(9_000, 26_000),
                                                   "-", "python-requests/2.32.3")))

    def malformed(self) -> None:
        r = self.rng
        junk = [
            '198.51.100.7 - - [15/Dec/2026:10:14',
            '2026/12/15 10:14:22 [error] 1123#1123: *88123 upstream timed out (110: Connection timed out)',
            '192.0.2.31 - - [15/Dex/2026:10:15:02 +0200] "GET / HTTP/1.1" 200 1024 "-" "-"',
            '203.0.113.9 - - [16/Dec/2026:22:01:13 +0200] "GET /catalog/roses HTTP/1.1" 2OO 18311 "-" "Mozilla/5.0"',
            '\x00\x00\x00\x00\x00\x00',
            '-- MARK --',
            '192.0.2.200 - - [17/Dec/2026:01:02:03 +0200] GET / HTTP/1.1 200 512',
        ]
        for line in junk:
            t = self.start + timedelta(seconds=r.uniform(86400, self.days * 86400 - 60))
            self.access.append((t, line))
        # a TLS handshake sent to port 80 is a valid (if odd) log line
        t = self.start + timedelta(days=1, hours=7, minutes=13)
        self.access.append((t, f'203.0.113.200 - - [{t.day:02d}/{MON[t.month - 1]}/{t.year}:{t:%H:%M:%S} +0200] '
                               '"\\x16\\x03\\x01\\x02\\x00\\x01\\x00\\x01\\xFC\\x03\\x03" 400 157 "-" "-"'))

    # ---------- auth.log ----------
    def auth_background(self) -> None:
        r = self.rng
        for d in range(self.days):
            day = self.start + timedelta(days=d)
            for h in range(24):
                t = day + timedelta(hours=h, minutes=17, seconds=1)
                pid = self.next_pid()
                self.auth.append((t, syslog_line(t, "CRON", pid, "pam_unix(cron:session): session opened for user root(uid=0) by (uid=0)")))
                self.auth.append((t + timedelta(seconds=1), syslog_line(t + timedelta(seconds=1), "CRON", pid,
                                                                         "pam_unix(cron:session): session closed for user root")))
            for _ in range(r.randint(2, 4)):  # the owner deploying
                t = day + timedelta(hours=r.randint(9, 19), minutes=r.randint(0, 59), seconds=r.randint(0, 59))
                pid, port = self.next_pid(), r.randint(40000, 65000)
                self.auth.append((t, syslog_line(t, "sshd", pid, f"Accepted publickey for deploy from 198.51.100.10 port {port} ssh2: ED25519 SHA256:q4Vd3mXl9Zk0p0b7nA1cS2fT9yV5wE8hR3uJ6kL1mN0")))
                self.auth.append((t, syslog_line(t, "sshd", pid, "pam_unix(sshd:session): session opened for user deploy(uid=1000) by deploy(uid=0)")))
                self.auth.append((t, syslog_line(t, "systemd-logind", 811, f"New session {pid % 900} of user deploy.")))
                t2 = t + timedelta(minutes=r.randint(2, 25))
                self.auth.append((t2, syslog_line(t2, "sshd", pid, "pam_unix(sshd:session): session closed for user deploy")))
            # background SSH noise: many IPs, a few tries each
            for _ in range(r.randint(10, 16)):
                ip = r.choice(self.visitors)
                t = day + timedelta(seconds=r.uniform(0, 86000))
                for _ in range(r.randint(1, 4)):
                    pid, port = self.next_pid(), r.randint(30000, 65000)
                    user = r.choice(["root", "admin", "user", "test", "ubuntu", "oracle", "support"])
                    if user == "root":
                        self.auth.append((t, syslog_line(t, "sshd", pid, f"Failed password for root from {ip} port {port} ssh2")))
                    else:
                        self.auth.append((t, syslog_line(t, "sshd", pid, f"Invalid user {user} from {ip} port {port}")))
                        self.auth.append((t, syslog_line(t, "sshd", pid, f"Failed password for invalid user {user} from {ip} port {port} ssh2")))
                    self.auth.append((t, syslog_line(t, "sshd", pid, f"Connection closed by {'authenticating' if user == 'root' else 'invalid'} user {user} {ip} port {port} [preauth]")))
                    t += timedelta(seconds=r.randint(2, 40))

    def ssh_bruteforce(self) -> None:
        r = self.rng
        ip = "203.0.113.66"
        users = [(34, "root"), (12, "admin"), (9, "ubuntu"), (6, "test"), (5, "oracle"), (5, "postgres"),
                 (4, "git"), (4, "deploy"), (3, "user"), (3, "pi"), (2, "ftpuser"), (2, "minecraft")]
        t = self.start + timedelta(days=1, hours=3, minutes=12, seconds=4)
        end = t + timedelta(minutes=36)
        while t < end:
            pid, port = self.next_pid(), r.randint(30000, 65000)
            user = weighted(r, users)
            tries = r.randint(1, 3)
            if user not in ("root", "deploy"):
                self.auth.append((t, syslog_line(t, "sshd", pid, f"Invalid user {user} from {ip} port {port}")))
            for k in range(tries):
                tt = t + timedelta(seconds=k * 2)
                inv = "" if user in ("root", "deploy") else "invalid user "
                self.auth.append((tt, syslog_line(tt, "sshd", pid, f"Failed password for {inv}{user} from {ip} port {port} ssh2")))
            tt = t + timedelta(seconds=tries * 2 + 1)
            if tries == 3:
                self.auth.append((tt, syslog_line(tt, "sshd", pid, f"error: maximum authentication attempts exceeded for {'invalid user ' if user not in ('root', 'deploy') else ''}{user} from {ip} port {port} ssh2 [preauth]")))
            self.auth.append((tt, syslog_line(tt, "sshd", pid, f"Disconnected from {'invalid' if user not in ('root', 'deploy') else 'authenticating'} user {user} {ip} port {port} [preauth]")))
            t += timedelta(milliseconds=r.randint(1500, 6500))
        t = self.start + timedelta(days=1, hours=3, minutes=30)
        self.auth.append((t, syslog_line(t, "sshd", self.next_pid(), f"message repeated 2 times: [ Failed password for root from {ip} port 52144 ssh2]")))
        self.auth.append((t, syslog_line(t, "sshd", self.next_pid(), "this line is not part of the standard sshd vocabulary")))
        self.auth.append((t, "Dec 15 03:3"))  # truncated by a crash

    def build(self) -> None:
        self.web_background()
        self.scanner_one()
        self.scanner_two()
        self.spike()
        self.malformed()
        self.auth_background()
        self.ssh_bruteforce()

    def write(self, out: str) -> list[str]:
        os.makedirs(out, exist_ok=True)
        written = []
        self.access.sort(key=lambda x: x[0])
        by_day: dict[int, list[str]] = {}
        for t, line in self.access:
            by_day.setdefault((t - self.start).days, []).append(line)
        for d in range(self.days):
            age = self.days - 1 - d
            name = "access.log" if age == 0 else f"access.log.{age}"
            lines = by_day.get(d, [])
            data = ("\n".join(lines) + "\n").encode("utf-8")
            if age >= 2:  # logrotate compresses everything older than yesterday
                path = os.path.join(out, name + ".gz")
                with gzip.GzipFile(path, "wb", mtime=0) as fh:
                    fh.write(data)
            else:
                path = os.path.join(out, name)
                with open(path, "wb") as fh:
                    fh.write(data)
            written.append((path, len(lines)))
        self.auth.sort(key=lambda x: x[0])
        path = os.path.join(out, "auth.log")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(line for _, line in self.auth) + "\n")
        written.append((path, len(self.auth)))
        return written


def day(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=TZ)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a date like 2026-12-14")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):  # a folder name the console code page cannot show must not stop the run
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Generate sample nginx access logs and auth.log with planted incidents.")
    ap.add_argument("--out", default="sample_logs", help="output folder (default: sample_logs)")
    ap.add_argument("--seed", type=int, default=42, help="random seed; the same seed gives the same logs")
    ap.add_argument("--days", type=int, default=4, help="number of days (default: 4, minimum 4)")
    ap.add_argument("--start", type=day, default="2026-12-14", help="first day, YYYY-MM-DD")
    args = ap.parse_args()
    days = max(4, args.days)
    g = Generator(args.seed, args.start, days)
    g.build()
    total = 0
    for path, n in g.write(args.out):
        total += n
        print(f"{n:>7}  {path}")
    print(f"{total:>7}  lines total (seed {args.seed})")


if __name__ == "__main__":
    main()
