"""Roles for the review workflow: editor, reviewer and management, plus admin.

The lists are in APPROVERS_FILE (default backend/work/approvers.txt, on the server too, so deploys never replace
it). Admin and management edit them in Settings > Users and approvers; the file can still be edited by hand. It is not in
git, because the repository is public. Two lines:

    Reviewers:  xxx@invendis.com, yyy@invendis.com
    Management: abc@invendis.com, def@invendis.com

Lines starting with # are comments. The file is re-read when it changes, so edits apply at once, without a restart.
An older file with one line per product category ("Router: a@…, b@…") still works: everyone on those lines is a
reviewer, and the next save in Settings writes the two-line form.

  management  listed under Management: gives the final approval (any one of them), and is copied on review emails
  reviewer    listed under Reviewers: the editor picks reviewers from this list when sending a datasheet for review
  editor      everyone else who may sign in (the editors list, work/allowed_users.txt, see api/auth.py)

  admin       ADMIN_EMAILS (comma-separated, a server setting, not in this file): may always sign in and edit the
              lists, whatever the file says, so nobody can lock everyone out. Admin is not a review role.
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
REVIEWERS = "reviewers"
EMAIL_RE = re.compile(r"^[^@\s,;:#]+@[^@\s,;:#]+\.[^@\s,;:#]+$")


def admins() -> list[str]:
    return sorted({e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").replace(";", ",").split(",")
                   if "@" in e})


def is_admin(email: str) -> bool:
    return bool(email) and email.lower() in admins()

_lock = threading.Lock()
_cache: dict = {"mtime": None, "lists": {}}


def _key(name: str) -> str:
    return " ".join((name or "").split()).lower()


def _parse(text: str) -> dict:
    """-> {"management": [emails], "reviewers": [emails]}. Any other "Name:" line (the old per-category form)
    adds to the reviewers."""
    out: dict[str, list[str]] = {MANAGEMENT: [], REVIEWERS: []}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        name, emails = line.split(":", 1)
        key = _key(name)
        if not key:
            continue
        lst = out[MANAGEMENT] if key == MANAGEMENT else out[REVIEWERS]
        for e in emails.replace(";", ",").split(","):
            e = e.strip().lower()
            if "@" in e and e not in lst:
                lst.append(e)
    return out


def _load() -> dict:
    try:
        mtime = APPROVERS_FILE.stat().st_mtime
    except OSError:
        return {MANAGEMENT: [], REVIEWERS: []}  # no file yet: no reviewers or management, everyone is an editor
    with _lock:
        if _cache["mtime"] != mtime:
            _cache["lists"] = _parse(APPROVERS_FILE.read_text(encoding="utf-8-sig"))
            _cache["mtime"] = mtime
        return _cache["lists"]


def management() -> list[str]:
    return list(_load()[MANAGEMENT])


def reviewers() -> list[str]:
    return list(_load()[REVIEWERS])


def is_reviewer(email: str) -> bool:
    return bool(email) and email.lower() in _load()[REVIEWERS]


def approvers_for(category: str) -> list[str]:
    """Until the reviewer picker (step 2): who may approve a datasheet sent for approval. The category is unused."""
    return reviewers() or management()


def role_of(email: str) -> str:
    e = (email or "").lower()
    if e in management():
        return "management"
    return "reviewer" if is_reviewer(e) else "editor"


def can_approve(email: str, category: str) -> bool:
    """Until the reviewer picker (step 2): any reviewer or management member. The category is unused."""
    e = (email or "").lower()
    return bool(e) and (e in management() or e in approvers_for(category))


def is_listed(email: str) -> bool:
    """Reviewers, management and admins may sign in even when they are not in allowed_users.txt."""
    e = (email or "").lower()
    return bool(e) and (is_admin(e) or any(e in lst for lst in _load().values()))


def can_manage(email: str) -> bool:
    """Who may edit the users and approvers in Settings."""
    return is_admin(email) or (email or "").lower() in management()


def describe(email: str) -> dict:
    """What the frontend shows next to the user's name. "reviewer" is also true for management members who are
    ticked as reviewers."""
    return {"role": role_of(email), "reviewer": is_reviewer(email), "admin": is_admin(email)}


def everyone() -> list[str]:
    """Every email in the file (reviewers and management), and the admins."""
    return sorted({e for lst in _load().values() for e in lst} | set(admins()))


# ---------------------------------------------------------------- editing (Settings > Users and approvers)
def table() -> dict:
    """{"management": [emails], "reviewers": [emails]} as in the file."""
    d = _load()
    return {MANAGEMENT: list(d[MANAGEMENT]), REVIEWERS: list(d[REVIEWERS])}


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


def save(management_list: list[str], reviewer_list: list[str]):
    """Write the file (atomically), in the two-line form."""
    lines = ["# Reviewers and the management team. Edited in Settings > Users and approvers (admin and management),",
             "# or by hand: emails separated by commas. Changes apply at once.", "",
             f"Reviewers: {', '.join(reviewer_list)}",
             f"Management: {', '.join(management_list)}", ""]
    APPROVERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = APPROVERS_FILE.with_suffix(".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(APPROVERS_FILE)
    with _lock:
        _cache["mtime"] = None                  # re-read on the next call even if the clock didn't tick
