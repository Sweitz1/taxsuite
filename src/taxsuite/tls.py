"""HTTPS for the panel on the home network, with a certificate made on this computer.

Browsers will warn the first time, because no outside company signed the
certificate. Check that the fingerprint shown matches `taxsuite https-setup`,
then accept it once on each phone or computer.
"""

import socket
import ssl
import subprocess

from . import config

TLS_DIR = config.CONFIG_DIR / "tls"
CERT = TLS_DIR / "panel-cert.pem"
KEY = TLS_DIR / "panel-key.pem"


def enabled() -> bool:
    return CERT.exists() and KEY.exists()


def _names() -> list[str]:
    host = socket.gethostname()
    names = {"DNS:localhost", f"DNS:{host}", f"DNS:{host}.local", "IP:127.0.0.1"}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # no packet is sent; this finds the home-network address
            names.add(f"IP:{s.getsockname()[0]}")
    except OSError:
        pass
    return sorted(names)


def create() -> str:
    """Make a 10-year certificate for this computer's names. Returns its SHA-256 fingerprint."""
    TLS_DIR.mkdir(parents=True, exist_ok=True)
    TLS_DIR.chmod(0o700)
    host = socket.gethostname()
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
         "-days", "3650", "-subj", f"/CN={host} Tax Suite", "-addext", "subjectAltName=" + ",".join(_names()),
         "-keyout", str(KEY), "-out", str(CERT)],
        check=True, capture_output=True)
    KEY.chmod(0o600)
    return fingerprint()


def fingerprint() -> str:
    out = subprocess.run(["openssl", "x509", "-in", str(CERT), "-noout", "-fingerprint", "-sha256"],
                         capture_output=True, text=True, check=True).stdout
    return out.strip().split("=", 1)[-1]


def disable() -> None:
    """Rename the certificate files so the panel goes back to plain HTTP. Nothing is deleted."""
    for p in (CERT, KEY):
        if p.exists():
            p.rename(p.with_suffix(".pem.off"))


def wrap(sock):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(CERT, KEY)
    return ctx.wrap_socket(sock, server_side=True)
