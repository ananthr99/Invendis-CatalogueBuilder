"""Approvals tab: what waits for the signed-in person, and what they sent themselves.

  to_review  products waiting for approval that this person may approve
             (approvers: their categories; management: every product)
  mine       products this person sent: still waiting, or sent back with "changes requested"
"""
from fastapi import APIRouter, Request

from core import reviews

from ..state import S, products
from .products import _can_approve, _me

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


@router.get("")
def approvals(request: Request):
    me = _me(request)
    email = (me.get("email") or "").lower()
    prods = products()
    to_review, mine = [], []
    for pid, rv in reviews.load(S.work).items():
        j = prods.get(pid)
        if not j:                                   # product deleted meanwhile
            continue
        item = {**rv, "id": pid, "cat": j.get("cat", "") or rv.get("category", ""),
                "state": rv.get("state", "pending")}
        if item["state"] == "pending" and _can_approve(me, item["cat"]):
            to_review.append(item)
        if (rv.get("by") or {}).get("email", "").lower() == email:
            mine.append(item)
    to_review.sort(key=lambda i: i.get("at", ""))                   # oldest first: waiting longest
    mine.sort(key=lambda i: (i["state"] != "changes", i.get("at", "")))   # sent back first
    return {"to_review": to_review, "mine": mine}
