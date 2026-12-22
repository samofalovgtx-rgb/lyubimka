"""Make a local test CA and a localhost certificate that expires soon.

The demo HTTPS endpoint uses it so the monitor can show a certificate
warning without touching any real site.

    python demo/make_cert.py            # certificate valid for 9 more days
    python demo/make_cert.py --days 40

Needs the ``cryptography`` package (in requirements-dev.txt).
"""

from __future__ import annotations

import argparse
import ipaddress
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CERT_DIR = HERE / ".certs"
DEMO_DAYS = 9  # the demo certificate "expires soon", so the monitor has something to warn about


def make_ca_and_leaf(days_left: int = DEMO_DAYS, now: datetime | None = None) -> dict[str, bytes]:
    """Return PEM bytes: ca (certificate), cert and key for localhost / 127.0.0.1."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = now or datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Uptime demo local CA")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=False, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=80))
        .not_valid_after(now + timedelta(days=days_left, hours=6))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
                encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    return {
        "ca": ca_cert.public_bytes(serialization.Encoding.PEM),
        "cert": leaf.public_bytes(serialization.Encoding.PEM),
        "key": key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    }


def days_until_expiry(cert_file: Path, now: datetime | None = None) -> float:
    """Days until the certificate in ``cert_file`` expires (negative once it has)."""
    from cryptography import x509

    cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
    return (cert.not_valid_after_utc - (now or datetime.now(timezone.utc))).total_seconds() / 86400


def write_certs(target: Path = CERT_DIR, days_left: int = DEMO_DAYS) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    pems = make_ca_and_leaf(days_left)
    (target / "demo-ca.pem").write_bytes(pems["ca"])
    (target / "localhost.pem").write_bytes(pems["cert"])
    (target / "localhost-key.pem").write_bytes(pems["key"])
    return target


def main() -> None:
    sys.path.insert(0, str(HERE.parent))
    from uptime import utf8_output

    utf8_output()
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--days", type=int, default=DEMO_DAYS, help="days until the localhost certificate expires")
    args = p.parse_args()
    target = write_certs(days_left=args.days)
    print(f"Сертифікати збережено в {target} (спливає через {args.days} дн.)")


if __name__ == "__main__":
    main()
