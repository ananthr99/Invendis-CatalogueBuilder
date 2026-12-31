"""Copy the nightly backup to OneDrive (replacing last night's copy), or email that a backup failed.

    python scripts/onedrive_backup.py <file>                    upload <file> (catalogue-backup runs this at 00:00)
    python scripts/onedrive_backup.py --notify "<what failed>"   email the backup owner and the admins about it

Run on the server by `sudo catalogue-backup` (deploy/backup.sh), never by hand on a PC. It signs in to Microsoft 365
the way the approval emails do (the app registration and its certificate, nothing typed in, nothing that expires
except the certificate) and uploads through Microsoft Graph.

Settings, in backend/.env (on the server only, never in git):
  BACKUP_ONEDRIVE_USER   whose OneDrive receives the backup (their work email); also gets the failure emails.
                         Empty: no upload, the backup stays on the server only.
  BACKUP_ONEDRIVE_PATH   the file in that OneDrive (default Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz.gpg,
                         the encrypted complete backup); the folders are made if missing, the file is replaced nightly
  GRAPH_CERT_PATH, AZURE_TENANT_ID, GRAPH_CLIENT_ID (default AZURE_CLIENT_ID): as for the emails. The app
                         registration needs the Microsoft Graph *application* permission Files.ReadWrite.All, with
                         admin consent.
Failure emails go to BACKUP_ONEDRIVE_USER and the admins (ADMIN_EMAILS), from MAIL_SENDER (needs MAIL_MODE=graph).
After the upload, the size OneDrive reports must be the backup's size.

OneDrive keeps the replaced copies as the file's version history (right-click > Version history), so an earlier
night can still be restored from there."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND / ".env")
except ImportError:                     # the app's virtual environment has it; plain python may not
    pass

GRAPH = "https://graph.microsoft.com/v1.0"
CHUNK = 320 * 1024 * 32                 # 10 MiB: Graph wants multiples of 320 KiB
DEFAULT_PATH = "Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz.gpg"


def env(k, default=""):
    return (os.environ.get(k) or default).strip()


def _credential() -> dict:
    p = Path(env("GRAPH_CERT_PATH"))
    if not p.is_absolute():
        p = BACKEND / p
    if not env("GRAPH_CERT_PATH") or not p.is_file():
        raise RuntimeError(f"GRAPH_CERT_PATH: no certificate file at {p}")
    pem = p.read_text(encoding="ascii")
    block = r"-----BEGIN {0}-----.+?-----END {0}-----"
    key = re.search(block.format("(?:RSA |EC )?PRIVATE KEY"), pem, re.S)
    cert = re.search(block.format("CERTIFICATE"), pem, re.S)
    if not key or not cert:
        raise RuntimeError(f"GRAPH_CERT_PATH: {p} must hold both the private key and the certificate (PEM)")
    return {"private_key": key.group(0), "public_certificate": cert.group(0)}


def token() -> str:
    import msal
    tenant, client = env("AZURE_TENANT_ID"), env("GRAPH_CLIENT_ID") or env("AZURE_CLIENT_ID")
    if not (tenant and client):
        raise RuntimeError("AZURE_TENANT_ID and AZURE_CLIENT_ID (or GRAPH_CLIENT_ID) are not set in backend/.env")
    app = msal.ConfidentialClientApplication(client, authority=f"https://login.microsoftonline.com/{tenant}",
                                             client_credential=_credential())
    t = app.acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in t:
        raise RuntimeError(f"Microsoft sign-in failed: {t.get('error_description') or t}")
    return t["access_token"]


def _call(method, url, body=None, headers=None, timeout=120):
    """-> (status, parsed JSON or {}). Raises RuntimeError with Graph's message on an error."""
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    h = dict(headers or {})
    if isinstance(body, dict):
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")
        try:
            err = json.loads(msg).get("error", {})
            msg = f"{err.get('code', '')}: {err.get('message', '')}"
        except ValueError:
            pass
        raise RuntimeError(f"{method} {url.split('?')[0]} -> HTTP {e.code} {msg}") from None


def _hint(e: Exception) -> str:
    s = str(e)
    if "HTTP 403" in s or "accessDenied" in s:
        return (" (the app registration probably lacks the Microsoft Graph application permission "
                "Files.ReadWrite.All with admin consent)")
    if "HTTP 404" in s and "/drive" in s:
        return " (that person has no OneDrive yet: they should open OneDrive once in the browser)"
    return ""


