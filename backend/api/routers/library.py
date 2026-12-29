"""Shared lists the editor needs: icons, logo library, compliance presets, categories, footer, Master PDF pages."""
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from core import compliance
from core.custom_products import SPEC_FIELDS
from core.footer import FIELDS, shared_footer
from core.icons import BADGE_ICONS, COMPLIANCE_ICONS, TILE_ICONS, delete_logo, icon_png, logo_files, save_logo
from core.render import DEFAULT_SIDE, MOVABLE

from .. import audit
from ..state import LOCK, S, get_master, pdf_page_png, products

router = APIRouter(prefix="/api", tags=["library"])

SEC_NAMES = {"management": "Management Function", "physical": "Physical specifications", "ordering": "Ordering information",
             "usecases": "Use cases", "compliance": "Compliance"}


@router.get("/meta")
def meta():
    cfg = S.cfg
    mc = get_master()
    cats = list(dict.fromkeys(list((cfg.get("categories") or {}).keys())
                              + sorted({j.get("cat") for j in products().values() if j.get("cat")})))
    return {
        "icons": {"tile": TILE_ICONS, "badge": BADGE_ICONS, "compliance": COMPLIANCE_ICONS},
        "logos": [f"logo:{n}" for n in logo_files()],
        "presets": compliance.presets(cfg),
        "categories": cats,
        "footer_fields": {f: label for f, (_, _, label) in FIELDS.items()},
        "shared_footer": shared_footer(cfg),
        "movable": MOVABLE, "default_side": DEFAULT_SIDE, "section_names": SEC_NAMES,
        "min_density": cfg.get("min_density", 0.86),
        "spec_fields": SPEC_FIELDS,
        "master": {"exists": bool(mc), "name": Path(S.P["master_pdf"]).name, "pages": len(mc.pages) if mc else 0,
                   "briefs": [{"number": p.number, "title": p.title, "detailed": mc.detailed_for(p.number)}
                              for p in mc.briefs()] if mc else []},
        "paths": {k: str(v) for k, v in S.P.items()},
    }


@router.get("/icons/{name}")
def icon(name: str, color: str = "#111111", px: int = 96):
    name = unquote(name).removesuffix(".png")
    return Response(icon_png(name, color, px), media_type="image/png", headers={"Cache-Control": "max-age=300"})


@router.get("/master/page/{n}.png")
def master_page(n: int, zoom: float = 1.2):
    mc = get_master()
    if not mc or not 1 <= n <= len(mc.pages):
        raise HTTPException(404, "No such page")
    p = Path(S.P["master_pdf"])
    return Response(pdf_page_png(str(p), p.stat().st_mtime, n - 1, zoom), media_type="image/png")


# ------------------------------------------------------------------ logo library (assets/logos)
@router.get("/logos")
def logos():
    return {"logos": [f"logo:{n}" for n in logo_files()]}


@router.post("/logos")
def add_logo(name: str = Form(""), file: UploadFile = File(...)):
    try:
        with LOCK:
            logo = save_logo(name.strip(), file.file.read(), file.filename or "logo.png")
        audit.log("logo.add", "logo", str(logo), str(logo).removeprefix("logo:"), file.filename or "")
        return {"logo": logo}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/logos/{name}")
def remove_logo(name: str):
    with LOCK:
        delete_logo(unquote(name))
    audit.log("logo.delete", "logo", unquote(name), unquote(name))
    return {"ok": True}


# ------------------------------------------------------------------ compliance
@router.post("/compliance/preset-row")
def preset_row(body: dict = Body(...)):
    row = compliance.preset_row(body["key"], S.cfg, body.get("ip", ""))
    return row or {"show": True, "icon": "shield", "label": "IP rating"}


@router.post("/compliance/defaults")
def default_rows(body: dict = Body(...)):
    """The default marks for a product (config.yaml default_compliance, or its category's own list)."""
    cat_cfg = (S.cfg.get("categories") or {}).get(body.get("cat"), {})
    return compliance.default_rows(S.cfg, cat_cfg, body.get("ip", ""))
