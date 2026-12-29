"""Approvals tab: what waits for the signed-in person, and what they sent themselves.

  to_review  datasheets waiting for this person: a reviewer it was sent to who hasn't answered yet, or (once
             every reviewer approved) management for the final approval
  in_review  management only: datasheets still with their reviewers (management may send them back)
  mine       products this person sent: still waiting, or sent back with "changes requested"
Items sent together carry "group": the screen shows them as one request (see the group routes below).
"""
from fastapi import APIRouter, Body, HTTPException, Request

from core import reviews

from .. import audit, jobs, notify
from ..state import LOCK, S, all_products, get_product, working_record
from .products import (_after_answer, _approve_one, _can_build, _can_review, _can_send_back, _final_turn, _me,
                       _reviewer_turn, _sections)

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def approvals(request: Request):
    me = _me(request)
    email = (me.get("email") or "").lower()
    prods = all_products()        # variant datasheets too
    to_review, in_review, mine = [], [], []
    management = me.get("role") == "management"
    for pid, rv in reviews.load(S.work).items():
        j = prods.get(pid)
        if not j:                                   # product deleted meanwhile
            continue
        item = {**rv, "id": pid, "cat": j.get("cat", "") or rv.get("category", ""),
                "state": rv.get("state", "pending"), "variant_of": j.get("parent_name")}
        if item["state"] == "pending" and _can_review(me, pid, rv):
            to_review.append(item)
        elif item["state"] == "pending" and management and rv.get("stage") == "review":
            in_review.append(item)
        if (rv.get("by") or {}).get("email", "").lower() == email:
            mine.append(item)
    to_review.sort(key=lambda i: i.get("at", ""))                   # oldest first: waiting longest
    in_review.sort(key=lambda i: i.get("at", ""))
    mine.sort(key=lambda i: (i["state"] != "changes", i.get("at", "")))   # sent back first
    groups = {gid: g for gid, g in reviews.groups(S.work).items()
              if any(i.get("group") == gid for i in to_review + in_review + mine)}
    return {"to_review": to_review, "in_review": in_review, "mine": mine, "groups": groups}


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
                      "stage": (rv or {}).get("stage"), "reviewers": (rv or {}).get("reviewers"),
                      "can_approve": bool(j) and bool(rv) and _final_turn(me, it["id"], rv),
                      "can_review": bool(j) and bool(rv) and _reviewer_turn(me, it["id"], rv),
                      "can_send_back": bool(j) and bool(rv) and _can_send_back(me, it["id"], rv)})
    return {**g, "id": gid, "items": items}


def _approve_all(progress, gid, me):
    g = _group(gid)
    todo = [i for i in g["items"]
            if (reviews.get(S.work, i["id"]) or {}).get("group") == gid and _final_turn(me, i["id"])]
    done, failed = [], []
    for n, it in enumerate(todo):
        progress(n / max(len(todo), 1), f"Building {it['name']} ({n + 1} of {len(todo)})…")
        try:
            _approve_one(it["id"], me, working_record(it["id"]))
            done.append(it["name"])
        except Exception as e:              # carry on with the others; report what didn't work
            failed.append({"name": it["name"], "error": str(getattr(e, "detail", e))[:300]})
    return {"approved": done, "failed": failed}


@router.post("/groups/{gid}/review-approve")
def review_approve_all(gid: str, request: Request, body: dict = Body(...)):
    """A reviewer approves every datasheet of the group still waiting for their review:
    {"sections": [...], "comment": "..."}. Builds nothing; each moves on to management once all its reviewers
    have approved."""
    g = _group(gid)
    me = _me(request)
    todo = [i for i in g["items"] if (reviews.get(S.work, i["id"]) or {}).get("group") == gid
            and _reviewer_turn(me, i["id"])]
    if not todo:
        raise HTTPException(409, "Nothing in this group is waiting for your review.")
    comment = str(body.get("comment") or "").strip()[:2000]
    done = []
    for it in todo:
        j = get_product(it["id"])
        sections = _sections(body.get("sections"), j)
        if not sections:
            raise HTTPException(400, "Tick the sections you checked.")
        with LOCK:
            if not _reviewer_turn(me, it["id"]):
                continue
            reviews.reviewer_answer(S.work, it["id"], me, "approved", sections=sections, comment=comment)
        audit.log("product.review_ok", "product", it["id"], it["name"],
                  f"Reviewed and approved (group): {', '.join(sections)}" + (f". {comment}" if comment else ""),
                  {"sections": sections, "comment": comment, "group": gid})
        _after_answer(it["id"], j, me)
        done.append(it["name"])
    return {"approved": done}


@router.post("/groups/{gid}/approve")
def approve_all(gid: str, request: Request):
    """Final approval: Approve & build every datasheet of the group that is waiting for it (a background job)."""
    g = _group(gid)
    me = _me(request)
    waiting = [i for i in g["items"] if _final_turn(me, i["id"])]
    if not waiting:
        raise HTTPException(409, "Nothing in this group is waiting for your final approval.")
    for i in waiting:
        if not _can_build(me, get_product(i["id"]).get("cat", ""), i["id"]):
            raise HTTPException(403, "Only management gives the final approval.")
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
