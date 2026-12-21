#!/usr/bin/env python3
"""Two local demo sites with "bad" and "good" security headers, so the scanner can be shown
without touching anyone else's server. Everything listens on 127.0.0.1 only.

  bad   http://localhost:8080/   an outdated PHP-style setup: no HSTS, weak CSP, leaky headers
  good  http://localhost:8081/   301 to https://localhost:8443/ with a strict header set

The HTTPS server uses a throwaway CA and certificate generated at start (needs the
`cryptography` package). Pass the printed ca.pem to scan.py with --cacert.

  python demo_server.py            serve until Ctrl+C
  python demo_server.py --scan     start, scan both sites, write the reports, stop
"""
from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import os
import ssl
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"

BAD_HEADERS = [
    ("Server", "Apache/2.4.29 (Ubuntu)"),
    ("X-Powered-By", "PHP/7.4.3"),
    ("Content-Security-Policy", "default-src * 'unsafe-inline' 'unsafe-eval'"),
    ("X-Frame-Options", "ALLOW-FROM https://partner.example"),
    ("Referrer-Policy", "unsafe-url"),
    ("X-XSS-Protection", "1; mode=block"),
    ("Set-Cookie", "PHPSESSID=9b1c4f0e7a2d; path=/"),
    ("Set-Cookie", "cart_id=1042; path=/; SameSite=None"),
]
GOOD_HEADERS = [
    ("Server", "nginx"),
    ("Strict-Transport-Security", "max-age=63072000; includeSubDomains"),
    ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"),
    ("Set-Cookie", "session=5e0c8a71d2; Path=/; Secure; HttpOnly; SameSite=Lax"),
]

PAGE = """<!doctype html><html lang="uk"><meta charset="utf-8"><title>{title}</title>
<body style="font-family:system-ui;background:#111;color:#eee;padding:2rem">
<h1>{title}</h1><p>Локальний демо-сайт для hdrscan. Заголовки відповіді: {kind}.</p></body></html>"""


def make_handler(kind: str, headers: list[tuple[str, str]], redirect_to: str | None = None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "demo"
        sys_version = ""

        def version_string(self) -> str:      # the Server header comes from our own list
            return dict(headers).get("Server", "") if not redirect_to else "nginx"

        def do_GET(self) -> None:
            if redirect_to:
                self.send_response(301)
                self.send_header("Location", redirect_to + self.path)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = PAGE.format(title=f"Демо: {kind}", kind=kind).encode("utf-8")
            self.send_response(200)
            for name, value in headers:
                if name != "Server":
                    self.send_header(name, value)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        do_HEAD = do_GET

        def log_message(self, fmt, *args) -> None:
            if not getattr(self.server, "quiet", False):
                sys.stderr.write(f"[{kind}] {self.address_string()} {fmt % args}\n")

    return Handler


def make_certs(folder: str) -> tuple[str, str, str]:
    """A throwaway CA plus a localhost certificate signed by it. Returns (ca.pem, cert.pem, key.pem)."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("HTTPS demo needs the 'cryptography' package: pip install -r requirements.txt") from exc
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "hdrscan demo CA (local only)")])
    ca = (x509.CertificateBuilder().subject_name(ca_name).issuer_name(ca_name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
          .not_valid_after(now + dt.timedelta(days=2))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                       data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                                       encipher_only=False, decipher_only=False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
            .issuer_name(ca_name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                        x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    os.makedirs(folder, exist_ok=True)
    paths = (os.path.join(folder, "ca.pem"), os.path.join(folder, "localhost.pem"), os.path.join(folder, "localhost-key.pem"))
    with open(paths[0], "wb") as fh:
        fh.write(ca.public_bytes(serialization.Encoding.PEM))
    with open(paths[1], "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(paths[2], "wb") as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    return paths


class DemoServers:
    """Start the demo sites in background threads. Port 0 picks free ports (used by the tests)."""

    def __init__(self, bad_port: int = 8080, good_http_port: int = 8081, good_https_port: int = 8443,
                 cert_dir: str | None = None, quiet: bool = True):
        self.cert_dir = cert_dir or os.path.join(tempfile.gettempdir(), "hdrscan-demo")
        self.ca, cert, key = make_certs(self.cert_dir)
        self.bad = ThreadingHTTPServer((HOST, bad_port), make_handler("погана конфігурація", BAD_HEADERS))
        self.good_tls = ThreadingHTTPServer((HOST, good_https_port), make_handler("хороша конфігурація", GOOD_HEADERS))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert, key)
        self.good_tls.socket = ctx.wrap_socket(self.good_tls.socket, server_side=True)
        https_port = self.good_tls.server_address[1]
        self.good = ThreadingHTTPServer((HOST, good_http_port),
                                        make_handler("redirect", [], redirect_to=f"https://localhost:{https_port}"))
        self.servers = [self.bad, self.good_tls, self.good]
        for s in self.servers:
            s.quiet = quiet  # type: ignore[attr-defined]
            s.daemon_threads = True
        self.threads: list[threading.Thread] = []

    @property
    def bad_url(self) -> str:
        return f"http://localhost:{self.bad.server_address[1]}/"

    @property
    def good_url(self) -> str:
        return f"http://localhost:{self.good.server_address[1]}/"

    @property
    def good_https_url(self) -> str:
        return f"https://localhost:{self.good_tls.server_address[1]}/"

    def start(self) -> "DemoServers":
        for s in self.servers:
            th = threading.Thread(target=s.serve_forever, daemon=True)
            th.start()
            self.threads.append(th)
        return self

    def stop(self) -> None:
        for s in self.servers:
            s.shutdown()
            s.server_close()

    def __enter__(self) -> "DemoServers":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


def main() -> int:
    ap = argparse.ArgumentParser(description="Local demo sites with bad and good security headers.")
    ap.add_argument("--bad-port", type=int, default=8080)
    ap.add_argument("--good-port", type=int, default=8081, help="HTTP port that redirects to HTTPS")
    ap.add_argument("--tls-port", type=int, default=8443)
    ap.add_argument("--scan", action="store_true", help="scan both sites, write reports to --out, then stop")
    ap.add_argument("--out", default="report")
    ap.add_argument("--lang", default="uk", choices=["uk", "en"])
    ap.add_argument("--verbose", action="store_true", help="log every request")
    args = ap.parse_args()
    demo = DemoServers(args.bad_port, args.good_port, args.tls_port, quiet=not args.verbose).start()
    if args.scan:
        import scan
        try:
            return scan.main([demo.bad_url, demo.good_url, "--cacert", demo.ca, "--out", args.out, "--lang", args.lang])
        finally:
            demo.stop()
    print("Demo sites (127.0.0.1 only):")
    print(f"  bad   {demo.bad_url}")
    print(f"  good  {demo.good_url}  ->  {demo.good_https_url}")
    print(f"  CA    {demo.ca}")
    print("\nIn another terminal:")
    print(f'  python scan.py {demo.bad_url} {demo.good_url} --cacert "{demo.ca}"')
    print("\nCtrl+C to stop.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        demo.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
