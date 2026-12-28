"""Outgoing email: an outbox (work/mail_outbox.json) delivered by a background thread, so approving, sending or
requesting changes never waits for (or fails because of) the mail server.

Settings (environment variables, or backend/.env):
  MAIL_MODE         console (default): nothing is sent; each email is saved as an .html file in work/mail/
                    graph: sent through Microsoft 365 from MAIL_SENDER (a shared mailbox), as the Employee Portal does
                    off: no emails at all
  MAIL_SENDER       the shared mailbox that sends, e.g. product.portal@invendis.com (graph)
  GRAPH_CERT_PATH   PEM file with the private key + certificate (scripts/make_graph_cert.py); the .cer is uploaded
                    to the app registration in Azure (graph)
  GRAPH_CLIENT_ID   app registration that holds Mail.Send (default: AZURE_CLIENT_ID, the sign-in app)
  PUBLIC_URL        the site's address, for the links in emails (default http://localhost:5173)
  MAIL_REDIRECT_TO  testing: deliver every email ONLY to this address, marked [TEST], with the real recipients shown

A failed delivery is retried (30 s, 2 min, 10 min, 30 min); after 5 attempts it is marked failed. Sent and failed
emails are recorded in the audit log."""
import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

from core.timeutil import now_iso

from . import audit
from .state import S

MODE = (os.environ.get("MAIL_MODE") or "console").strip().lower()
if MODE not in ("console", "graph", "off"):
    print(f"WARNING: MAIL_MODE={MODE!r} is not console, graph or off - using console")
    MODE = "console"
SENDER = (os.environ.get("MAIL_SENDER") or "").strip()
CERT_PATH = (os.environ.get("GRAPH_CERT_PATH") or "").strip()
if CERT_PATH and not Path(CERT_PATH).is_absolute():                 # relative: from backend/
    CERT_PATH = str(Path(__file__).resolve().parent.parent / CERT_PATH)
TENANT = (os.environ.get("AZURE_TENANT_ID") or "").strip()
CLIENT = (os.environ.get("GRAPH_CLIENT_ID") or os.environ.get("AZURE_CLIENT_ID") or "").strip()
PUBLIC_URL = (os.environ.get("PUBLIC_URL") or "http://localhost:5173").strip().rstrip("/")
REDIRECT_TO = (os.environ.get("MAIL_REDIRECT_TO") or "").strip()

# images an email can show with <img src="cid:NAME">: sent as inline attachments, so Outlook displays them at once
# (linked images are blocked until the reader clicks "Download pictures")
INLINE_IMAGES = {"invendis-logo": Path(__file__).resolve().parent.parent / "assets" / "email" / "invendis-logo.png"}

OUTBOX = "mail_outbox.json"
MAX_ATTEMPTS = 5
BACKOFF = [30, 120, 600, 1800]          # seconds before attempt 2, 3, 4, 5
KEEP_DONE = 200                         # sent/failed emails kept in the outbox file for the status card
SYSTEM = {"email": "system", "name": "Datasheet Builder (email)"}

_lock = threading.Lock()
_wake = threading.Event()
_thread: threading.Thread | None = None


def link(hash_path: str) -> str:
    """An address in the app for an email button, e.g. link("/review/inv-cb-xx")."""
    return f"{PUBLIC_URL}/#{hash_path}"


# ---------------------------------------------------------------- outbox file
def _path() -> Path:
    return Path(S.work) / OUTBOX


def _load() -> list:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list):
    done = [i for i in items if i["status"] != "queued"]
    if len(done) > KEEP_DONE:                       # drop the oldest finished ones
        drop = {id(i) for i in done[:len(done) - KEEP_DONE]}
        items = [i for i in items if id(i) not in drop]
    tmp = _path().with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_path())


def _clean(addrs) -> list:
    out = []
    for a in addrs or []:
        a = (a or "").strip().lower()
        if "@" in a and a not in out:
            out.append(a)
    return out


def queue(kind: str, to, cc, subject: str, html: str, text: str, entity_id: str = "", entity_name: str = "") -> bool:
    """Add an email to the outbox; the background sender delivers it. Duplicates are removed, and anyone in To is
    not repeated in Cc. Returns False when nothing was queued (MAIL_MODE=off, or no recipients)."""
    to = _clean(to)
    cc = [a for a in _clean(cc) if a not in to]
    if not to and cc:                               # e.g. no approvers listed at all: Cc becomes To
        to, cc = cc, []
    if MODE == "off" or not to:
        return False
    item = {"id": f"{datetime.now():%Y%m%d%H%M%S}-{os.urandom(3).hex()}", "kind": kind, "to": to, "cc": cc,
            "subject": subject, "html": html, "text": text, "entity_id": entity_id, "entity_name": entity_name,
            "status": "queued", "attempts": 0, "next_at": time.time(), "created": now_iso(), "last_error": ""}
    with _lock:
        items = _load()
        items.append(item)
        _save(items)
    start()
    _wake.set()
    return True


