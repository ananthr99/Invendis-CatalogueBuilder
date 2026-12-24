"""Master Catalogue: cover + index settings, product mapping, preview, and merging all datasheets into one PDF."""
import base64
import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse

from core import completed, mc_state
from core.assemble import _prepare_logos, build_cover_pdf, build_index_pdf, build_master_catalogue, scan_output_dir
from core.sources import ROOT, relocate

from .. import audit, jobs
from ..state import LOCK, S

router = APIRouter(prefix="/api/master-catalogue", tags=["master catalogue"])
LAST_BUILD = "mc_last_build.json"     # in the work folder: the most recent Master Catalogue build, for downloading


def _last_build():
    """The most recent build ({pdf, pdf_name, built_at, page_count, product_count, categories, exists}) or None."""
    f = Path(S.work) / LAST_BUILD
    if not f.exists():
        return None
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    info["pdf"] = relocate(info.get("pdf") or "")
    info["exists"] = bool(info["pdf"]) and Path(info["pdf"]).is_file()
    return info


def _safe_filename(name):
    """A plain file name ending in .pdf: no folders, nothing that could escape the output location."""
    name = Path(str(name or "").replace("\\", "/")).name.strip()
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        name = "master_catalogue"
    return name if name.lower().endswith(".pdf") else f"{name}.pdf"


def _abs(p):
    if not p:
        return None
    p = Path(p)
    return str(p if p.is_absolute() else ROOT / p)


def _scan(output_dir):
    """The approved datasheets in the output folder (the Master Catalogue is built from these only)."""
    try:
        d = _abs(output_dir)
        rows = scan_output_dir(d, completed.approved_folders(S.work)) if d and Path(d).exists() else []
    except Exception:
        rows = []
    return [{"page": pg, "pdf": pdf, "product": name, "category": cat} for pg, pdf, name, cat in sorted(rows)]


def _skipped(output_dir):
    """Folders in the output folder that are left out because they aren't an approved catalogue
    (never approved, deleted or renamed products, files copied in by hand)."""
    d = _abs(output_dir)
    if not d or not Path(d).is_dir():
        return []
    ok = completed.approved_folders(S.work)
    return sorted(f.name for f in Path(d).iterdir()
                  if f.is_dir() and str(f.resolve()) not in ok and (any(f.glob("*.pdf")) or any(f.glob("master/*.pdf"))))


@router.get("")
def get_state():
    logo_dir = ROOT / "data" / "images"
    inv = next(logo_dir.glob("invendis*"), None) if logo_dir.exists() else None
    if not inv and (ROOT / "invendis_logo.png").exists():
        inv = ROOT / "invendis_logo.png"
    sil = next(logo_dir.glob("silbo*"), None) if logo_dir.exists() else None
    return {"settings": mc_state.load(S.work),
            "defaults": {"inv_logo": str(inv or ""), "sil_logo": str(sil or ""), "output_dir": str(S.P["output_dir"])},
            "last_build": _last_build()}


@router.get("/download")
def download():
    """Download the most recent Master Catalogue PDF (the server's output folder isn't reachable by users)."""
    info = _last_build()
    if not info or not info["exists"]:
        raise HTTPException(404, "No Master Catalogue has been built yet (or its PDF was removed). Build it again.")
    pdf = Path(info["pdf"])
    audit.log("master.download", "master", "master", "Master Catalogue", f"PDF: {pdf.name}")
    # no-store: the URL is the same after every rebuild, so a cached copy would show the previous catalogue
    return FileResponse(pdf, media_type="application/pdf", filename=pdf.name, headers={"Cache-Control": "no-store"})


@router.get("/scan")
def scan(output_dir: str):
    return {"products": _scan(output_dir), "skipped": _skipped(output_dir)}


@router.put("/settings")
def save_settings(settings: dict = Body(...)):
    with LOCK:
        mc_state.save(S.work, settings)
    audit.log("master.settings", "master", "master", "Master Catalogue", "Cover / index / mapping saved", merge=True)
    return {"ok": True}


def _png_b64(path):
    doc = pymupdf.open(path)
    return base64.b64encode(doc[0].get_pixmap(matrix=pymupdf.Matrix(1.8, 1.8)).tobytes("png")).decode()


@router.post("/preview")
def preview(body: dict = Body(...)):
    settings = body["settings"]
    inv, sil = _abs(body.get("inv_logo")), _abs(body.get("sil_logo"))
    with LOCK:
        mc_state.save(S.work, settings)
    tmp = Path(tempfile.mkdtemp())
    cover, index = str(tmp / "prev_cover.pdf"), str(tmp / "prev_index.pdf")
    try:
        _prepare_logos(inv, sil)
        build_cover_pdf(cover, inv, sil, settings=settings)
        scanned = [(r["page"], r["pdf"], r["product"], r["category"]) for r in _scan(body.get("output_dir"))]
        prods = scanned or [(i + 1, "", f"Product {i + 1}", cat)
                            for i, cat in enumerate(["Edge Computers"] * 3 + ["Routers"] * 2)]
        build_index_pdf(index, prods, page_offset=2, invendis_logo=inv, settings=settings)
        return {"cover": _png_b64(cover), "index": _png_b64(index)}
    except Exception as e:
        raise HTTPException(500, f"Preview failed: {e}")


def _build(progress, body):
    out_dir = _abs(body.get("output_dir")) or str(S.P["output_dir"])
    out_pdf = str(Path(out_dir).parent / _safe_filename(body.get("filename")))
    res = build_master_catalogue(output_dir=out_dir, out_pdf=out_pdf, invendis_logo=_abs(body.get("inv_logo")),
                                 silbo_logo=_abs(body.get("sil_logo")), work_dir=str(S.work),
                                 progress_callback=progress, settings=body["settings"],
                                 only=completed.approved_folders(S.work))     # approved datasheets only
    res["pdf_name"] = Path(res["pdf"]).name
    res["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    keep = {k: res.get(k) for k in ("pdf", "pdf_name", "built_at", "page_count", "product_count", "categories")}
    with LOCK:
        (Path(S.work) / LAST_BUILD).write_text(json.dumps(keep, indent=2, ensure_ascii=False), encoding="utf-8")
    audit.log("master.done", "master", "master", "Master Catalogue", res["pdf_name"],
              {k: v for k, v in res.items() if isinstance(v, (str, int, float))})
    return res


@router.post("/build")
def build(body: dict = Body(...)):
    with LOCK:
        mc_state.save(S.work, body["settings"])
    audit.log("master.build", "master", "master", "Master Catalogue", body.get("filename") or "master_catalogue.pdf")
    return jobs.start(_build, body)
