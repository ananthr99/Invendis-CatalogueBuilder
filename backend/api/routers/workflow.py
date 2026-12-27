"""Settings > Approval workflow: turn "send for approval" on or off (the admin only; everyone can read it)."""
from fastapi import APIRouter, Body, HTTPException, Request

from core import reviews

from .. import audit, workflow
from ..state import S
from .products import _me

router = APIRouter(prefix="/api/settings/workflow", tags=["workflow"])


def _view() -> dict:
    waiting = [i for i, r in reviews.load(S.work).items() if r.get("state", "pending") == "pending"]
    return {**workflow.settings(), "pending": len(waiting)}


@router.get("")
def get_workflow(request: Request):
    return _view()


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