# ---------------------------------------------------------------- delivery
def _redirected(item: dict) -> dict:
    """MAIL_REDIRECT_TO set: only to that address, with the real recipients shown at the top."""
    if not REDIRECT_TO:
        return item
    real = " | ".join(f"{k}: {', '.join(v)}" for k, v in (("To", item["to"]), ("Cc", item["cc"])) if v)
    banner = ('<div style="background:#FFF4CE;color:#5C4400;padding:10px 16px;font:13px Segoe UI,Arial,sans-serif;'
              'border-bottom:1px solid #E8D48A"><b>TEST</b> - redirected by MAIL_REDIRECT_TO. '
              f"Would have gone to {escape(real)}</div>")
    html = item["html"]
    i = html.find(">", html.find("<body")) + 1 if "<body" in html else 0
    return {**item, "to": [REDIRECT_TO], "cc": [], "subject": f"[TEST] {item['subject']}",
            "html": html[:i] + banner + html[i:], "text": f"[TEST - would have gone to {real}]\n\n{item['text']}"}


def _inline(html: str) -> list:
    """(cid, path) of the inline images this email uses."""
    return [(cid, p) for cid, p in INLINE_IMAGES.items() if f"cid:{cid}" in html and p.is_file()]


def _console(item: dict):
    d = Path(S.work) / "mail"
    d.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", item["subject"].lower()).strip("-")[:60]
    f = d / f"{item['id']}-{slug}.html"
    head = ('<div style="font:13px Consolas,monospace;background:#eef;padding:10px 14px;border-bottom:1px solid #ccd">'
            f"<b>To:</b> {escape(', '.join(item['to']))}<br><b>Cc:</b> {escape(', '.join(item['cc']) or '-')}<br>"
            f"<b>Subject:</b> {escape(item['subject'])}<br><i>MAIL_MODE=console: saved here, not sent</i></div>")
    html = item["html"]
    for cid, p in _inline(html):                    # a browser can't read cid: images: embed them for the preview
        html = html.replace(f"cid:{cid}", "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode())
    i = html.find(">", html.find("<body")) + 1 if "<body" in html else 0
    f.write_text(html[:i] + head + html[i:], encoding="utf-8")
    print(f"MAIL (console) {item['subject']} -> {', '.join(item['to'])} | cc {', '.join(item['cc']) or '-'} | {f}")


_msal = {"app": None}


def _credential():
    """The certificate (private key + certificate in one PEM), as the Employee Portal uses."""
    if not CERT_PATH:
        raise RuntimeError("GRAPH_CERT_PATH is not set (make one with scripts/make_graph_cert.py)")
    p = Path(CERT_PATH)
    if not p.is_file():
        raise RuntimeError(f"GRAPH_CERT_PATH: no file at {p}")
    pem = p.read_text(encoding="ascii")
    block = r"-----BEGIN {0}-----.+?-----END {0}-----"
    key = re.search(block.format("(?:RSA |EC )?PRIVATE KEY"), pem, re.S)
    cert = re.search(block.format("CERTIFICATE"), pem, re.S)
    if not key or not cert:
        raise RuntimeError(f"GRAPH_CERT_PATH: {p} must hold both the private key and the certificate (PEM)")
    return {"private_key": key.group(0), "public_certificate": cert.group(0)}


def _token() -> str:
    import msal
    if not (TENANT and CLIENT and SENDER):
        raise RuntimeError("MAIL_MODE=graph needs AZURE_TENANT_ID, AZURE_CLIENT_ID (or GRAPH_CLIENT_ID) and MAIL_SENDER")
    if _msal["app"] is None:
        _msal["app"] = msal.ConfidentialClientApplication(
            CLIENT, authority=f"https://login.microsoftonline.com/{TENANT}", client_credential=_credential())
    t = _msal["app"].acquire_token_for_client(scopes=["https://graph.microsoft.com/.default"])
    if "access_token" not in t:
        raise RuntimeError(f"Graph sign-in failed: {t.get('error_description') or t}")
    return t["access_token"]


def _graph(item: dict):
    """Sent from the shared mailbox (MAIL_SENDER); a copy is kept in its Sent Items."""
    def addr(xs):
        return [{"emailAddress": {"address": a}} for a in xs]
    body = {"message": {"subject": item["subject"], "body": {"contentType": "HTML", "content": item["html"]},
                        "toRecipients": addr(item["to"]), "ccRecipients": addr(item["cc"])},
            "saveToSentItems": True}
    inline = _inline(item["html"])
    if inline:                                      # the logo travels inside the email, shown where cid: points
        body["message"]["attachments"] = [
            {"@odata.type": "#microsoft.graph.fileAttachment", "name": p.name, "contentType": "image/png",
             "contentBytes": base64.b64encode(p.read_bytes()).decode(), "contentId": cid, "isInline": True}
            for cid, p in inline]
    req = urllib.request.Request(f"https://graph.microsoft.com/v1.0/users/{SENDER}/sendMail",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {_token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status != 202:
                raise RuntimeError(f"sendMail answered {r.status}")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"sendMail {e.code}: {e.read()[:300].decode(errors='replace')}") from None


def _deliver(item: dict):
    (_graph if MODE == "graph" else _console)(_redirected(item))


def _run_once():
    """Send every email that is due. One at a time, outside the file lock (sending can take seconds)."""
    while True:
        with _lock:
            items = _load()
            due = next((i for i in items if i["status"] == "queued" and i.get("next_at", 0) <= time.time()), None)
        if not due:
            return
        err = ""
        try:
            _deliver(due)
        except Exception as e:                      # noqa: BLE001 - any failure is retried, then reported
            err = str(e)[:500]
        with _lock:
            items = _load()
            cur = next((i for i in items if i["id"] == due["id"]), None)
            if cur is None:
                continue
            cur["attempts"] += 1
            if not err:
                cur.update(status="sent", sent_at=now_iso(), last_error="")
            elif cur["attempts"] >= MAX_ATTEMPTS:
                cur.update(status="failed", failed_at=now_iso(), last_error=err)
            else:
                cur.update(last_error=err, next_at=time.time() + BACKOFF[min(cur["attempts"] - 1, len(BACKOFF) - 1)])
            _save(items)
        who = ", ".join(due["to"])
        if not err:
            audit.log("mail.sent", "mail", due["entity_id"], due["entity_name"], f"{due['subject']} -> {who}",
                      {"to": due["to"], "cc": due["cc"], "mode": MODE, "redirected_to": REDIRECT_TO or None},
                      user=SYSTEM)
        elif cur["status"] == "failed":
            audit.log("mail.failed", "mail", due["entity_id"], due["entity_name"], f"{due['subject']} -> {who}: {err}",
                      {"to": due["to"], "cc": due["cc"], "error": err, "attempts": cur["attempts"]}, user=SYSTEM)
        else:
            print(f"MAIL retry later ({cur['attempts']}/{MAX_ATTEMPTS}): {due['subject']}: {err}")
            return                                  # don't hammer a failing server: try again at next_at


def _loop():
    while True:
        try:
            _run_once()
        except Exception as e:                      # noqa: BLE001 - the sender thread must keep running
            print(f"MAIL sender error: {e}")
        _wake.wait(timeout=15)
        _wake.clear()


def start():
    """Start the background sender (once per process)."""
    global _thread
    if MODE == "off" or (_thread and _thread.is_alive()):
        return
    with _lock:
        if _thread and _thread.is_alive():
            return
        _thread = threading.Thread(target=_loop, name="mail-sender", daemon=True)
        _thread.start()


def status() -> dict:
    """For the Settings page's Email card."""
    with _lock:
        items = _load()
    sent = [i for i in items if i["status"] == "sent"]
    failed = [i for i in items if i["status"] == "failed"]
    queued = [i for i in items if i["status"] == "queued"]

    def brief(i):
        return i and {"subject": i["subject"], "to": i["to"], "at": i.get("sent_at") or i.get("failed_at") or i.get("created"),
                      "error": i.get("last_error", "")}
    last_sent, last_failed = brief(sent[-1] if sent else None), brief(failed[-1] if failed else None)
    if last_sent and last_failed and last_sent["at"] >= last_failed["at"]:
        last_failed = None                          # an older failure (email has worked since): don't show it any more
    problem = ""
    if MODE == "graph":
        missing = [k for k, v in (("MAIL_SENDER", SENDER), ("GRAPH_CERT_PATH", CERT_PATH), ("AZURE_TENANT_ID", TENANT),
                                  ("AZURE_CLIENT_ID", CLIENT)) if not v]
        if missing:
            problem = "Not set: " + ", ".join(missing)
        elif not Path(CERT_PATH).is_file():
            problem = f"No certificate file at {CERT_PATH}"
    return {"mode": MODE, "sender": SENDER, "redirect_to": REDIRECT_TO, "public_url": PUBLIC_URL, "problem": problem,
            "queued": len(queued), "last_sent": last_sent, "last_failed": last_failed,
            "waiting_error": queued[0]["last_error"] if queued and queued[0].get("last_error") else ""}
