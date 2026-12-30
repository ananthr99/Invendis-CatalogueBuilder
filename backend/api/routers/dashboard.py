"""Dashboard: the repository of datasheets and the Master Catalogue, for everyone signed in, including viewers
(anyone with a work email on VIEWER_DOMAINS, see api/auth.py). View and download only.

  GET /api/dashboard                       every datasheet that is approved or being worked on, variants nested
                                           under their main product: its status (a pill), created by, reviewed by,
                                           approved by, last approved
  GET /api/dashboard/download/{id}/{kind}  the approved PDF or Word file, only while the status is Approved (not
                                           while a newer version is being edited or reviewed)
  GET /api/dashboard/master                the latest Master Catalogue PDF
  GET /api/dashboard/catalogue/{id}        a saved custom catalogue's PDF (Catalogues > Custom catalogues)
"""
from pathlib import Path

from fastapi import APIRouter

from fastapi import HTTPException

from core import completed, reviews
from core import custom_catalogues as cc

from .. import audit
from ..state import LOCK, S, all_products
from . import catalogues, master, products

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


def _events(action: str) -> dict[str, list]:
    """Audit entries of one kind, per datasheet, oldest first."""
    out: dict[str, list] = {}
    for r in reversed(audit.query(limit=100000, action=action)["items"]):
        out.setdefault(r["entity_id"], []).append(r)
    return out


def stage(pid: str) -> dict:
    """The status pill: {"key", "label", "current"}. Downloadable: "approved", and a datasheet that needs its first
    review but hasn't been sent yet ("current": its current files stay available). Never while it is in a review
    (review requested, reviewed 1 of 2, pending approval, changes requested): it isn't approved until it comes out."""
    st = S.store.status(pid)
    if completed.needs_review(S.work, pid) and st in ("edited", "draft", "approved"):
        return {"key": "needs", "label": "Needs review", "current": True}
    return _flow(pid, st)


def _flow(pid: str, st: str) -> dict:
    if st == "approved":
        return {"key": "approved", "label": "Approved"}
    if st in ("edited", "draft"):
        return {"key": "edited", "label": "Edited"}
    if st == "changes":
        return {"key": "changes", "label": "Changes requested"}
    if st == "pending":
        rv = reviews.get(S.work, pid) or {}
        if not reviews.two_stage(rv) or rv.get("stage") == "management":
            return {"key": "approval", "label": "Pending approval"}
        n = reviews.counts(rv)
        if n["approved"]:
            return {"key": "reviewed", "label": f"Reviewed {n['approved']} of {n['total']}"}
        return {"key": "review", "label": "Review requested"}
    return {"key": "new", "label": "Not started"}


@router.get("")
def dashboard():
    prods = all_products()
    entries = completed.load(S.work)
    created = {**_events("product.create"), **_events("variant.create")}
    submits, oks, approves = _events("product.submit"), _events("product.review_ok"), _events("product.approve")
    reopens = _events("product.reopen")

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
        # Created/Reopened by: whoever reopened it last (also a datasheet imported from the old Master Catalogue),
        # else whoever created it in the app
        c = (created.get(pid) or [None])[0]
        ro = (reopens.get(pid) or [None])[-1]
        how = "created" if c else None
        if ro and (not c or ro["at"] >= c["at"]):
            c, how = ro, "reopened"
        st = stage(pid)
        return {"id": pid, "name": e.get("name") or j.get("name", pid), "cat": j.get("cat", ""),
                "status": st, "downloadable": (st["key"] == "approved" or bool(st.get("current"))) and bool(pdf or docx),
                # recorded as approved, but its PDF / Word are no longer where the record says (moved or deleted)
                "files_missing": bool(e) and not (pdf or docx),
                "approved": bool(pdf or docx) or bool(appr), "pdf": bool(pdf), "docx": bool(docx),
                "pdf_name": products.download_name(pid, e, "pdf") if pdf else None,
                "docx_name": products.download_name(pid, e, "docx") if docx else None,
                "full": products.full_info(pid, e) if e else None,       # the all-pages version, if any
                "approved_at": approved_at if e else None,
                "approved_by": ((appr.get("by") or {}).get("name") or (last or {}).get("user_name")
                                or ("Delivered before the app" if e.get("source") == "detected" else None))
                               if e else None,
                "sent_by": (appr.get("requested_by") or {}).get("name"),
                "reviewed_by": reviewed,
                "created_by": (c or {}).get("user_name") or (c or {}).get("user_email"), "created_at": (c or {}).get("at"),
                "created_how": how, "imported": not created.get(pid)}

    mains = {}
    for pid, j in prods.items():
        if not j.get("parent"):
            mains[pid] = {**info(pid, j), "variants": []}
    shown = lambda r: r["approved"] or r["status"]["key"] != "new"     # approved, or someone is working on it
    for pid, j in prods.items():
        if j.get("parent") and j["parent"] in mains:
            v = info(pid, j)
            if shown(v):
                mains[j["parent"]]["variants"].append(v)
    rows = [m for m in mains.values() if shown(m) or m["variants"]]
    rows.sort(key=lambda m: (m["cat"].lower(), m["name"].lower()))
    for m in rows:
        m["variants"].sort(key=lambda v: v["name"].lower())
    mc = master._last_build()
    built_by = (mc or {}).get("built_by") or ((_events("master.done").get("master") or [None])[-1] or {}).get("user_name")
    with LOCK:
        cc.name_files(S.work)              # files saved as <id>.pdf before: named after the catalogue
    saved = sorted(cc.load(S.work).values(), key=lambda e: e.get("built_at") or e.get("created_at") or "", reverse=True)
    return {"products": rows,
            "master": {"exists": bool(mc and mc.get("exists")), "pdf_name": (mc or {}).get("pdf_name"),
                       "built_at": (mc or {}).get("built_at"), "page_count": (mc or {}).get("page_count"),
                       "product_count": (mc or {}).get("product_count"), "built_by": built_by},
            # custom catalogues built on Catalogues > Custom catalogues, newest first (download only here)
            "catalogues": [{"id": e["id"], "name": e.get("name", ""), "created_by": (e.get("created_by") or {}).get("name"),
                            "created_at": e.get("created_at"), "built_at": e.get("built_at"),
                            "product_count": e.get("product_count"), "page_count": e.get("page_count"),
                            "file_name": cc.file_name(e.get("name", "")),
                            "exists": bool(e.get("pdf")) and Path(e["pdf"]).is_file()} for e in saved]}


@router.get("/download/{pid}/{kind}")
def download(pid: str, kind: str):
    """The approved file (what completed.json points at), logged like any download. Not while a newer version is
    being edited or reviewed: the Dashboard only hands out what is currently approved."""
    st = stage(pid)
    if st["key"] != "approved" and not st.get("current"):
        raise HTTPException(409, f"Not available while the datasheet is {st['label'].lower()}: it can be downloaded "
                                 "once it is approved.")
    return products.download(pid, kind)


@router.get("/master")
def master_pdf():
    return master.download()


@router.get("/catalogue/{cid}")
def catalogue_pdf(cid: str):
    return catalogues.download(cid)
