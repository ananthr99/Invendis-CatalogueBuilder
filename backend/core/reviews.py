"""Approval requests (work/reviews.json): products sent for approval, and the answer while it is "changes requested".

One entry per product:
  {"state": "pending" | "changes", "name": ..., "category": ..., "by": {"email", "name"}, "at": ISO time,
   "note": "...", "approvers": [emails: the reviewers picked when sending],
   "review": {"by": {"email", "name"}, "at": ISO time, "comments": {section: text}, "general": "..."}}   (changes only)

pending   waiting for a reviewer; the product can't be edited (see api/routers/products.py)
changes   a reviewer asked for changes; the editor fixes them and sends it again (which replaces the entry)
Approving or withdrawing removes the entry; the full history stays in the audit log."""
import json
from .timeutil import now_iso
from pathlib import Path

FILE = "reviews.json"


def _path(work_dir):
    return Path(work_dir) / FILE


def _now():
    return now_iso()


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


def submit(work_dir, pid, name, category, user, note, approvers, group=None):
    reg = load(work_dir)
    reg[pid] = {"state": "pending", "name": name, "category": category, "by": _person(user), "at": _now(),
                "note": (note or "").strip(), "approvers": approvers}
    if group:
        reg[pid]["group"] = group
    save(work_dir, reg)
    return reg[pid]


# ---------------------------------------------------------------- group requests (work/review_groups.json)
# Several datasheets of one family (a main product and/or its variants) sent in one request: one email, one review
# screen. Each item still has its own entry above (locking, statuses, approve / request changes one by one);
# the group record ties them together and collects the decisions, so one summary email goes out at the end.
#   {gid: {"family", "family_name", "category", "by", "at", "note", "approvers", "items": [{"id", "name"}],
#          "decisions": {id: {"state": "approved" | "changes" | "withdrawn", "by", "at"}}, "done": bool}}
GROUPS = "review_groups.json"


def _gpath(work_dir):
    return Path(work_dir) / GROUPS


def groups(work_dir) -> dict:
    f = _gpath(work_dir)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def _save_groups(work_dir, g):
    _gpath(work_dir).write_text(json.dumps(g, indent=2, ensure_ascii=False), encoding="utf-8")


def group_get(work_dir, gid):
    return groups(work_dir).get(gid)


def group_create(work_dir, gid, family, family_name, category, items, user, note, approvers=None):
    g = groups(work_dir)
    g[gid] = {"family": family, "family_name": family_name, "category": category, "by": _person(user), "at": _now(),
              "note": (note or "").strip(), "approvers": approvers or [], "items": items, "decisions": {},
              "done": False}
    _save_groups(work_dir, g)
    return g[gid]


def group_decide(work_dir, gid, pid, state, user):
    """Record one item's outcome. Returns the group; "done" is set once every item is decided."""
    g = groups(work_dir)
    grp = g.get(gid)
    if not grp:
        return None
    grp["decisions"][pid] = {"state": state, "by": _person(user), "at": _now()}
    grp["done"] = all(i["id"] in grp["decisions"] for i in grp["items"])
    _save_groups(work_dir, g)
    return grp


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
