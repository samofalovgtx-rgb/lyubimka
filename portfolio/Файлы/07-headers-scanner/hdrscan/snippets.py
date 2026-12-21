"""Ready-to-paste nginx and Apache snippets for the checks that did not pass."""
from __future__ import annotations

from urllib.parse import urlsplit

from .checks import PASS, Check

CSP_START = ("default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'self'; "
             "frame-ancestors 'self'; form-action 'self'")
PERMISSIONS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

COMMENTS = {
    "uk": {
        "nginx_head": "# nginx: у блоці server {{ ... }} для {host}",
        "apache_head": "# Apache 2.4 (mod_headers): у <VirtualHost *:443> для {host}",
        "inherit": "# увага: add_header у вкладеному location скасовує успадковані заголовки",
        "csp": "# почніть із Content-Security-Policy-Report-Only і перевірте консоль браузера",
        "tokens": "# приховати версію сервера",
        "powered": "# прибрати X-Powered-By від бекенду (PHP-FPM / proxy_pass)",
        "cookies": "# прапорці для кукі, які приходять через proxy_pass (nginx 1.19.3+); краще виправити в самому застосунку",
        "cookies_a": "# додати відсутні прапорці кукі; краще виправити в самому застосунку (напр. session.cookie_secure у PHP)",
        "redirect": "# окремий server для порту 80: усе на HTTPS",
        "redirect_a": "# окремий VirtualHost для порту 80: усе на HTTPS",
        "tokens_a": "# у головному конфігу (apache2.conf / httpd.conf), не в .htaccess",
        "nothing": "# усі перевірки пройдено, змін не потрібно",
    },
    "en": {
        "nginx_head": "# nginx: inside the server {{ ... }} block for {host}",
        "apache_head": "# Apache 2.4 (mod_headers): inside <VirtualHost *:443> for {host}",
        "inherit": "# note: add_header in a nested location cancels the inherited headers",
        "csp": "# start with Content-Security-Policy-Report-Only and watch the browser console",
        "tokens": "# hide the server version",
        "powered": "# drop X-Powered-By coming from the backend (PHP-FPM / proxy_pass)",
        "cookies": "# cookie flags for cookies coming through proxy_pass (nginx 1.19.3+); better fixed in the app itself",
        "cookies_a": "# add missing cookie flags; better fixed in the app itself (e.g. session.cookie_secure in PHP)",
        "redirect": "# a separate server for port 80: everything to HTTPS",
        "redirect_a": "# a separate VirtualHost for port 80: everything to HTTPS",
        "tokens_a": "# in the main config (apache2.conf / httpd.conf), not in .htaccess",
        "nothing": "# every check passed, no changes needed",
    },
}


def build(checks: list[Check], url: str, lang: str = "uk") -> tuple[str, str]:
    cm = COMMENTS.get(lang, COMMENTS["uk"])
    host = urlsplit(url).hostname or "example.com"
    bad = {c.id for c in checks if c.status != PASS and c.max_points}
    if not bad:
        return cm["nothing"] + "\n", cm["nothing"] + "\n"

    ng = [cm["nginx_head"].format(host=host)]
    ap = [cm["apache_head"].format(host=host)]
    headers: list[tuple[str, str]] = []
    if "hsts" in bad:
        headers.append(("Strict-Transport-Security", "max-age=31536000; includeSubDomains"))
    if "csp" in bad:
        headers.append(("Content-Security-Policy", CSP_START))
    if "xcto" in bad:
        headers.append(("X-Content-Type-Options", "nosniff"))
    if "frame" in bad:
        headers.append(("X-Frame-Options", "SAMEORIGIN"))
    if "referrer" in bad:
        headers.append(("Referrer-Policy", "strict-origin-when-cross-origin"))
    if "permissions" in bad:
        headers.append(("Permissions-Policy", PERMISSIONS))
    if "csp" in bad:
        ng.append(cm["csp"])
        ap.append(cm["csp"])
    for name, value in headers:
        ng.append(f'add_header {name} "{value}" always;')
        ap.append(f'Header always set {name} "{value}"')
    if headers:
        ng.append(cm["inherit"])
    if "disclosure" in bad:
        ng += ["", cm["tokens"], "server_tokens off;", cm["powered"],
               "fastcgi_hide_header X-Powered-By;", "proxy_hide_header X-Powered-By;"]
        ap += ["Header always unset X-Powered-By", "Header unset X-Powered-By", "",
               cm["tokens_a"], "ServerTokens Prod", "ServerSignature Off"]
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
