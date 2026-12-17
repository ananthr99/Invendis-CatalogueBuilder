"""Master Catalogue: cover + index settings, product mapping, preview, and merging all datasheets into one PDF."""
import base64
import tempfile
from pathlib import Path

import pymupdf
from fastapi import APIRouter, Body, HTTPException

from core import mc_state
from core.assemble import _prepare_logos, build_cover_pdf, build_index_pdf, build_master_catalogue, scan_output_dir
from core.sources import ROOT

from .. import audit, jobs
from ..state import LOCK, S

router = APIRouter(prefix="/api/master-catalogue", tags=["master catalogue"])


def _abs(p):
    if not p:
        return None
    p = Path(p)
    return str(p if p.is_absolute() else ROOT / p)


def _scan(output_dir):
    try:
        d = _abs(output_dir)
        rows = scan_output_dir(d) if d and Path(d).exists() else []
    except Exception:
        rows = []
    return [{"page": pg, "pdf": pdf, "product": name, "category": cat} for pg, pdf, name, cat in sorted(rows)]


@router.get("")
def get_state():
    logo_dir = ROOT / "data" / "images"
    inv = next(logo_dir.glob("invendis*"), None) if logo_dir.exists() else None
    if not inv and (ROOT / "invendis_logo.png").exists():
        inv = ROOT / "invendis_logo.png"
    sil = next(logo_dir.glob("silbo*"), None) if logo_dir.exists() else None
    return {"settings": mc_state.load(S.work),
            "defaults": {"inv_logo": str(inv or ""), "sil_logo": str(sil or ""), "output_dir": str(S.P["output_dir"])}}


@router.get("/scan")
def scan(output_dir: str):
    return {"products": _scan(output_dir)}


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
    out_pdf = str(Path(out_dir).parent / (body.get("filename") or "master_catalogue.pdf"))
    res = build_master_catalogue(output_dir=out_dir, out_pdf=out_pdf, invendis_logo=_abs(body.get("inv_logo")),
                                 silbo_logo=_abs(body.get("sil_logo")), work_dir=str(S.work),
                                 progress_callback=progress, settings=body["settings"])
    res["pdf_name"] = Path(res["pdf"]).name
    audit.log("master.done", "master", "master", "Master Catalogue", res["pdf_name"],
              {k: v for k, v in res.items() if isinstance(v, (str, int, float))})
    return res


@router.post("/build")
def build(body: dict = Body(...)):
    with LOCK:
        mc_state.save(S.work, body["settings"])
    audit.log("master.build", "master", "master", "Master Catalogue", body.get("filename") or "master_catalogue.pdf")
    return jobs.start(_build, body)
