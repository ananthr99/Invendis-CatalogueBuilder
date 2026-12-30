"""Custom catalogues: choose approved datasheets (main products and variants), arrange them, set the cover text,
name it and build one PDF (cover, index grouped by category, the datasheets numbered in that order). Every built
catalogue is kept, so anyone can download it again, rebuild it with the latest approved datasheets, or start a new
one from it. For the people added in Settings (members); everyone of them sees all of them; the creator and admins
can delete one.

  GET    /api/catalogues                    saved catalogues (newest first) + the datasheets that can be chosen
  POST   /api/catalogues/preview            cover + first index page as PNG, for {cover, items}
  POST   /api/catalogues/build              {name, cover, items} -> a job; saves a new catalogue
  POST   /api/catalogues/{id}/rebuild       same name, cover and datasheets, with their latest approved versions
  GET    /api/catalogues/{id}/download      the PDF, named <name>.pdf
  DELETE /api/catalogues/{id}               the creator or an admin
"""
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse

from core import custom_catalogues as cc
from core import mc_state, variants
from core.assemble import _prepare_logos, assign_pages, build_catalogue_pdf, build_cover_pdf, build_index_pdf, \
    group_by_category
from core.timeutil import now_iso

from .. import audit, auth, catalogue_data, jobs, roles
from ..state import LOCK, S, all_products

router = APIRouter(prefix="/api/catalogues", tags=["custom catalogues"])
MAX_ITEMS = 400


def _me(request: Request) -> dict:
    return getattr(request.state, "user", None) or auth.DEV_USER


def _who(u: dict) -> dict:
    return {"email": u.get("email", ""), "name": u.get("name") or u.get("email", "")}


def _can_delete(e: dict, me: dict) -> bool:
    email = (me.get("email") or "").lower()
    return bool(email) and (email == ((e.get("created_by") or {}).get("email") or "").lower()
                            or roles.is_admin(email) or me is auth.DEV_USER)


def _choices(ds: dict) -> list[dict]:
    """The datasheets that can be chosen: main products by category and name, each followed by its variants
    (variants whose main product isn't approved come last, by main product)."""
    from .dashboard import stage
    prods = all_products()
    out = []
    for pid, d in ds.items():
        st = stage(pid)
        out.append({"id": pid, "name": d["name"], "category": d["category"], "pages": d["pages"],
                    "full_pages": (d.get("full") or {}).get("pages") or 0,     # with its additional pages
                    "parent": d["parent"], "variant": bool(d["parent"]),
                    "parent_name": (ds.get(d["parent"]) or prods.get(d["parent"]) or {}).get("name", "") if d["parent"] else "",
                    # a newer version is being edited or reviewed: the catalogue uses the last approved one
                    "newer": st["key"] not in ("approved", "needs"), "status": st["label"]})
    by_name = lambda c: c["name"].lower()  # noqa: E731
    vs: dict[str, list] = {}
    for c in out:
        if c["variant"]:
            vs.setdefault(c["parent"], []).append(c)
    res = []
    for m in sorted((c for c in out if not c["variant"]), key=lambda c: (c["category"].lower(), by_name(c))):
        res += [m] + sorted(vs.pop(m["id"], []), key=by_name)
    for _, lst in sorted(vs.items(), key=lambda kv: kv[1][0]["parent_name"].lower()):
        res += sorted(lst, key=by_name)
    return res


def _view(e: dict, ds: dict, me: dict) -> dict:
    changed = [pid for pid in e.get("items", []) if pid in ds and ds[pid]["version"] != (e.get("versions") or {}).get(pid)]
    gone = [pid for pid in e.get("items", []) if pid not in ds]
    pdf = Path(e.get("pdf") or "")
    return {k: e.get(k) for k in ("id", "name", "items", "cover", "created_by", "created_at", "built_by", "built_at",
                                  "page_count", "product_count", "warnings")} | {
        "full": sorted(i for i in _full_ids(e) if (ds.get(i) or {}).get("full")),   # those with additional pages
        "exists": pdf.is_file(), "file_name": cc.file_name(e.get("name", "")),
        "changed": len(changed), "unavailable": len(gone), "can_delete": _can_delete(e, me)}


