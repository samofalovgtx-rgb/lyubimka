"""Ready-to-paste nginx and Apache snippets for the checks that did not pass.

People paste these into a live server, so nothing here may break a working site without a warning
right next to the line: the CSP starts as Report-Only, HSTS and the cookie flags carry a caveat.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from .checks import PASS, Check

CSP_START = ("default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; "
             "frame-ancestors 'self'; form-action 'self'")
PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

COMMENTS = {
    "uk": {
        "nginx_head": "# nginx: у блоці server {{ ... }}, який слухає 443 (HTTPS), для {host}",
        "apache_head": "# Apache 2.4 (mod_headers): у <VirtualHost *:443> для {host}",
        "inherit": "# увага: add_header у вкладеному location скасовує успадковані заголовки",
        "hsts": "# includeSubDomains лише якщо всі піддомени працюють по HTTPS; для проби почніть із max-age=300",
        "csp": "# спершу Report-Only: нічого не блокує, порушення видно в консолі браузера;\n"
               "# коли їх не лишиться, перейменуйте заголовок на Content-Security-Policy",
        "csp_have": "# Content-Security-Policy-Report-Only уже є: коли в консолі браузера не лишиться порушень,\n"
                    "# перейменуйте його на Content-Security-Policy",
        "frame": "# якщо сторінку мають вбудовувати інші сайти, замість цього перелічіть їх у CSP frame-ancestors",
        "permissions": "# залиште те, чим сайт користується, напр. geolocation=(self) для карти",
        "tokens": "# приховати версію сервера",
        "hide": "# прибрати заголовки бекенду (PHP-FPM / proxy_pass)",
        "hide_a": "# прибрати заголовки бекенду",
        "cookies": "# прапорці для кукі, які приходять через proxy_pass (nginx 1.19.3+); краще виправити в самому застосунку.\n"
                   "# httponly зламає кукі, які читає JavaScript (напр. XSRF-TOKEN): для таких додайте вище рядок без httponly",
        "cookies_a": "# додати відсутні прапорці кукі; краще виправити в самому застосунку (напр. session.cookie_secure у PHP).\n"
                     "# рядок з HttpOnly приберіть, якщо якусь кукі читає JavaScript (напр. XSRF-TOKEN)",
        "redirect": "# окремий server для порту 80: усе на HTTPS. Вмикайте, коли HTTPS уже працює (сертифікат встановлено)",
        "redirect_a": "# окремий VirtualHost для порту 80: усе на HTTPS. Вмикайте, коли HTTPS уже працює (сертифікат встановлено)",
        "tokens_a": "# у головному конфігу (apache2.conf / httpd.conf), не в .htaccess",
        "nothing": "# усі перевірки пройдено, змін не потрібно",
    },
    "en": {
        "nginx_head": "# nginx: inside the server {{ ... }} block that listens on 443 (HTTPS) for {host}",
        "apache_head": "# Apache 2.4 (mod_headers): inside <VirtualHost *:443> for {host}",
        "inherit": "# note: add_header in a nested location cancels the inherited headers",
        "hsts": "# includeSubDomains only if every subdomain works over HTTPS; for a trial start with max-age=300",
        "csp": "# Report-Only first: it blocks nothing, violations show up in the browser console;\n"
               "# once there are none left, rename the header to Content-Security-Policy",
        "csp_have": "# Content-Security-Policy-Report-Only is already there: once the browser console shows no violations,\n"
                    "# rename it to Content-Security-Policy",
        "frame": "# if other sites are meant to embed the page, list them in CSP frame-ancestors instead",
        "permissions": "# keep what the site uses, e.g. geolocation=(self) for a map",
        "tokens": "# hide the server version",
        "hide": "# drop headers coming from the backend (PHP-FPM / proxy_pass)",
        "hide_a": "# drop headers coming from the backend",
        "cookies": "# cookie flags for cookies coming through proxy_pass (nginx 1.19.3+); better fixed in the app itself.\n"
                   "# httponly breaks cookies that JavaScript reads (e.g. XSRF-TOKEN): add a line without httponly above for those",
        "cookies_a": "# add missing cookie flags; better fixed in the app itself (e.g. session.cookie_secure in PHP).\n"
                     "# drop the HttpOnly line if JavaScript reads one of the cookies (e.g. XSRF-TOKEN)",
        "redirect": "# a separate server for port 80: everything to HTTPS. Enable it once HTTPS works (certificate installed)",
        "redirect_a": "# a separate VirtualHost for port 80: everything to HTTPS. Enable it once HTTPS works (certificate installed)",
        "tokens_a": "# in the main config (apache2.conf / httpd.conf), not in .htaccess",
        "nothing": "# every check passed, no changes needed",
    },
}


def config_host(url: str) -> str:
    """Host for server_name / ServerName. nginx and Apache match a Cyrillic domain by its punycode form.
    After a redirect the name comes from the remote server, so anything unusual never reaches the config."""
    host = urlsplit(url).hostname or ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    return host if re.fullmatch(r"[a-z0-9._:-]+", host) else "example.com"


def build(checks: list[Check], url: str, lang: str = "uk") -> tuple[str, str]:
    cm = COMMENTS.get(lang, COMMENTS["uk"])
    host = config_host(url)
    bad = {c.id: c for c in checks if c.status != PASS and c.max_points}
    if not bad:
        return cm["nothing"] + "\n", cm["nothing"] + "\n"

    ng = [cm["nginx_head"].format(host=host)]
    ap = [cm["apache_head"].format(host=host)]
    headers: list[tuple[str, str, str]] = []           # (comment key, header, value)
    if "hsts" in bad:
        headers.append(("hsts", "Strict-Transport-Security", "max-age=31536000; includeSubDomains"))
    if "csp" in bad:
        if any(key == "csp_report_only" for key, _ in bad["csp"].notes):
            ng.append(cm["csp_have"])
            ap.append(cm["csp_have"])
        else:
            headers.append(("csp", "Content-Security-Policy-Report-Only", CSP_START))
    if "xcto" in bad:
        headers.append(("", "X-Content-Type-Options", "nosniff"))
    if "frame" in bad:
        headers.append(("frame", "X-Frame-Options", "SAMEORIGIN"))
    if "referrer" in bad:
        headers.append(("", "Referrer-Policy", "strict-origin-when-cross-origin"))
    if "permissions" in bad:
        headers.append(("permissions", "Permissions-Policy", PERMISSIONS))
    for comment, name, value in headers:
        if comment:
            ng.append(cm[comment])
            ap.append(cm[comment])
        ng.append(f'add_header {name} "{value}" always;')
        ap.append(f'Header always set {name} "{value}"')
    if headers:
        ng.append(cm["inherit"])
    if "disclosure" in bad:
        notes = bad["disclosure"].notes
        leaky = [params["name"] for key, params in notes if key == "disc_header"]
        if any(key == "disc_server_version" for key, _ in notes):
            ng += ["", cm["tokens"], "server_tokens off;"]
            ap += ["", cm["tokens_a"], "ServerTokens Prod", "ServerSignature Off"]
        if leaky:
            ng += ["", cm["hide"]]
            ap += ["", cm["hide_a"]]
            for name in leaky:
                ng += [f"fastcgi_hide_header {name};", f"proxy_hide_header {name};"]
                ap += [f"Header always unset {name}", f"Header unset {name}"]
    if "cookies" in bad:
        ng += ["", cm["cookies"], "proxy_cookie_flags ~ secure httponly samesite=lax;"]
        ap += ["", cm["cookies_a"],
               'Header edit Set-Cookie "(?i)^((?!.*;\\s*secure).*)$" "$1; Secure"',
               'Header edit Set-Cookie "(?i)^((?!.*;\\s*httponly).*)$" "$1; HttpOnly"',
               'Header edit Set-Cookie "(?i)^((?!.*;\\s*samesite).*)$" "$1; SameSite=Lax"']
    if "https" in bad:
        ng += ["", cm["redirect"], "server {", "    listen 80;", "    listen [::]:80;",
               f"    server_name {host};", "    return 301 https://$host$request_uri;", "}"]
        ap += ["", cm["redirect_a"], "<VirtualHost *:80>", f"    ServerName {host}",
               f"    Redirect permanent / https://{host}/", "</VirtualHost>"]
    return "\n".join(ng) + "\n", "\n".join(ap) + "\n"
