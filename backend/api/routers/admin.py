"""Workspace tools: completed register, batch rebuild, shared footer, background jobs, file downloads."""
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse

from core import completed, variants
from core.docx_export import build_docx_versions
from core.footer import save_shared_footer, shared_footer
from core.render import build_catalogue, safe_name

from .. import audit, jobs
from ..state import LOCK, S, parent_base, products, safe_path, variant_outdated, variant_record

router = APIRouter(prefix="/api", tags=["admin"])


@router.get("/completed")
def completed_list():
    reg = completed.load(S.work)
    prods = products()
    items = [{"id": p, **e, "pdf": None, "docx": None} for p, e in reg.items()]
    items.sort(key=lambda e: e.get("generated_at", ""), reverse=True)
    others = [{"id": p, "name": j.get("name", p)} for p, j in prods.items() if p not in reg]
    return {"completed": items, "not_completed": others}


@router.post("/completed/scan")
def scan():
    """Register catalogues already in the output folder as completed (locked)."""
    with LOCK:
        found = completed.detect(products(), S.store, S.P["output_dir"], S.work)
    if found:
        audit.log("completed.scan", "completed", "", "", f"{len(found)} datasheet(s) in the output folder marked completed",
                  {"products": found})
    return {"found": found}


@router.post("/completed/mark")
def mark(body: dict = Body(...)):
    """Mark products as completed by hand (catalogue made elsewhere)."""
    prods = products()
    ids = [p for p in body.get("ids") or [] if p in prods]
    with LOCK:
        for p in ids:
            completed.mark(S.work, p, prods[p].get("name", p), source="manual")
    for p in ids:
        audit.log("completed.mark", "product", p, prods[p].get("name", p), "Marked completed by hand")
    return {"ok": True}


def _rebuild(progress, include_earlier):
    """Re-render completed products from their saved records (as app.py's rebuild_completed), e.g. after a shared
    footer or template change, which needs no approval. Approved variant datasheets are re-rendered too, exactly as
    approved; one whose main product changed since is skipped (an approver rebuilds it: "needs update")."""
    reg = completed.load(S.work)
    todo = [p for p in products() if p in reg and S.store.approved(p)
            and (reg[p].get("source") == "app" or include_earlier)]
    vtodo, skipped = [], []
    for vid in variants.load(S.work):
        e, ad = reg.get(vid), S.store.approved(vid)
        if not e or not e.get("locked", True) or not ad or S.store.draft(vid):
            continue                                    # not approved, or being edited: nothing delivered to redo
        (skipped if variant_outdated(vid) else vtodo).append(vid)
    total = max(len(todo) + len(vtodo), 1)
    for i, p in enumerate(todo):
        r = S.store.approved(p)
        progress(i / total, r["name"])
        od = Path(S.P["output_dir"]) / safe_name(r)
        info = build_catalogue(r, S.cfg, od)
        info["docx"], info["full_docx"] = build_docx_versions(r, S.cfg, od, info)
        with LOCK:
            completed.mark(S.work, p, r["name"], info["pdf"], info["docx"], reg[p].get("source", "app"), full={"pdf": info.get("full_pdf"), "docx": info.get("full_docx"), "pages": info.get("pages", 1)})
    for k, vid in enumerate(vtodo):
        parent = variants.parent_of(vid)
        base = parent_base(parent)
        r = variant_record(vid, base, (S.store.approved(vid) or {}).get("overrides") or {})
        progress((len(todo) + k) / total, r["name"])
        od = Path(S.P["output_dir"]) / safe_name(base) / "variants" / safe_name(r)
        info = build_catalogue(r, S.cfg, od, master=False)
        info["docx"], info["full_docx"] = build_docx_versions(r, S.cfg, od, info)
        with LOCK:       # keeps the approval (who / when): the content is what was approved
            completed.mark(S.work, vid, r["name"], info["pdf"], info["docx"], reg[vid].get("source", "app"), full={"pdf": info.get("full_pdf"), "docx": info.get("full_docx"), "pages": info.get("pages", 1)})
    names = {v: variants.load(S.work).get(v, {}).get("part", v) for v in skipped}
    audit.log("rebuild.done", "rebuild", "", "", f"Rebuilt {len(todo)} datasheet(s) and {len(vtodo)} variant datasheet(s)"
              + (f"; {len(skipped)} variant(s) need an approver first" if skipped else ""),
              {"products": todo, "variants": vtodo, "skipped_variants": skipped, "include_earlier": include_earlier})
    return {"rebuilt": len(todo) + len(vtodo), "products": len(todo), "variants": len(vtodo),
            "skipped": [names[v] for v in skipped]}


@router.post("/jobs/rebuild")
def rebuild(body: dict = Body(default={})):
    audit.log("rebuild.start", "rebuild", "", "", "Rebuild all completed datasheets"
              + (" (including earlier versions)" if body.get("include_earlier") else ""))
    return jobs.start(_rebuild, bool(body.get("include_earlier")))


@router.get("/jobs/{jid}")
def job(jid: str):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404, "Unknown job")
    return j


@router.get("/footer/shared")
def get_footer():
    return shared_footer(S.cfg)


@router.put("/footer/shared")
def put_footer(values: dict = Body(...)):
    """Saved to config.yaml; the preview uses it at once, completed files only when rebuilt."""
    before = shared_footer(S.cfg)
    with LOCK:
        save_shared_footer(values)
        S.reload()
    after = shared_footer(S.cfg)
    changes = {k: {"from": before.get(k), "to": after.get(k)} for k in after if before.get(k) != after.get(k)}
    if changes:
        audit.log("footer.update", "footer", "shared", "Shared footer", ", ".join(changes), changes)
    return shared_footer(S.cfg)


IMAGE_TYPES = {".webp", ".png", ".jpg", ".jpeg", ".gif", ".svg"}


@router.get("/file")
def file(path: str, download: bool = True):
    """Product and ordering images for the editor. Catalogue PDF/Word files are NOT served here: they are
    downloaded through /api/products/<id>/download, which only offers approved files."""
    p = safe_path(path)
    if p.suffix.lower() not in IMAGE_TYPES:
        raise HTTPException(404, "File not found")
    if download:
        audit.log("product.download", "file", "", p.name, f"File: {p.name}")
    return FileResponse(p, filename=p.name if download else None)
