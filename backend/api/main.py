"""Invendis Datasheet Builder API (backend only — the web UI is the separate frontend project).

Run from backend/:
    .venv\\Scripts\\activate
    uvicorn api.main:app --port 8000                      (this computer only)
    uvicorn api.main:app --host 0.0.0.0 --port 8000       (reachable from other machines)

Environment (or backend/.env — see .env.example):
    AZURE_TENANT_ID / AZURE_CLIENT_ID / SESSION_SECRET / ...   Microsoft sign-in, see api/auth.py
    CORS_ORIGINS   comma-separated frontend URLs allowed to call this API directly from the browser
                   (only needed when the frontend uses VITE_API_URL instead of forwarding /api)."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")      # before anything reads the environment

from fastapi import Depends, FastAPI, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from . import audit, auth, mailer  # noqa: E402
from .routers import (admin, approvals, approver_lists, audit_log, catalogues, dashboard, library, mail,  # noqa: E402
                      master, products, records, workflow)

@asynccontextmanager
async def lifespan(_app):
    # approval emails: the background sender delivers whatever is waiting in the outbox (also after a restart)
    mailer.start()
    print(f"Email: MAIL_MODE={mailer.MODE}" + (f", redirected to {mailer.REDIRECT_TO}" if mailer.REDIRECT_TO else ""))
    yield


app = FastAPI(title="Invendis Datasheet Builder API", version="1.0", lifespan=lifespan)

origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

app.include_router(auth.router)                                   # public: sign-in endpoints
# the Dashboard: anyone signed in, including viewers (any work email on VIEWER_DOMAINS)
app.include_router(dashboard.router, dependencies=[Depends(auth.current_user)])
# everything else: only the people added in Settings > Users and approvers
for r in (products, approvals, records, library, admin, master, catalogues, audit_log, mail, approver_lists, workflow):
    app.include_router(r.router, dependencies=[Depends(auth.member_user)])

if auth.DISABLED:
    print("WARNING: AUTH_DISABLED=1 - sign-in is OFF, anyone who can reach this server can edit. Local use only.")
elif not auth.CONFIGURED:
    print("WARNING: sign-in is not configured (AZURE_TENANT_ID / AZURE_CLIENT_ID) - all API calls will be refused.")


@app.middleware("http")
async def who_is_asking(request: Request, call_next):
    """Remember who makes this request (and from where) so the audit log can record it."""
    user = auth.DEV_USER if auth.DISABLED else auth.read_session(request.cookies.get(auth.COOKIE))
    if user:
        user = auth._act_as(request, user)     # local testing: record the person being acted as (DEV_ACT_AS)
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else ""))
    token = audit.CTX.set({"user": user, "ip": ip})
    try:
        return await call_next(request)
    finally:
        audit.CTX.reset(token)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/", include_in_schema=False)
def root():
    return {"service": "Invendis Datasheet Builder API", "docs": "/docs", "health": "/api/health",
            "ui": "run the frontend (frontend/: npm run dev) and open its URL"}
