"""Roles for the approval workflow: editor, approver (per product category) and management.

The lists are in APPROVERS_FILE (default backend/approvers.txt; on the server /etc/catalogue-builder/approvers.txt).
They are not in git, because the repository is public. One line per product category, plus one for management:

    Router:       xxx@invendis.com, yyy@invendis.com
    Energy Meter: yyy@invendis.com, aaa@invendis.com
    Management:   abc@invendis.com, def@invendis.com

A category is the product's "cat" (Router, Gateway, Switch, Intel Based Devices, Energy Meter, Outdoor Unit, PCB,
Other), matched without regard to case or extra spaces. Lines starting with # are comments. The file is re-read
when it changes, so edits apply at once, without a restart.

  management  listed under Management: approves any product
  approver    listed under at least one category: approves products of those categories
  editor      everyone else who may sign in (allowed_users.txt)
A category with nobody listed is approved by management.
"""
import os
import threading
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
APPROVERS_FILE = Path(os.environ.get("APPROVERS_FILE") or BACKEND / "approvers.txt")
if not APPROVERS_FILE.is_absolute():
    APPROVERS_FILE = BACKEND / APPROVERS_FILE

MANAGEMENT = "management"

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
    """Approvers and management may sign in even when they are not in allowed_users.txt."""
    e = (email or "").lower()
    return bool(e) and any(e in lst for lst in _load()["people"].values())


def describe(email: str) -> dict:
    """What the frontend shows next to the user's name."""
    return {"role": role_of(email), "categories": approver_categories(email)}


def everyone() -> list[str]:
    """Every email in the approvers file (approvers and management)."""
    return sorted({e for lst in _load()["people"].values() for e in lst})
