"""Audit log: who did what, and when.

Stored in a small SQLite database (AUDIT_DB, default backend/work/audit_log.db). Rows are only ever added, never
deleted through the app. Each row: when (UTC), who (email + name), action, which product/thing, a one-line
summary, details (JSON) and the IP address.

Autosave runs every few seconds while someone edits, so "edited" rows are merged: the same person editing the same
product within EDIT_MERGE_MINUTES updates one row (count, last time, list of sections changed) instead of adding
hundreds."""
import contextvars
import csv
import io
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from core.timeutil import fmt_ist

BACKEND = Path(__file__).resolve().parent.parent
DB = Path(os.environ.get("AUDIT_DB") or BACKEND / "work" / "audit_log.db")
if not DB.is_absolute():
    DB = BACKEND / DB
EDIT_MERGE_MINUTES = 30

# who is making the current request (set by the middleware in main.py, copied into background jobs)
CTX: contextvars.ContextVar[dict] = contextvars.ContextVar("audit_ctx", default={})

ACTIONS = {
    "auth.signin": "Signed in",
    "auth.denied": "Sign-in refused (not on the list)",
    "auth.signout": "Signed out",
    "product.create": "Created product",
    "product.edit": "Edited",
    "product.approve": "Approved & built",
    "product.submit": "Sent for review",
    "product.withdraw": "Withdrawn from review",
    "product.changes": "Sent back for changes",
    "product.review_ok": "Reviewed and approved",
    "product.review_changes": "Reviewed: asked for changes",
    "product.to_management": "Ready for final approval",
    "product.review_reset": "Edited during review: approval reset",
    "product.lock_take": "Took over editing",
    "product.reviewers": "Changed the reviewers",
    "product.approve_anyway": "Approved without waiting for every reviewer",
    "mail.sent": "Email sent",
    "mail.failed": "Email failed",
    "mail.test": "Sent a test email",
    "approvers.update": "Changed the users and approvers",
    "settings.workflow": "Turned send for approval on/off",
    "settings.review_emails": "Changed who gets the review emails",
    "settings.admin_emails": "Admin copied on workflow emails (or not)",
    "settings.require_review": "Every datasheet needs a review (or undone)",
    "product.reopen": "Reopened for editing",
    "product.keep_delivered": "Kept delivered version",
    "product.discard": "Discarded edits",
    "product.reimport": "Re-imported from Master Catalogue",
    "product.image": "Uploaded product image",
    "product.ordering_image": "Uploaded ordering image",
    "product.page_image": "Uploaded a picture for the additional pages",
    "product.delete": "Deleted product",
    "variant.create": "Created variant datasheet",
    "variant.delete": "Removed variant datasheet",
    "variant.rebuild": "Rebuilt variant (main product changed)",
    "product.download": "Downloaded",
    "product.image_remove": "Removed a picture",
    "completed.scan": "Found existing datasheets",
    "completed.mark": "Marked as completed",
    "rebuild.start": "Started batch rebuild",
    "rebuild.done": "Finished batch rebuild",
    "footer.update": "Changed shared footer",
    "logo.add": "Added logo",
    "logo.delete": "Deleted logo",
    "master.settings": "Changed Master Catalogue settings",
    "master.build": "Started Master Catalogue build",
    "master.done": "Built Master Catalogue",
    "master.download": "Downloaded Master Catalogue",
    "catalogue.build": "Built custom catalogue",
    "catalogue.rebuild": "Rebuilt custom catalogue",
    "catalogue.download": "Downloaded custom catalogue",
    "catalogue.delete": "Deleted custom catalogue",
    "job.error": "Background job failed",
}

_lock = threading.Lock()
_ready = False


def _conn():
    global _ready
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    if not _ready:
        DB.parent.mkdir(parents=True, exist_ok=True)
        c.executescript("""
            CREATE TABLE IF NOT EXISTS audit_log (
              id          INTEGER PRIMARY KEY AUTOINCREMENT,
              at          TEXT NOT NULL,          -- first time (UTC, ISO 8601)
              last_at     TEXT NOT NULL,          -- last time (differs from at for merged edits)
              count       INTEGER NOT NULL DEFAULT 1,
              user_email  TEXT NOT NULL,
              user_name   TEXT,
              action      TEXT NOT NULL,
              entity      TEXT,                   -- product | master | footer | logo | completed | rebuild | auth
              entity_id   TEXT,
              entity_name TEXT,
              summary     TEXT,
              detail      TEXT,                   -- JSON
              ip          TEXT
            );
            CREATE INDEX IF NOT EXISTS audit_at ON audit_log(at);
            CREATE INDEX IF NOT EXISTS audit_entity ON audit_log(entity_id);
            CREATE INDEX IF NOT EXISTS audit_user ON audit_log(user_email);""")
        _ready = True
    return c


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def merge_changes(old: list, new: list, limit: int = 120) -> list:
    """Edits folded into one audit row: each change keeps its first "before" and its latest "after"; changes that
    went back to how they were are dropped."""
    out = {(c.get("part"), c.get("what")): dict(c) for c in old}
    for c in new:
        k = (c.get("part"), c.get("what"))
        out[k] = {**c, "before": out[k].get("before")} if k in out else dict(c)
    return [c for c in out.values() if c.get("before") != c.get("after")][:limit]


