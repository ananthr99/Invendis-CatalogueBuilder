"""Upload a backup file to a OneDrive, replacing the copy that is there (one copy, always the latest).

    python scripts/onedrive_backup.py /var/backups/catalogue-builder/catalogue-nightly-....tar.gz

On the server, `catalogue-backup-offsite` runs it every night at 00:00 India time (deploy/backup-offsite.sh), right
after making the local backup. It signs in to Microsoft 365 the way the approval emails do (the app registration and
its certificate, nothing typed in, nothing that expires except the certificate) and uploads through Microsoft Graph.

Settings, in backend/.env (on the server only, never in git):
  BACKUP_ONEDRIVE_USER   whose OneDrive receives the backup (their work email). Empty: no upload, only the local backup.
  BACKUP_ONEDRIVE_PATH   the file in that OneDrive (default Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz);
                         the folders are made if missing, the file is replaced every night
  GRAPH_CERT_PATH, AZURE_TENANT_ID, GRAPH_CLIENT_ID (default AZURE_CLIENT_ID): as for the emails. The app
                         registration needs the Microsoft Graph *application* permission Files.ReadWrite.All, with
                         admin consent.
If the upload fails, the admins (ADMIN_EMAILS) get an email (when MAIL_MODE=graph), and the exit code is 1.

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
DEFAULT_PATH = "Backups/CatalogueBuilder/catalogue-backup-latest.tar.gz"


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


def notify_failure(error: str, tok: str | None):
    """Email the admins (MAIL_MODE=graph only): a failed night must not go unnoticed."""
    sender = env("MAIL_SENDER")
    admins = [a.strip() for a in env("ADMIN_EMAILS").replace(";", ",").split(",") if "@" in a]
    if env("MAIL_MODE").lower() != "graph" or not sender or not admins or not tok:
        return
    body = {"message": {
        "subject": "Catalogue Builder: the backup could not be copied to OneDrive",
        "body": {"contentType": "Text", "content":
                 "Last night's backup of Invendis Datasheet Builder was made on the server "
                 "(/var/backups/catalogue-builder), but copying it to OneDrive failed:\n\n"
                 f"{error}\n\nThe server keeps its last 14 backups, so nothing is lost. Check it with:\n"
                 "  sudo catalogue-backup-offsite\n\nThis email was sent automatically."},
        "toRecipients": [{"emailAddress": {"address": a}} for a in admins]}, "saveToSentItems": False}
    try:
        _call("POST", f"{GRAPH}/users/{urllib.parse.quote(sender)}/sendMail", body, {"Authorization": f"Bearer {tok}"})
    except Exception as e:              # noqa: BLE001  the failure is already printed; this is best effort
        print(f"  (the failure email could not be sent either: {e})")


def main(argv) -> int:
    if len(argv) != 2:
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
        print(f"OneDrive copy: done ({item.get('webUrl') or dest})")
        return 0
    except Exception as e:              # noqa: BLE001
        msg = f"{e}{_hint(e)}"
        print(f"OneDrive copy FAILED: {msg}")
        notify_failure(msg, tok)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