@router.get("")
def list_catalogues(request: Request):
    me = _me(request)
    with LOCK:
        cc.name_files(S.work)              # files saved as <id>.pdf before: named after the catalogue
    ds = catalogue_data.datasheets()
    saved = sorted(cc.load(S.work).values(), key=lambda e: e.get("created_at") or "", reverse=True)
    return {"catalogues": [_view(e, ds, me) for e in saved], "choices": _choices(ds),
            "defaults": {k: v for k, v in mc_state.load(S.work).items() if k in cc.COVER_KEYS}}


def _full_ids(body: dict) -> set:
    """The datasheets that go in with all their pages (each chosen per datasheet; the others: page 1 only).
    {"full": [ids]}; a catalogue saved with {"pages_mode": "all"} (before the choice was per datasheet): all of them."""
    body = body or {}
    if isinstance(body.get("full"), list):
        return {str(i) for i in body["full"]}
    return set(body.get("items") or []) if body.get("pages_mode") == "all" else set()


def _items(ids: list[str], ds: dict, settings: dict, full: set = frozenset()) -> tuple[list[dict], list[str]]:
    """The chosen datasheets in order (once each), as the index shows them, those in `full` with all their pages;
    and the ids that can't be used."""
    seen, items, bad = set(), [], []
    for pid in ids:
        if pid in seen:
            continue
        seen.add(pid)
        if pid in ds:
            mode = "all" if pid in full else "first"
            items.append(catalogue_data.for_index(catalogue_data.with_pages(ds[pid], mode), settings))
        else:
            bad.append(pid)
    return items, bad


def _settings(cover: dict) -> dict:
    """The Master Catalogue settings (contact details, display names) with this catalogue's cover text."""
    s = mc_state.load(S.work)
    return {**s, **{k: v for k, v in cc.clean_cover(cover).items() if v or k in ("eyebrow", "tagline")}}


def _footer(settings: dict) -> str:
    return " ".join(x for x in (settings.get("title_top"), settings.get("title_main"), settings.get("year")) if x)


@router.post("/preview")
def preview(body: dict = Body(...)):
    from .master import _png_b64
    settings = _settings(body.get("cover"))
    items, _ = _items(list(body.get("items") or [])[:MAX_ITEMS], catalogue_data.datasheets(), settings, _full_ids(body))
    inv, sil = catalogue_data.logos()
    tmp = Path(tempfile.mkdtemp())
    cover, index = str(tmp / "cover.pdf"), str(tmp / "index.pdf")
    try:
        _prepare_logos(inv, sil)
        build_cover_pdf(cover, inv, sil, settings=settings)
        placed = assign_pages(items) if items else []
        _, _, n = build_index_pdf(index, group_by_category(placed), invendis_logo=inv, settings=settings,
                                  footer_label=_footer(settings))
        return {"cover": _png_b64(cover), "index": _png_b64(index), "index_pages": n,
                "pages": [{"id": it["id"], "page": it["page"]} for it in placed]}
    except Exception as e:
        raise HTTPException(500, f"Preview failed: {e}")


