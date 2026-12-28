"""Settings > Email (the admin only): how email is set up, the last sent / failed email, and a test email."""
from fastapi import APIRouter, HTTPException, Request

from .. import audit, mailer, notify
from .products import _me

router = APIRouter(prefix="/api/mail", tags=["email"])


def _admin(request: Request) -> dict:
    me = _me(request)
    if not me.get("admin"):
        raise HTTPException(403, "Only the admin can see the email settings.")
    return me


@router.get("/status")
def status(request: Request):
    _admin(request)
    return mailer.status()


@router.post("/test")
def test(request: Request):
    me = _admin(request)
    if not notify.test_email(me):
        raise HTTPException(400, "Email is switched off (MAIL_MODE=off).")
    audit.log("mail.test", "mail", "", "Test email", f"To {me.get('email')}")
    return {"ok": True, "mode": mailer.MODE}