def upload(file: Path, user: str, dest: str, tok: str, base: str = GRAPH, log=print) -> dict:
    """Upload `file` to `dest` in `user`'s OneDrive, replacing it. Returns the driveItem."""
    size = file.stat().st_size
    path = urllib.parse.quote(dest.strip("/"))
    url = f"{base}/users/{urllib.parse.quote(user)}/drive/root:/{path}:/createUploadSession"
    _, s = _call("POST", url, {"item": {"@microsoft.graph.conflictBehavior": "replace"}},
                 {"Authorization": f"Bearer {tok}"})
    up = s["uploadUrl"]                 # pre-signed: no Authorization header on the chunks
    item, sent, started = {}, 0, time.time()
    with file.open("rb") as f:
        while sent < size:
            chunk = f.read(CHUNK)
            end = sent + len(chunk) - 1
            for attempt in range(4):
                try:
                    status, item = _call("PUT", up, chunk, {"Content-Length": str(len(chunk)),
                                                            "Content-Range": f"bytes {sent}-{end}/{size}"}, timeout=300)
                    break
                except (RuntimeError, OSError) as e:
                    if attempt == 3 or "HTTP 4" in str(e) and "HTTP 429" not in str(e):
                        raise
                    time.sleep(5 * (attempt + 1))
            sent = end + 1
            log(f"  {sent * 100 // size}% ({sent // 1048576} of {max(1, size // 1048576)} MB)")
    log(f"  uploaded in {time.time() - started:.0f} s")
    return item


def notify_failure(problem: str, tok: str | None = None) -> bool:
    """Email the backup owner and the admins (MAIL_MODE=graph): a failed night must not go unnoticed."""
    sender = env("MAIL_SENDER")
    to = []
    for a in [env("BACKUP_ONEDRIVE_USER")] + env("ADMIN_EMAILS").replace(";", ",").split(","):
        a = a.strip()
        if "@" in a and a.lower() not in [x.lower() for x in to]:
            to.append(a)
    if env("MAIL_MODE").lower() != "graph" or not sender or not to:
        print("  (no failure email: needs MAIL_MODE=graph, MAIL_SENDER and BACKUP_ONEDRIVE_USER or ADMIN_EMAILS)")
        return False
    body = {"message": {
        "subject": f"Catalogue Builder: backup problem ({time.strftime('%d %b %Y')})",
        "body": {"contentType": "Text", "content":
                 "Last night's backup of Invendis Datasheet Builder did not complete:\n\n"
                 f"{problem}\n\nThe server keeps its earlier backups (/var/backups/catalogue-builder), so nothing is "
                 "lost yet. To see what happened and run it again, on the server:\n"
                 "  sudo journalctl -u catalogue-backup -n 50\n  sudo catalogue-backup\n\n"
                 "This email was sent automatically by the server."},
        "toRecipients": [{"emailAddress": {"address": a}} for a in to]}, "saveToSentItems": False}
    try:
        _call("POST", f"{GRAPH}/users/{urllib.parse.quote(sender)}/sendMail", body,
              {"Authorization": f"Bearer {tok or token()}"})
        print(f"  emailed {', '.join(to)}")
        return True
    except Exception as e:              # noqa: BLE001  the failure is already printed; this is best effort
        print(f"  (the failure email could not be sent either: {e})")
        return False


def main(argv) -> int:
    if len(argv) == 3 and argv[1] == "--notify":
        return 0 if notify_failure(argv[2]) else 1
    if len(argv) != 2 or argv[1].startswith("-"):
        print(__doc__)
        return 2
    file = Path(argv[1])
    user, dest = env("BACKUP_ONEDRIVE_USER"), env("BACKUP_ONEDRIVE_PATH", DEFAULT_PATH)
    if not user:
        print("OneDrive copy: not set up (BACKUP_ONEDRIVE_USER is empty in backend/.env); local backup only.")
        return 0
    if not file.is_file():
        print(f"OneDrive copy: no file {file}")
        return 1
    print(f"OneDrive copy: {file.name} ({file.stat().st_size / 1048576:.1f} MB) -> {user}: {dest}")
    tok = None
    try:
        tok = token()
        item = upload(file, user, dest, tok)
        if item.get("size") not in (None, file.stat().st_size):
            raise RuntimeError(f"OneDrive has {item.get('size')} bytes, the backup is {file.stat().st_size}")
        print(f"OneDrive copy: done ({item.get('webUrl') or dest})")
        return 0
    except Exception as e:              # noqa: BLE001
        msg = f"{e}{_hint(e)}"
        print(f"OneDrive copy FAILED: {msg}")
        notify_failure(f"The backup was made on the server, but copying it to OneDrive failed:\n{msg}", tok)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