def _build(progress, cid: str, name: str, cover: dict, ids: list[str], me: dict, rebuild: bool, full: set = frozenset()):
    settings = _settings(cover)
    ds = catalogue_data.datasheets()
    items, bad = _items(ids, ds, settings, full)
    # with all pages: those chosen that have additional pages (the others have only one page anyway)
    full = sorted(it["id"] for it in items if it["id"] in full and ds[it["id"]].get("full"))
    if not items:
        raise ValueError("None of the chosen datasheets is approved any more, so there is nothing to build.")
    with LOCK:
        out = cc.pdf_path(S.P["output_dir"], name, cid, cc.load(S.work))     # output/_catalogues/<name>.pdf
    part = out.parent / f".{cid}.building.pdf"
    inv, sil = catalogue_data.logos()
    res = build_catalogue_pdf(items, str(part), settings, invendis_logo=inv, silbo_logo=sil,
                              min_density=S.cfg.get("min_density", 0.86), footer_label=_footer(settings),
                              progress_callback=progress)
    os.replace(part, out)
    prods = all_products()
    skipped = [(prods.get(pid) or {}).get("name", pid) for pid in bad]
    with LOCK:
        reg = cc.load(S.work)
        e = reg.get(cid) or {"id": cid, "created_by": _who(me), "created_at": now_iso()}
        old = Path(e.get("pdf") or "")
        if old.name and old.resolve() != out.resolve():
            old.unlink(missing_ok=True)          # its earlier file (named by id, from before)
        e.update(name=name, items=[it["id"] for it in items] if not rebuild else e.get("items", ids),
                 cover=cc.clean_cover(cover), built_by=_who(me), built_at=now_iso(), pdf=str(out), full=full,
                 page_count=res["page_count"], product_count=res["product_count"],
                 versions={it["id"]: ds[it["id"]]["version"] for it in items},
                 warnings=res["warnings"] + [f"{n}: not approved any more, left out" for n in skipped])
        reg[cid] = e
        cc.save(S.work, reg)
    audit.log("catalogue.rebuild" if rebuild else "catalogue.build", "catalogue", cid, name,
              f"{res['product_count']} datasheets, {res['page_count']} pages"
              + (f" ({len(full)} with all their pages)" if full else ""),
              {"items": [it["id"] for it in items], "left_out": skipped, "all_pages": full})
    return {"id": cid, "name": name, "page_count": res["page_count"], "product_count": res["product_count"],
            "warnings": e["warnings"], "file_name": cc.file_name(name)}


@router.post("/build")
def build(request: Request, body: dict = Body(...)):
    name = str(body.get("name") or "").strip()[:150]
    ids = [str(i) for i in (body.get("items") or [])][:MAX_ITEMS]
    if not name:
        raise HTTPException(400, "Give the catalogue a name.")
    if not ids:
        raise HTTPException(400, "Choose at least one datasheet.")
    ds = catalogue_data.datasheets()
    bad = [i for i in ids if i not in ds]
    if bad:
        raise HTTPException(400, "These aren't approved datasheets (any more): " + ", ".join(bad))
    return jobs.start(_build, cc.new_id(), name, body.get("cover") or {}, ids, _me(request), False, _full_ids(body))


@router.post("/{cid}/rebuild")
def rebuild(cid: str, request: Request):
    e = cc.load(S.work).get(cid)
    if not e:
        raise HTTPException(404, "That catalogue no longer exists.")
    return jobs.start(_build, cid, e["name"], e.get("cover") or {}, e.get("items") or [], _me(request), True,
                      _full_ids(e))


@router.get("/{cid}/download")
def download(cid: str):
    e = cc.load(S.work).get(cid)
    pdf = Path((e or {}).get("pdf") or "")
    if not e or not pdf.is_file():
        raise HTTPException(404, "This catalogue's PDF isn't on the server any more: rebuild it.")
    name = cc.file_name(e["name"])
    audit.log("catalogue.download", "catalogue", cid, e["name"], f"PDF: {name}")
    return FileResponse(pdf, media_type="application/pdf", filename=name, headers={"Cache-Control": "no-store"})


@router.delete("/{cid}")
def delete(cid: str, request: Request):
    me = _me(request)
    with LOCK:
        reg = cc.load(S.work)
        e = reg.get(cid)
        if not e:
            raise HTTPException(404, "That catalogue no longer exists.")
        if not _can_delete(e, me):
            raise HTTPException(403, "Only the person who created it, or an admin, can delete it.")
        reg.pop(cid)
        cc.save(S.work, reg)
    if e.get("pdf"):
        Path(e["pdf"]).unlink(missing_ok=True)
    audit.log("catalogue.delete", "catalogue", cid, e["name"], f"{e.get('product_count', 0)} datasheets")
    return {"ok": True}