def log(action, entity="", entity_id="", entity_name="", summary="", detail=None, user=None, merge=False):
    """Record one action. user defaults to whoever is making the current request.
    merge=True: fold into this person's previous row for the same action + entity if it is recent."""
    ctx = CTX.get()
    user = user or ctx.get("user") or {"email": "system", "name": "System"}
    ip = ctx.get("ip", "")
    now = _now()
    try:
        with _lock, _conn() as c:
            if merge:
                since = (datetime.now(timezone.utc) - timedelta(minutes=EDIT_MERGE_MINUTES)).isoformat(timespec="seconds")
                row = c.execute("SELECT * FROM audit_log WHERE user_email=? AND action=? AND entity_id=? AND last_at>=? "
                                "ORDER BY id DESC LIMIT 1", (user["email"], action, str(entity_id), since)).fetchone()
                last = c.execute("SELECT id FROM audit_log WHERE entity_id=? ORDER BY id DESC LIMIT 1",
                                 (str(entity_id),)).fetchone()
                if row and last and last["id"] == row["id"]:      # nothing else happened to it in between
                    old = json.loads(row["detail"] or "{}")
                    new = detail or {}
                    if "changed" in new:
                        new = {**old, **new, "changed": sorted(set(old.get("changed", [])) | set(new["changed"]))}
                    if "changes" in new:          # several autosaves in one row: first "before", latest "after"
                        new["changes"] = merge_changes(old.get("changes") or [], new["changes"])
                    c.execute("UPDATE audit_log SET last_at=?, count=count+1, detail=?, summary=? WHERE id=?",
                              (now, json.dumps(new), summary or row["summary"], row["id"]))
                    return
            c.execute("INSERT INTO audit_log (at, last_at, user_email, user_name, action, entity, entity_id, "
                      "entity_name, summary, detail, ip) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (now, now, user["email"], user.get("name") or user["email"], action, entity, str(entity_id or ""),
                       entity_name, summary, json.dumps(detail) if detail is not None else None, ip))
    except sqlite3.Error as e:          # never let the audit log break the actual work
        print(f"audit log write failed: {e}")


def _where(q="", user="", action="", entity_id="", since="", until="", exclude=""):
    w, a = [], []
    for x in [x for x in exclude.split(",") if x]:
        w.append("action != ?"); a.append(x)
    if q:
        w.append("(user_email LIKE ? OR user_name LIKE ? OR entity_name LIKE ? OR entity_id LIKE ? OR summary LIKE ? "
                 "OR detail LIKE ?)")
        a += [f"%{q}%"] * 6
    if user:
        w.append("user_email = ?"); a.append(user.lower())
    if action:
        if action.endswith("."):
            w.append("action LIKE ?"); a.append(action + "%")
        else:
            w.append("action = ?"); a.append(action)
    if entity_id:
        w.append("entity_id = ?"); a.append(entity_id)
    if since:
        w.append("last_at >= ?"); a.append(since)
    if until:
        w.append("at <= ?"); a.append(until)
    return (" WHERE " + " AND ".join(w)) if w else "", a


def _row(r):
    d = dict(r)
    d["detail"] = json.loads(d["detail"]) if d["detail"] else None
    d["action_label"] = ACTIONS.get(d["action"], d["action"])
    return d


def query(limit=50, offset=0, **filters):
    where, args = _where(**filters)
    with _lock, _conn() as c:
        total = c.execute(f"SELECT COUNT(*) FROM audit_log{where}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM audit_log{where} ORDER BY last_at DESC, id DESC LIMIT ? OFFSET ?",
                         args + [limit, offset]).fetchall()
        users = c.execute("SELECT user_email, MAX(user_name) AS name FROM audit_log GROUP BY user_email "
                          "ORDER BY user_email").fetchall()
    return {"items": [_row(r) for r in rows], "total": total,
            "users": [{"email": u["user_email"], "name": u["name"]} for u in users],
            "actions": [{"key": k, "label": v} for k, v in ACTIONS.items()]}


KEY_NAMES = {"pdf": "PDF", "docx": "Word", "density": "Text size", "overflow_px": "Overflow (px)",
             "requested_by": "Requested by", "group": "Group request", "items": "Datasheets", "left_out": "Left out",
             "page_count": "Pages", "product_count": "Products", "pdf_name": "PDF"}


def detail_text(raw) -> str:
    """The details in words for the Excel export: one change per line ("Hardware table · RAM: 128MB -> 256MB"),
    then any other details as "Name: value"."""
    try:
        d = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return str(raw or "")
    if not isinstance(d, dict):
        return "" if d is None else str(d)
    val = lambda v: ", ".join(map(str, v)) if isinstance(v, list) else str(v)  # noqa: E731
    lines = []
    for c in d.get("changes") or []:
        if c.get("part") == "Moved row":
            lines.append(f"{c.get('what')} moved from {c.get('before')} to {c.get('after')}")
            continue
        head = c.get("part", "") + (f" · {c['what']}" if c.get("what") and c.get("what") != c.get("part") else "")
        b, a = c.get("before"), c.get("after")
        lines.append(f"{head} = {a}" if b is None else f"{head} (was {b})" if a is None else f"{head}: {b} -> {a}")
    for k, v in d.items():
        if k == "changes" or (k == "changed" and d.get("changes")) or v in (None, "", []):
            continue
        lines.append(f"{'Parts changed' if k == 'changed' else KEY_NAMES.get(k) or k.replace('_', ' ').capitalize()}: {val(v)}")
    return "\n".join(lines)


def export_csv(**filters):
    where, args = _where(**filters)
    with _lock, _conn() as c:
        rows = c.execute(f"SELECT * FROM audit_log{where} ORDER BY last_at DESC, id DESC", args).fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["first time", "last time", "times", "user email", "user name", "action", "item id",
                "item", "summary", "details", "ip"])
    for r in rows:
        w.writerow([fmt_ist(r["at"]), fmt_ist(r["last_at"]), r["count"], r["user_email"], r["user_name"],
                    ACTIONS.get(r["action"], r["action"]), r["entity_id"], r["entity_name"], r["summary"],
                    detail_text(r["detail"]), r["ip"]])
    return buf.getvalue()
