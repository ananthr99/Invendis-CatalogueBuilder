"""Approval requests (work/reviews.json): products sent for approval, and the answer while it is "changes requested".

One entry per product:
  {"state": "pending" | "changes", "name": ..., "category": ..., "by": {"email", "name"}, "at": ISO time,
   "note": "...", "approvers": [emails],
   "review": {"by": {"email", "name"}, "at": ISO time, "comments": {section: text}, "general": "..."}}   (changes only)

pending   waiting for an approver; the product can't be edited (see api/routers/products.py)
changes   an approver asked for changes; the editor fixes them and sends it again (which replaces the entry)
Approving or withdrawing removes the entry; the full history stays in the audit log."""
import json
from datetime import datetime
from pathlib import Path

FILE = "reviews.json"


def _path(work_dir):
    return Path(work_dir) / FILE


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _person(user):
    return {"email": user["email"], "name": user.get("name") or user["email"]}


def load(work_dir):
    f = _path(work_dir)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(work_dir, reg):
    _path(work_dir).write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")


def get(work_dir, pid):
    return load(work_dir).get(pid)


def is_pending(work_dir, pid):
    e = get(work_dir, pid)
    return bool(e and e.get("state", "pending") == "pending")


def submit(work_dir, pid, name, category, user, note, approvers):
    reg = load(work_dir)
    reg[pid] = {"state": "pending", "name": name, "category": category, "by": _person(user), "at": _now(),
                "note": (note or "").strip(), "approvers": approvers}
    save(work_dir, reg)
    return reg[pid]


def request_changes(work_dir, pid, reviewer, comments, general):
    """The approver's answer: {section: comment} plus a general comment. The product becomes editable again."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["state"] = "changes"
    e["review"] = {"by": _person(reviewer), "at": _now(), "comments": comments, "general": general}
    save(work_dir, reg)
    return e


def clear(work_dir, pid):
    reg = load(work_dir)
    if reg.pop(pid, None) is not None:
        save(work_dir, reg)
