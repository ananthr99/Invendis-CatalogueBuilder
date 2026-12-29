"""Dashboard: the repository of approved datasheets and the Master Catalogue, for everyone signed in, including
viewers (anyone with a work email on VIEWER_DOMAINS, see api/auth.py). View and download only.

  GET /api/dashboard                       every product with an approved datasheet, variants nested under their
                                           main product: created by, reviewed by, approved by, last approved
  GET /api/dashboard/download/{id}/{kind}  the approved PDF or Word file
  GET /api/dashboard/master                the latest Master Catalogue PDF
"""
from fastapi import APIRouter

from core import completed

from .. import audit
from ..state import S, all_products
from . import master, products

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _events(action: str) -> dict[str, list]:
    """Audit entries of one kind, per datasheet, oldest first."""
    out: dict[str, list] = {}
    for r in reversed(audit.query(limit=100000, action=action)["items"]):
        out.setdefault(r["entity_id"], []).append(r)
    return out


@router.get("")
def dashboard():
    prods = all_products()
    entries = completed.load(S.work)
    created = {**_events("product.create"), **_events("variant.create")}
    submits, oks, approves = _events("product.submit"), _events("product.review_ok"), _events("product.approve")

    def info(pid: str, j: dict) -> dict:
        e = entries.get(pid) or {}
        pdf, docx = completed.files(e) if e else (None, None)
        appr = e.get("approval") or {}
        last = (approves.get(pid) or [None])[-1]
        approved_at = appr.get("at") or (last or {}).get("at") or e.get("generated_at")   # generated: delivered earlier
        # reviewed by: who approved as a reviewer in the round that ended with the last approval
        # (audit times are all UTC, so the round is bounded by the audit's own approval entry, not appr["at"])
        reviewed = []
        end = (last or {}).get("at")
        if end:
            start = max((s["at"] for s in submits.get(pid, []) if s["at"] <= end), default=None)
            if start:
                for r in oks.get(pid, []):
                    if start <= r["at"] <= end and r["user_name"] not in reviewed:
                        reviewed.append(r["user_name"] or r["user_email"])
        c = (created.get(pid) or [None])[0]
        return {"id": pid, "name": e.get("name") or j.get("name", pid), "cat": j.get("cat", ""),
                "approved": bool(pdf or docx), "pdf": bool(pdf), "docx": bool(docx),
                "pdf_name": pdf.name if pdf else None, "docx_name": docx.name if docx else None,
                "approved_at": approved_at if (pdf or docx) else None,
                "approved_by": ((appr.get("by") or {}).get("name") or (last or {}).get("user_name")
                                or ("Delivered before the app" if e.get("source") == "detected" else None))
                               if (pdf or docx) else None,
                "sent_by": (appr.get("requested_by") or {}).get("name"),
                "reviewed_by": reviewed,
                "created_by": (c or {}).get("user_name"), "created_at": (c or {}).get("at"),
                "imported": c is None}

    mains = {}
    for pid, j in prods.items():
        if not j.get("parent"):
            mains[pid] = {**info(pid, j), "variants": []}
    for pid, j in prods.items():
        if j.get("parent") and j["parent"] in mains:
            v = info(pid, j)
            if v["approved"]:
                mains[j["parent"]]["variants"].append(v)
    rows = [m for m in mains.values() if m["approved"] or m["variants"]]
    rows.sort(key=lambda m: (m["cat"].lower(), m["name"].lower()))
    for m in rows:
        m["variants"].sort(key=lambda v: v["name"].lower())
    mc = master._last_build()
    return {"products": rows,
            "master": {"exists": bool(mc and mc.get("exists")), "pdf_name": (mc or {}).get("pdf_name"),
                       "built_at": (mc or {}).get("built_at"), "page_count": (mc or {}).get("page_count"),
                       "product_count": (mc or {}).get("product_count")}}


@router.get("/download/{pid}/{kind}")
def download(pid: str, kind: str):
    """The approved file only (what completed.json points at), logged like any download."""
    return products.download(pid, kind)


@router.get("/master")
def master_pdf():
    return master.download()
