"""Settings > Approval workflow: turn "send for approval" on or off (the admin only; everyone can read it)."""
from fastapi import APIRouter, Body, HTTPException, Request

from core import completed, reviews

from .. import audit, workflow
from ..state import S
from .products import _me

router = APIRouter(prefix="/api/settings/workflow", tags=["workflow"])


def _view() -> dict:
    waiting = [i for i, r in reviews.load(S.work).items() if r.get("state", "pending") == "pending"]
    reg = completed.load(S.work)
    return {**workflow.settings(), "pending": len(waiting),
            "datasheets": len(reg), "needs_review": sum(1 for e in reg.values() if e.get("needs_review"))}


@router.get("")
def get_workflow(request: Request):
    return _view()


@router.post("/require-review")
def require_review(request: Request, body: dict = Body(default={})):
    """The admin: every delivered datasheet needs a review (its current files stay downloadable until the new
    version is approved). {"undo": true}: take the mark off the ones not yet sent for review, locking them again."""
    me = _me(request)
    if not me.get("admin"):
        raise HTTPException(403, "Only the admin can do this.")
    if (body or {}).get("undo"):
        busy = set(reviews.load(S.work))   # waiting for review or sent back: they stay in the review
        done = completed.undo_require_review(S.work, skip=busy)
        audit.log("settings.require_review", "settings", "workflow", "Approval workflow",
                  f"Review requirement taken off {len(done)} datasheet(s) not yet sent for review", {"undone": done})
    else:
        done = completed.require_review(S.work)
        audit.log("settings.require_review", "settings", "workflow", "Approval workflow",
                  f"Every datasheet needs a review: {len(done)} marked", {"marked": done})
    return {**_view(), "changed": len(done)}


@router.put("")
def set_workflow(request: Request, body: dict = Body(...)):
    """{"approval_required": true | false}"""
    me = _me(request)
    if not me.get("admin"):
        raise HTTPException(403, "Only the admin can turn the approval workflow on or off.")
    if not isinstance(body.get("approval_required"), bool):
        raise HTTPException(400, 'Send {"approval_required": true or false}.')
    on = body["approval_required"]
    if on == workflow.approval_required():
        return {**_view(), "changed": False}
    workflow.save(on, me)
    audit.log("settings.workflow", "settings", "workflow", "Approval workflow",
              "Send for approval turned ON: editors send datasheets for approval" if on else
              "Send for approval turned OFF: editors build and download datasheets themselves",
              {"approval_required": on})
    return {**_view(), "changed": True}


@router.put("/review-emails")
def set_review_emails(request: Request, body: dict = Body(...)):
    """{"management": true | false}: copy management on the review emails (sent for review, check again, changes
    requested, withdrawn). They always get the approval emails."""
    me = _me(request)
    if not me.get("admin"):
        raise HTTPException(403, "Only the admin can change who gets the review emails.")
    if not isinstance(body.get("management"), bool):
        raise HTTPException(400, 'Send {"management": true or false}.')
    on = body["management"]
    if on == workflow.management_on_reviews():
        return {**_view(), "changed": False}
    workflow.save_management_on_reviews(on, me)
    audit.log("settings.review_emails", "settings", "workflow", "Approval workflow",
              "Management copied on review emails again" if on else
              "Management no longer copied on review emails (they still get the approval emails)",
              {"management_on_reviews": on})
    return {**_view(), "changed": True}


@router.put("/admin-emails")
def set_admin_emails(request: Request, body: dict = Body(...)):
    """{"admin": true | false}: copy the admins on every review and approval email."""
    me = _me(request)
    if not me.get("admin"):
        raise HTTPException(403, "Only the admin can change this.")
    if not isinstance(body.get("admin"), bool):
        raise HTTPException(400, 'Send {"admin": true or false}.')
    on = body["admin"]
    if on == workflow.admin_on_emails():
        return {**_view(), "changed": False}
    workflow.save_admin_on_emails(on, me)
    audit.log("settings.admin_emails", "settings", "workflow", "Approval workflow",
              "Admin copied on every review and approval email" if on else
              "Admin no longer copied on review and approval emails", {"admin_on_emails": on})
    return {**_view(), "changed": True}
