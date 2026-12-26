"""Settings > Users and approvers (admin and management only): the editors, who approves each product category, and
the management team.

Saved to the editors list (api/auth.py, work/allowed_users.txt) and the approvers file (api/roles.py,
work/approvers.txt), so there is no need to edit them on the server. Changes apply at once."""
from fastapi import APIRouter, Body, HTTPException, Request

from .. import audit, auth, roles
from ..state import S, products
from .products import _me

router = APIRouter(prefix="/api/settings/approvers", tags=["approvers"])


def _manager(request: Request) -> dict:
    me = _me(request)
    if not (me.get("admin") or roles.can_manage(me.get("email", ""))):
        raise HTTPException(403, "Only the admin and management can change the users and approvers.")
    return me


def _categories(saved: dict) -> list[str]:
    """Product categories in config.yaml order, then any used by products, then any only in the file."""
    names = list((S.cfg.get("categories") or {}).keys())
    names += sorted({j.get("cat") for j in products().values() if j.get("cat")})
    names += list(saved)
    out, keys = [], set()
    for n in names:
        k = roles._key(n)
        if k and k != roles.MANAGEMENT and k not in keys:
            keys.add(k)
            out.append(" ".join(n.split()))
    return out


def _view() -> dict:
    t = roles.table()
    by_key = {roles._key(k): v for k, v in t["categories"].items()}
    return {"editors": auth.editors(), "management": t["management"],
            "categories": [{"name": c, "emails": by_key.get(roles._key(c), [])} for c in _categories(t["categories"])],
            "admins": roles.admins()}


@router.get("")
def get_lists(request: Request):
    _manager(request)
    return _view()


@router.put("")
def save_lists(request: Request, body: dict = Body(...)):
    """{"editors": [emails], "management": [emails], "categories": [{"name": ..., "emails": [...]}, ...]}.
    Without "editors" the editors list is left as it is."""
    me = _manager(request)
    try:
        eds = roles.clean_emails(body["editors"]) if "editors" in body else None
        mgmt = roles.clean_emails(body.get("management"))
        cats = {}
        for c in body.get("categories") or []:
            name = " ".join(str(c.get("name") or "").split())
            if name and roles._key(name) != roles.MANAGEMENT:
                cats[name] = roles.clean_emails(c.get("emails"))
    except ValueError as e:
        raise HTTPException(400, f"{e}.")
    email = me.get("email", "").lower()
    if not me.get("admin") and email in roles.management() and email not in mgmt:
        raise HTTPException(400, "You can't remove yourself from Management (you would lose access to this page). "
                                 "Ask another management member or the admin.")

    before = roles.table()
    old = {roles._key(k): set(v) for k, v in before["categories"].items()}
    old["management"] = set(before["management"])
    new = {roles._key(k): set(v) for k, v in cats.items()}
    new["management"] = set(mgmt)
    names = {roles._key(k): k for k in cats} | {roles._key(k): k for k in before["categories"]}
    names["management"] = "Management"
    old_eds = set(auth.editors())
    if eds is not None:
        old[" editors"], new[" editors"], names[" editors"] = old_eds, set(eds), "Editors"
    changes = []
    for k in sorted(set(old) | set(new)):
        added, removed = new.get(k, set()) - old.get(k, set()), old.get(k, set()) - new.get(k, set())
        if added or removed:
            changes.append({"list": names.get(k, k), "added": sorted(added), "removed": sorted(removed)})
    if not changes:
        return {**_view(), "changed": 0}

    if eds is not None and set(eds) != old_eds:
        auth.save_editors(eds)
    roles.save(mgmt, cats)
    text = "; ".join(f"{c['list']}: " + ", ".join([f"+{e}" for e in c["added"]] + [f"-{e}" for e in c["removed"]])
                     for c in changes)
    audit.log("approvers.update", "settings", "approvers", "Users and approvers", text, {"changes": changes})
    return {**_view(), "changed": len(changes)}
