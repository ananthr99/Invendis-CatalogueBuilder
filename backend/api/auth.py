"""Microsoft (Entra ID / Azure AD) sign-in + email allow-list.

How it works
  1. The frontend signs the user in with Microsoft (MSAL, single-page app, no client secret) and receives an ID token.
  2. It sends that token to POST /api/auth/login. We verify it (Microsoft signature, our tenant, our client id,
     not expired) and check the user's email against the editors list (work/allowed_users.txt), reviewers and management.
  3. If allowed we set an HttpOnly session cookie (signed with SESSION_SECRET). Every other /api route requires
     that cookie, so images and downloads (<img>, links) work too, not just fetch() calls.
  4. The allow-list is re-checked on every request, so removing someone from the file locks them out at once.

Settings (environment variables, or backend/.env — see .env.example):
  AZURE_TENANT_ID     Directory (tenant) ID of the app registration
  AZURE_CLIENT_ID     Application (client) ID of the app registration
  ALLOWED_USERS_FILE  editors list (default backend/work/allowed_users.txt): one email per line, # comments;
                      edited in Settings > Users and approvers
  APPROVERS_FILE      reviewers + management (default backend/work/approvers.txt), see api/roles.py
  ADMIN_EMAILS        admins (comma-separated): may always sign in and edit the editors, reviewers and management in Settings
  SESSION_SECRET      random string used to sign the session cookie (default: generated once into .session_secret)
  SESSION_HOURS       how long a sign-in lasts (default 12)
  COOKIE_SECURE       1 = cookie only over HTTPS (set this in production behind HTTPS)
  COOKIE_SAMESITE     lax (default) | none (only when the frontend calls the backend on another site via VITE_API_URL)
  AUTH_DISABLED       1 = no sign-in at all (local development only; everyone is allowed)
  DEV_ACT_AS          1 = "Act as" switch in the top bar to test other people's roles (local only; off with COOKIE_SECURE)"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import threading
import time
from pathlib import Path

import jwt
from fastapi import APIRouter, Body, HTTPException, Request, Response

from . import audit, roles

BACKEND = Path(__file__).resolve().parent.parent
COOKIE = "cs_session"

TENANT = os.environ.get("AZURE_TENANT_ID", "").strip()
CLIENT = os.environ.get("AZURE_CLIENT_ID", "").strip()
DISABLED = os.environ.get("AUTH_DISABLED", "").strip().lower() in ("1", "true", "yes")
CONFIGURED = bool(TENANT and CLIENT)
SESSION_SECONDS = int(float(os.environ.get("SESSION_HOURS", "12")) * 3600)
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")
COOKIE_SAMESITE = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower() or "lax"
ALLOWED_FILE = Path(os.environ.get("ALLOWED_USERS_FILE") or BACKEND / "work" / "allowed_users.txt")
if not ALLOWED_FILE.is_absolute():
    ALLOWED_FILE = BACKEND / ALLOWED_FILE
_OLD_ALLOWED = BACKEND / "allowed_users.txt"   # where it used to be: copied over once
if not os.environ.get("ALLOWED_USERS_FILE") and not ALLOWED_FILE.exists() and _OLD_ALLOWED.exists():
    ALLOWED_FILE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_OLD_ALLOWED, ALLOWED_FILE)
# Local testing only. The server sets COOKIE_SECURE=1, which always turns this off.
DEV_ACT_AS = os.environ.get("DEV_ACT_AS", "").strip().lower() in ("1", "true", "yes") and not COOKIE_SECURE
# Anyone with a work email on these domains may sign in to the Dashboard (approved datasheets and the Master
# Catalogue, view and download only); everything else stays with the people added in Settings.
VIEWER_DOMAINS = [d.strip().lower().lstrip("@") for d in os.environ.get("VIEWER_DOMAINS", "invendis.com").split(",")
                  if d.strip()]
ACT_COOKIE = "cs_act_as"


def _secret() -> bytes:
    s = os.environ.get("SESSION_SECRET", "").strip()
    if s:
        return s.encode()
    f = BACKEND / ".session_secret"          # generated once so sign-ins survive a backend restart
    if not f.exists():
        f.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip().encode()


SECRET = _secret()

# ---------------------------------------------------------------- allow-list (re-read when the file changes)
_allow_lock = threading.Lock()
_allow_cache: dict = {"mtime": None, "emails": frozenset()}


def allowed_emails() -> frozenset:
    try:
        mtime = ALLOWED_FILE.stat().st_mtime
    except OSError:
        return frozenset()                   # no file = nobody allowed
    with _allow_lock:
        if _allow_cache["mtime"] != mtime:
            lines = ALLOWED_FILE.read_text(encoding="utf-8-sig").splitlines()
            _allow_cache["emails"] = frozenset(
                ln.split("#", 1)[0].strip().lower() for ln in lines if ln.split("#", 1)[0].strip())
            _allow_cache["mtime"] = mtime
        return _allow_cache["emails"]


def editors() -> list[str]:
    return sorted(allowed_emails())


def save_editors(emails: list[str]):
    """Write the editors list (atomically). Edited in Settings > Users and approvers."""
    lines = ["# Editors: who may sign in to Datasheet Builder and edit datasheets, one Microsoft work email per line.",
             "# Edited in Settings > Users and approvers (admin and management), or by hand. Reviewers, management and",
             "# the admin may sign in without being listed here. Changes apply at once.", "", *emails, ""]
    ALLOWED_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ALLOWED_FILE.with_suffix(".tmp")
    tmp.write_text("\n".join(lines), encoding="utf-8")
    tmp.replace(ALLOWED_FILE)
    with _allow_lock:
        _allow_cache["mtime"] = None


def is_allowed(email: str) -> bool:
    """An editor (work/allowed_users.txt), a reviewer / management member (work/approvers.txt), or the admin."""
    return bool(email) and (email.lower() in allowed_emails() or roles.is_listed(email))


# ---------------------------------------------------------------- Microsoft ID token
_jwks = jwt.PyJWKClient(f"https://login.microsoftonline.com/{TENANT}/discovery/v2.0/keys",
                        cache_keys=True, lifespan=6 * 3600) if CONFIGURED else None


def verify_id_token(token: str) -> dict:
    """Check signature, tenant, audience and expiry. Returns {email, name}."""
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=CLIENT,
                            issuer=f"https://login.microsoftonline.com/{TENANT}/v2.0",
                            options={"require": ["exp", "iat", "aud", "iss"]}, leeway=120)
    except jwt.PyJWTError as e:
        raise HTTPException(401, f"Microsoft sign-in could not be verified ({e}). Please sign in again.")
    if claims.get("tid") and claims["tid"] != TENANT:
        raise HTTPException(401, "This Microsoft account is from another organisation.")
    email = (claims.get("email") or claims.get("preferred_username") or claims.get("upn") or "").strip().lower()
    if not email:
        raise HTTPException(401, "Your Microsoft account did not provide an email address.")
    # people sometimes have an email that differs from their sign-in name: either may be on the list
    alts = {(claims.get(k) or "").strip().lower() for k in ("email", "preferred_username", "upn")} - {""}
    return {"email": email, "alts": sorted(alts), "name": claims.get("name") or email}


# ---------------------------------------------------------------- our session cookie (HMAC-signed JSON)
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_session(user: dict) -> str:
    body = _b64(json.dumps({"email": user["email"], "name": user["name"],
                            "exp": int(time.time()) + SESSION_SECONDS}).encode())
    return body + "." + _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())


def read_session(value: str | None) -> dict | None:
    if not value or "." not in value:
        return None
    body, sig = value.rsplit(".", 1)
    if not hmac.compare_digest(sig, _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    return data if data.get("exp", 0) > time.time() else None


def _set_cookie(resp: Response, value: str):
    resp.set_cookie(COOKIE, value, max_age=SESSION_SECONDS, httponly=True, path="/",
                    secure=COOKIE_SECURE or COOKIE_SAMESITE == "none", samesite=COOKIE_SAMESITE)


DEV_USER = {"email": "local@dev", "name": "Local user (sign-in disabled)", "role": "management", "reviewer": False, "admin": True}


def _test_people() -> list[str]:
    """Everyone the "Act as" switch offers: editors (allowed_users.txt), reviewers and management."""
    return sorted(allowed_emails() | set(roles.everyone()))


def _act_as(request: Request, user: dict) -> dict:
    """DEV_ACT_AS=1: act as another listed person, picked in the top bar. The real user stays in real_email."""
    email = (request.cookies.get(ACT_COOKIE) or "").strip().lower() if DEV_ACT_AS else ""
    if not email or email == user["email"].lower() or email not in _test_people():
        return user
    name = email.split("@")[0].replace(".", " ").replace("_", " ").title()
    return {"email": email, "name": name, **describe(email), "real_email": user["email"]}


def current_user(request: Request) -> dict:
    """FastAPI dependency for every protected route."""
    if DISABLED:
        return DEV_USER
    if not CONFIGURED:
        raise HTTPException(503, "Sign-in is not configured on the server (AZURE_TENANT_ID / AZURE_CLIENT_ID).")
    user = read_session(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Please sign in.")
    if not is_allowed(user["email"]) and not viewer_domain(user["email"]):
        raise HTTPException(403, f"{user['email']} is not allowed to use Invendis Datasheet Builder.")
    user = {**user, **describe(user["email"])}     # role read fresh each time: list edits apply at once
    user = _act_as(request, user)
    request.state.user = user
    return user


def viewer_domain(email: str) -> bool:
    """A work email on one of VIEWER_DOMAINS: may use the Dashboard even when not added in Settings."""
    return bool(email) and "@" in email and email.lower().rsplit("@", 1)[1] in VIEWER_DOMAINS


def describe(email: str) -> dict:
    """roles.describe, plus the "viewer" role for someone signed in only for the Dashboard."""
    d = roles.describe(email)
    if not is_allowed(email):
        d = {**d, "role": "viewer", "reviewer": False}
    return d


def member_user(request: Request) -> dict:
    """FastAPI dependency for everything except the Dashboard: only people added in Settings (not viewers)."""
    user = current_user(request)
    if user.get("role") == "viewer":
        raise HTTPException(403, "This part of Datasheet Builder is for the people added in Settings > Users and "
                                 "approvers. You can use the Dashboard.")
    return user


# ---------------------------------------------------------------- routes
router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/config")
def config():
    """Public: what the frontend needs to start a Microsoft sign-in."""
    return {"enabled": not DISABLED, "configured": CONFIGURED, "tenant_id": TENANT, "client_id": CLIENT}


@router.post("/login")
def login(response: Response, body: dict = Body(...)):
    if DISABLED:
        return {"user": DEV_USER}
    if not CONFIGURED:
        raise HTTPException(503, "Sign-in is not configured on the server (AZURE_TENANT_ID / AZURE_CLIENT_ID).")
    user = verify_id_token(str(body.get("id_token") or ""))
    match = next((a for a in [user["email"], *user["alts"]] if is_allowed(a)), None)         or next((a for a in [user["email"], *user["alts"]] if viewer_domain(a)), None)   # Dashboard only
    if not match:
        audit.log("auth.denied", "auth", user["email"], user["name"], "Not on the allowed users list",
                  user={"email": user["email"], "name": user["name"]})
        response.delete_cookie(COOKIE, path="/")
        raise HTTPException(403, f"{user['email']} is not allowed to use Invendis Datasheet Builder. "
                                 "Ask an administrator to add you to the list of editors.")
    user = {"email": match, "name": user["name"]}
    _set_cookie(response, make_session(user))
    audit.log("auth.signin", "auth", user["email"], user["name"], "" if is_allowed(match) else "Dashboard only (viewer)",
              user=user)
    return {"user": {**user, **describe(user["email"])}}


@router.get("/me")
def me(request: Request):
    return {"user": current_user(request)}


@router.get("/act-as")
def act_as_people(request: Request):
    """The people the "Act as" switch offers (404 when DEV_ACT_AS is off)."""
    if not DEV_ACT_AS:
        raise HTTPException(404, "Not available")
    current_user(request)                                    # must be signed in
    return {"people": _test_people()}


@router.post("/act-as")
def act_as_set(request: Request, response: Response, body: dict = Body(...)):
    """{"email": "..."} acts as that person; {"email": ""} goes back to yourself."""
    if not DEV_ACT_AS:
        raise HTTPException(404, "Not available")
    current_user(request)
    email = str(body.get("email") or "").strip().lower()
    if not email:
        response.delete_cookie(ACT_COOKIE, path="/")
    elif email in _test_people():
        response.set_cookie(ACT_COOKIE, email, httponly=True, path="/", samesite="lax")
    else:
        raise HTTPException(400, f"{email} is not an editor, reviewer or management member")
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response):
    user = read_session(request.cookies.get(COOKIE))
    if user:
        audit.log("auth.signout", "auth", user["email"], user["name"], user=user)
    response.delete_cookie(COOKIE, path="/", secure=COOKIE_SECURE or COOKIE_SAMESITE == "none",
                           samesite=COOKIE_SAMESITE)
    response.delete_cookie(ACT_COOKIE, path="/")
    return {"ok": True}
