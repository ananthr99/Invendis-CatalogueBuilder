"""The approval workflow switch (Settings > Approval workflow, admin only).

On (the default): editors send datasheets for approval; approvers and management approve them.
Off: nobody needs to send anything for approval. Editors build the PDF and Word themselves (Build PDF & Word) and can
download them at once. Datasheets already waiting for approval stay waiting (reviewers can still approve them, or
the editor withdraws and builds).

Management on review emails (Settings > Approval workflow, admin only): management always gets the approval emails
(final approval needed, approved). On (the default), they are also copied on the review emails (sent for review,
check again, changes requested, withdrawn); off, those go to the reviewers and editors only, except for a datasheet
already waiting for management's final approval.

Admin on workflow emails (Settings > Approval workflow, admin only): on, the admins (ADMIN_EMAILS) are copied on every
review and approval email (sent for review, check again, reviewers changed, changes requested, final approval needed,
approved, withdrawn). Off (the default): they get only what their role brings.

Saved in work/workflow.json, which deploys never replace."""
import json
import threading
from pathlib import Path

from core.timeutil import now_iso

from .state import S

_lock = threading.Lock()


def _file() -> Path:
    return Path(S.work) / "workflow.json"


def _read() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def settings() -> dict:
    d = _read()
    return {"approval_required": d.get("approval_required", True) is not False,
            "changed_by": d.get("changed_by"), "changed_at": d.get("changed_at"),
            "management_on_reviews": d.get("management_on_reviews", True) is not False,
            "mgmt_changed_by": d.get("mgmt_changed_by"), "mgmt_changed_at": d.get("mgmt_changed_at"),
            "admin_on_emails": d.get("admin_on_emails") is True,
            "admin_changed_by": d.get("admin_changed_by"), "admin_changed_at": d.get("admin_changed_at")}


def approval_required() -> bool:
    return settings()["approval_required"]


def management_on_reviews() -> bool:
    return settings()["management_on_reviews"]


def admin_on_emails() -> bool:
    return settings()["admin_on_emails"]


def save(on: bool, by: dict):
    _write({"approval_required": bool(on), "changed_by": {"email": by.get("email", ""), "name": by.get("name", "")},
            "changed_at": now_iso()})


def save_management_on_reviews(on: bool, by: dict):
    _write({"management_on_reviews": bool(on),
            "mgmt_changed_by": {"email": by.get("email", ""), "name": by.get("name", "")}, "mgmt_changed_at": now_iso()})


def save_admin_on_emails(on: bool, by: dict):
    _write({"admin_on_emails": bool(on),
            "admin_changed_by": {"email": by.get("email", ""), "name": by.get("name", "")}, "admin_changed_at": now_iso()})


def _write(changes: dict):
    f = _file()
    with _lock:
        d = {**_read(), **changes}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
        tmp.replace(f)
