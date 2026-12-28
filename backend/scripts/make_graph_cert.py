"""Make the certificate Catalogue Builder uses to send email through Microsoft 365 (Graph), as the Employee Portal does.

Run ON THE SERVER (the private key should never leave it), from the app's backend folder, as root
(/etc/catalogue-builder is root's; backend/var/ is wiped by every deploy), then let the app read the key:
    sudo .venv/bin/python scripts/make_graph_cert.py --out-dir /etc/catalogue-builder
    sudo chown root:catalogue /etc/catalogue-builder/graph-mail.pem && sudo chmod 640 /etc/catalogue-builder/graph-mail.pem
Or locally, to try it:
    .venv\\Scripts\\python.exe scripts\\make_graph_cert.py                 (files in backend/var/graph/)
Options: --years 1..3 (default 2), --force to replace an existing one (e.g. to renew).

It writes two files:
    graph-mail.pem   PRIVATE: the key + certificate. Stays on the server. Point GRAPH_CERT_PATH at it.
    graph-mail.cer   PUBLIC: give it to IT to upload (App registration > Certificates & secrets > Certificates).
To renew: run again with --force before it expires, upload the new .cer, then delete the old one in Azure.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

BACKEND = Path(__file__).resolve().parents[1]
NAME = "graph-mail"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=BACKEND / "var" / "graph")
    ap.add_argument("--years", type=int, default=2, choices=range(1, 4), help="how long it is valid (1-3 years)")
    ap.add_argument("--force", action="store_true", help="replace an existing certificate")
    a = ap.parse_args()

    pem_path, cer_path = a.out_dir / f"{NAME}.pem", a.out_dir / f"{NAME}.cer"
    if pem_path.exists() and not a.force:
        sys.exit(f"{pem_path} already exists. Use --force to make a new one (e.g. to renew).")

    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Invendis Catalogue Builder (Graph mail)")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365 * a.years))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
        .sign(key, hashes.SHA256())
    )

    a.out_dir.mkdir(parents=True, exist_ok=True)
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    fd = os.open(pem_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # owner-only on Linux
    with os.fdopen(fd, "wb") as f:
        f.write(key_pem + cert.public_bytes(serialization.Encoding.PEM))
    cer_path.write_bytes(cert.public_bytes(serialization.Encoding.DER))

    thumb = cert.fingerprint(hashes.SHA1()).hex().upper()       # only to compare with what Azure shows
    print(f"""
Certificate made (valid until {cert.not_valid_after_utc:%d-%m-%Y}).

  PRIVATE (keep on this server, never share): {pem_path}
  PUBLIC  (give to IT to upload):             {cer_path}
  Thumbprint Azure shows after the upload:    {thumb}

Next:
  1. IT uploads {cer_path.name}: Azure portal > App registrations > (the Catalogue Builder app)
     > Certificates & secrets > Certificates > Upload certificate. The thumbprint must match the one above.
  2. In the backend settings set:  MAIL_MODE=graph   MAIL_SENDER=<shared mailbox>   GRAPH_CERT_PATH={pem_path}
  3. Restart the backend, then Settings > Email > Send a test email to me.
""")
    if os.name == "nt":
        print('Windows: let only you read the private file:  icacls "' + str(pem_path)
              + '" /inheritance:r /grant:r "$($env:USERNAME):R" "SYSTEM:R" "Administrators:F"\n')


if __name__ == "__main__":
    main()
