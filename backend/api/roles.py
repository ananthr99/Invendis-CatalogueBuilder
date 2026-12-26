"""Roles for the approval workflow: editor, approver (per product category) and management, plus admin.

The lists are in APPROVERS_FILE (default backend/work/approvers.txt, on the server too, so deploys never replace
it). Admin and management edit them in Settings > Users and approvers; the file can still be edited by hand. It is not in
git, because the repository is public. One line per product category, plus one for management:

    Router:       xxx@invendis.com, yyy@invendis.com
    Energy Meter: yyy@invendis.com, aaa@invendis.com
    Management:   abc@invendis.com, def@invendis.com

A category is the product's "cat" (Router, Gateway, Switch, Intel Based Devices, Energy Meter, Outdoor Unit, PCB,
Other), matched without regard to case or extra spaces. Lines starting with # are comments. The file is re-read
when it changes, so edits apply at once, without a restart.

  management  listed under Management: approves any product
  approver    listed under at least one category: approves products of those categories
  editor      everyone else who may sign in (the editors list, work/allowed_users.txt, see api/auth.py)
A category with nobody listed is approved by management.

  admin       ADMIN_EMAILS (comma-separated, a server setting, not in this file): may always sign in and edit the
              lists, whatever the file says, so nobody can lock everyone out. Admin is not an approval role.
"""
import os
import re
import shutil
import threading
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
APPROVERS_FILE = Path(os.environ.get("APPROVERS_FILE") or BACKEND / "work" / "approvers.txt")
if not APPROVERS_FILE.is_absolute():
    APPROVERS_FILE = BACKEND / APPROVERS_FILE
_OLD_FILE = BACKEND / "approvers.txt"           # where it used to be: copied over once
if not os.environ.get("APPROVERS_FILE") and not APPROVERS_FILE.exists() and _OLD_FILE.exists():
    APPROVERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_OLD_FILE, APPROVERS_FILE)

MANAGEMENT = "management"
EMAIL_RE = re.compile(r"^[^@\s,;:#]+@[^@\s,;:#]+\.[^@\s,;:#]+$")


def admins() -> list[str]:
    return sorted({e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").replace(";", ",").split(",")
                   if "@" in e})


def is_admin(email: str) -> bool:
    return bool(email) and email.lower() in admins()

_lock = threading.Lock()
_cache: dict = {"mtime": None, "people": {}, "names": {}}


def _key(category: str) -> str:
    return " ".join((category or "").split()).lower()


def _parse(text: str) -> tuple[dict, dict]:
    """-> ({key: [emails]}, {key: category name as written}). The key is the lower-case category."""
    people: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        cat, emails = line.split(":", 1)
        key = _key(cat)
        if not key:
            continue
        names.setdefault(key, " ".join(cat.split()))
        lst = people.setdefault(key, [])
        for e in emails.replace(";", ",").split(","):
            e = e.strip().lower()
            if "@" in e and e not in lst:
                lst.append(e)
    return people, names


def _load() -> dict:
    try:
        mtime = APPROVERS_FILE.stat().st_mtime
    except OSError:
        return {"people": {}, "names": {}}      # no file yet: no approvers or management, everyone is an editor
    with _lock:
        if _cache["mtime"] != mtime:
            _cache["people"], _cache["names"] = _parse(APPROVERS_FILE.read_text(encoding="utf-8-sig"))
            _cache["mtime"] = mtime
        return {"people": _cache["people"], "names": _cache["names"]}


def management() -> list[str]:
    return list(_load()["people"].get(MANAGEMENT, []))


def approvers_for(category: str) -> list[str]:
    """Who approves a product of this category. Nobody listed for it: management."""
    return list(_load()["people"].get(_key(category)) or management())


def approver_categories(email: str) -> list[str]:
    """The categories this person approves, as written in the file."""
    e, d = (email or "").lower(), _load()
    return sorted(d["names"][k] for k, lst in d["people"].items() if k != MANAGEMENT and e in lst)


def role_of(email: str) -> str:
    e = (email or "").lower()
    if e in management():
        return "management"
    return "approver" if approver_categories(e) else "editor"


def can_approve(email: str, category: str) -> bool:
    e = (email or "").lower()
    return bool(e) and (e in management() or e in approvers_for(category))


def is_listed(email: str) -> bool:
    """Approvers, management and admins may sign in even when they are not in allowed_users.txt."""
    e = (email or "").lower()
    return bool(e) and (is_admin(e) or any(e in lst for lst in _load()["people"].values()))


def can_manage(email: str) -> bool:
    """Who may edit the approvers and management lists in Settings."""
    return is_admin(email) or (email or "").lower() in management()


def describe(email: str) -> dict:
    """What the frontend shows next to the user's name."""
    return {"role": role_of(email), "categories": approver_categories(email), "admin": is_admin(email)}


def everyone() -> list[str]:
    """Every email in the approvers file (approvers and management), and the admins."""
    return sorted({e for lst in _load()["people"].values() for e in lst} | set(admins()))


# ---------------------------------------------------------------- editing (Settings > Users and approvers)
def table() -> dict:
    """{"management": [emails], "categories": {category as written: [emails]}} as in the file."""
    d = _load()
    return {"management": list(d["people"].get(MANAGEMENT, [])),
            "categories": {d["names"][k]: list(v) for k, v in d["people"].items() if k != MANAGEMENT}}


def clean_emails(values) -> list[str]:
    """Lower-case, no duplicates; raises ValueError on something that isn't an email address."""
    out: list[str] = []
    for v in values or []:
        e = str(v).strip().lower()
        if not e:
            continue
        if not EMAIL_RE.match(e):
            raise ValueError(f'"{v}" is not an email address')
        if e not in out:
            out.append(e)
    return out


def save(management_list: list[str], categories: dict[str, list[str]]):
    """Write the file (atomically). Categories with nobody are left out: management approves them."""
    lines = ["# Approvers per product category, and the management team. Edited in Settings > Users and approvers",
             "# (admin and management), or by hand: one line per category, emails separated by commas.",
             "# A category with nobody listed is approved by management. Changes apply at once.", ""]
    seen = set()
    for cat, emails in categories.items():
        name = " ".join(str(cat).split())
        if not name or _key(name) == MANAGEMENT or _key(name) in seen or not emails:
            continue
        seen.add(_key(name))
        lines.append(f"{name}: {', '.join(emails)}")
    lines += ["", f"Management: {', '.join(management_list)}", ""]
    APPROVERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = APPROVERS_FILE.with_suffix(".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(APPROVERS_FILE)
    with _lock:
        _cache["mtime"] = None                  # re-read on the next call even if the clock didn't tick
