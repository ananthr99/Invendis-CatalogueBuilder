"""Approvals tab: what waits for the signed-in person, and what they sent themselves.

  to_review  products waiting for approval that this person may approve
             (reviewers and management: every product, until step 2 picks the reviewers)
  mine       products this person sent: still waiting, or sent back with "changes requested"
Items sent together carry "group": the screen shows them as one request (see the group routes below).
"""
from fastapi import APIRouter, HTTPException, Request

from core import reviews

from .. import audit, jobs, notify
from ..state import LOCK, S, all_products, get_product, working_record
from .products import _approve_one, _can_approve, _can_build, _me

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def approvals(request: Request):
    me = _me(request)
    email = (me.get("email") or "").lower()
    prods = all_products()        # variant datasheets too
    to_review, mine = [], []
    for pid, rv in reviews.load(S.work).items():
        j = prods.get(pid)
        if not j:                                   # product deleted meanwhile
            continue
        item = {**rv, "id": pid, "cat": j.get("cat", "") or rv.get("category", ""),
                "state": rv.get("state", "pending"), "variant_of": j.get("parent_name")}
        if item["state"] == "pending" and _can_approve(me, item["cat"]):
            to_review.append(item)
        if (rv.get("by") or {}).get("email", "").lower() == email:
            mine.append(item)
    to_review.sort(key=lambda i: i.get("at", ""))                   # oldest first: waiting longest
    mine.sort(key=lambda i: (i["state"] != "changes", i.get("at", "")))   # sent back first
    groups = {gid: g for gid, g in reviews.groups(S.work).items()
              if any(i.get("group") == gid for i in to_review + mine)}
    return {"to_review": to_review, "mine": mine, "groups": groups}


# ------------------------------------------------------------------ group requests
def _group(gid):
    g = reviews.group_get(S.work, gid)
    if not g:
        raise HTTPException(404, "This group request no longer exists.")
    return g


@router.get("/groups/{gid}")
def group(gid: str, request: Request):
    """A group request: who sent it, the note, and each datasheet's current state and outcome."""
    g = _group(gid)
    me = _me(request)
    reg = reviews.load(S.work)
    prods = all_products()
    items = []
    for it in g["items"]:
        j = prods.get(it["id"])
        rv = reg.get(it["id"]) if (reg.get(it["id"]) or {}).get("group") == gid else None
        items.append({**it, "exists": bool(j), "state": (rv or {}).get("state") or None,
                      "decision": g["decisions"].get(it["id"]), "variant_of": (j or {}).get("parent_name"),
                      "can_approve": bool(j) and _can_approve(me, (j or {}).get("cat", ""))})
    return {**g, "id": gid, "items": items}


def _approve_all(progress, gid, me):
    g = _group(gid)
    todo = [i for i in g["items"]
            if (reviews.get(S.work, i["id"]) or {}).get("group") == gid and reviews.is_pending(S.work, i["id"])]
    done, failed = [], []
    for n, it in enumerate(todo):
        progress(n / max(len(todo), 1), f"Building {it['name']} ({n + 1} of {len(todo)})…")
        try:
            _approve_one(it["id"], me, working_record(it["id"]))
            done.append(it["name"])
        except Exception as e:              # carry on with the others; report what didn't work
            failed.append({"name": it["name"], "error": str(getattr(e, "detail", e))[:300]})
    return {"approved": done, "failed": failed}


@router.post("/groups/{gid}/approve")
def approve_all(gid: str, request: Request):
    """Approve & build every datasheet of the group that is still waiting (a background job with progress)."""
    g = _group(gid)
    me = _me(request)
    waiting = [i for i in g["items"] if reviews.is_pending(S.work, i["id"])]
    if not waiting:
        raise HTTPException(409, "Nothing in this group is waiting for approval.")
    for i in waiting:
        if not _can_build(me, get_product(i["id"]).get("cat", ""), i["id"]):
            raise HTTPException(403, f"Only an approver for {g['category'] or 'this category'} or management can approve.")
    return jobs.start(_approve_all, gid, me)


@router.post("/groups/{gid}/withdraw")
def withdraw_group(gid: str, request: Request):
    """Take every still-waiting datasheet of the group back (the person who sent it, or management): one email."""
    g = _group(gid)
    me = _me(request)
    if me.get("email", "").lower() != g["by"]["email"].lower() and me.get("role") != "management":
        raise HTTPException(403, f"Only {g['by']['name']} (who sent it) or management can withdraw it.")
    taken = []
    with LOCK:
        for it in g["items"]:
            rv = reviews.get(S.work, it["id"])
            if rv and rv.get("group") == gid and reviews.is_pending(S.work, it["id"]):
                reviews.clear(S.work, it["id"])
                reviews.group_decide(S.work, gid, it["id"], "withdrawn", me)
                taken.append(it)
    if not taken:
        raise HTTPException(409, "Nothing in this group is waiting for approval.")
    for it in taken:
        audit.log("product.withdraw", "product", it["id"], it["name"], f"Group request by {g['by']['name']} withdrawn")
    notify.safely(notify.withdrawn_group, gid, reviews.group_get(S.work, gid), taken, me)
    return {"withdrawn": [i["name"] for i in taken]}
