"""Settings > Users and approvers (admin and management only): the editors, the reviewers and the management team.

Saved to the editors list (api/auth.py, work/allowed_users.txt) and the approvers file (api/roles.py,
work/approvers.txt), so there is no need to edit them on the server. Changes apply at once."""
from fastapi import APIRouter, Body, HTTPException, Request

from .. import audit, auth, roles
from .products import _me

router = APIRouter(prefix="/api/settings/approvers", tags=["approvers"])

NAMES = {"editors": "Editors", "reviewers": "Reviewers", "management": "Management"}


def _manager(request: Request) -> dict:
    me = _me(request)
    if not (me.get("admin") or roles.can_manage(me.get("email", ""))):
        raise HTTPException(403, "Only the admin and management can change the users and approvers.")
    return me


def _view() -> dict:
    t = roles.table()
    return {"editors": auth.editors(), "reviewers": t["reviewers"], "management": t["management"],
            "admins": roles.admins()}


@router.get("")
def get_lists(request: Request):
    _manager(request)
    return _view()


@router.put("")
def save_lists(request: Request, body: dict = Body(...)):
    """{"editors": [emails], "reviewers": [emails], "management": [emails]}. A list that is left out stays as it is."""
    me = _manager(request)
    before = _view()
    try:
        new = {k: roles.clean_emails(body[k]) if k in body else before[k] for k in NAMES}
    except ValueError as e:
        raise HTTPException(400, f"{e}.")
    email = me.get("email", "").lower()
    if not me.get("admin") and email in before["management"] and email not in new["management"]:
        raise HTTPException(400, "You can't remove yourself from Management (you would lose access to this page). "
                                 "Ask another management member or the admin.")

    changes = []
    for k, name in NAMES.items():
        added, removed = set(new[k]) - set(before[k]), set(before[k]) - set(new[k])
        if added or removed:
            changes.append({"list": name, "added": sorted(added), "removed": sorted(removed)})
    if not changes:
        return {**_view(), "changed": 0}

    if set(new["editors"]) != set(before["editors"]):
        auth.save_editors(new["editors"])
    if any(c["list"] != "Editors" for c in changes):
        roles.save(new["management"], new["reviewers"])
    text = "; ".join(f"{c['list']}: " + ", ".join([f"+{e}" for e in c["added"]] + [f"-{e}" for e in c["removed"]])
                     for c in changes)
    audit.log("approvers.update", "settings", "approvers", "Users and approvers", text, {"changes": changes})
    return {**_view(), "changed": len(changes)}
