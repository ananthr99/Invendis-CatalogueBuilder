"""Products: list + status, the editor record, autosave, approve & build, lock/reopen, images, new products."""
import json
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from core import completed, custom_products, reviews
from core.docx_export import build_docx
from core.render import build_catalogue, safe_name
from core.sources import content_key, find_images
from core.timeutil import now_iso

from .. import audit, auth, notify, roles
from ..state import (LOCK, S, SOURCE_TEXT, deep, fresh_record, get_master, get_product, is_locked, next_to_review,
                     pdf_page_png, products, working_record)

router = APIRouter(prefix="/api/products", tags=["products"])
IMG_TYPES = {".webp", ".png", ".jpg", ".jpeg"}
_VOLATILE = {"updated", "status", "approved_at", "created", "conflicts", "_built"}


def _name(pid):
    j = products().get(pid) or {}
    return j.get("name", pid)


def _me(request: Request) -> dict:
    """The signed-in user with role (set by auth.current_user; the local user when sign-in is off)."""
    return getattr(request.state, "user", None) or auth.DEV_USER


def _can_approve(me: dict, cat: str) -> bool:
    """May review someone else's submission: approvers of this category, and management."""
    return me.get("role") == "management" or roles.can_approve(me.get("email", ""), cat)


def _can_build(me: dict, cat: str, pid: str) -> bool:
    """May press Approve & build. Approvers (any category) and management approve their own edits directly, without
    sending them for approval; a product waiting for approval is approved only by its reviewers (_can_approve)."""
    if reviews.is_pending(S.work, pid):
        return _can_approve(me, cat)
    return me.get("role") in ("approver", "management") or _can_approve(me, cat)


def _check_editable(pid):
    """No changes while the product waits for approval (after "changes requested" it is editable again)."""
    if reviews.is_pending(S.work, pid):
        raise HTTPException(409, "This product is waiting for approval. Withdraw it to make changes.")


# sections an approver can comment on (the editor's step names; "general" is separate)
REVIEW_SECTIONS = ("header", "tiles", "hardware", "software", "ordering", "physical", "compliance", "footer", "layout")


def _changed_sections(new, old):
    """Top-level parts of the record that differ (hardware, tiles, footer, …) for the audit log."""
    if not old:
        return []
    keys = (set(new) | set(old)) - _VOLATILE
    return sorted(k for k in keys if new.get(k) != old.get(k))


def _summary(pid, j, status):
    return {"id": pid, "name": j.get("name", pid), "cat": j.get("cat", ""), "status": status,
            "custom": bool(j.get("custom")), "order": j.get("order") or 0}


@router.get("")
def list_products():
    prods = products()
    items = [_summary(pid, j, S.store.status(pid)) for pid, j in prods.items()]
    counts = {k: sum(i["status"] == k for i in items) for k in ("pending", "changes", "approved", "edited", "draft", "new")}
    return {"products": items, "counts": counts}


@router.get("/{pid}")
def open_product(pid: str, request: Request):
    """Everything the product page needs: locked view (delivered files) or the editable record."""
    j = get_product(pid)
    entry = completed.load(S.work).get(pid)
    out = {"id": pid, "status": S.store.status(pid), "json_file": Path(j["_file"]).name, "custom": bool(j.get("custom")),
           "cat": j.get("cat", ""), "next_to_review": next_to_review(pid)}
    if entry:
        pdf, docx = completed.files(entry)
        out["entry"] = {**entry, "source_text": SOURCE_TEXT.get(entry.get("source"), ""),
                        "pdf_exists": bool(pdf), "docx_exists": bool(docx),
                        "pdf_name": pdf.name if pdf else None, "docx_name": docx.name if docx else None,
                        "has_saved_record": bool(S.store.approved(pid))}
        if not entry.get("approval") and entry.get("source") == "app":
            # approved before approvals were recorded with the files: the audit log still knows who it was
            hit = audit.query(limit=1, action="product.approve", entity_id=pid)["items"]
            if hit:
                h = hit[0]
                out["entry"]["approval"] = {"by": {"email": h["user_email"], "name": h["user_name"] or h["user_email"]},
                                            "at": h["last_at"], "requested_by": None}
    out["locked"] = bool(entry and entry.get("locked", True))
    if not out["locked"]:
        out["record"] = working_record(pid)
    out["can_approve"] = _can_build(_me(request), j.get("cat", ""), pid)
    out["approvers"] = roles.approvers_for(j.get("cat", ""))
    rv = reviews.get(S.work, pid)
    if rv:
        out["review"] = rv
    return out


@router.put("/{pid}/draft")
def save_draft(pid: str, rec: dict = Body(...)):
    """Autosave: store the record as a draft when what the page shows has changed."""
    get_product(pid)
    if rec.get("id") != pid:
        raise HTTPException(400, "Record id does not match the product.")
    with LOCK:
        if is_locked(pid):
            raise HTTPException(409, "This product is completed and locked. Reopen it to edit.")
        _check_editable(pid)
        cur = S.store.draft(pid) or S.store.approved(pid)
        changed = cur is None or content_key(rec) != content_key(cur) or rec.get("density") != cur.get("density")
        if changed:
            sections = _changed_sections(rec, cur)
            rec["updated"] = now_iso()
            rec["status"] = "draft"
            S.store.save_draft(rec)
            audit.log("product.edit", "product", pid, rec.get("name") or _name(pid),
                      "Draft saved", {"changed": sections}, merge=True)
        return {"saved": changed, "status": S.store.status(pid), "updated": rec.get("updated")}


@router.post("/{pid}/approve")
def approve(pid: str, request: Request, rec: dict = Body(...)):
    """Approve & build: PDF + HTML + Word into output/<NAME>/, then lock the product as completed.
    Approvers and management (their own edits, any category); while it waits for approval, only its reviewers.
    Editors send it for approval instead."""
    j = get_product(pid)
    if not _can_build(_me(request), j.get("cat", ""), pid):
        if reviews.is_pending(S.work, pid):
            raise HTTPException(403, "This product is waiting for approval by an approver for "
                                     f"{j.get('cat') or 'its category'} or management.")
        raise HTTPException(403, "Editors can't approve: send it for approval instead.")
    if [c for c in rec.get("conflicts") or [] if not c.get("choice")]:
        raise HTTPException(400, "Resolve the source differences first (Sources).")
    if is_locked(pid):
        raise HTTPException(409, "This product is already completed and locked.")
    out_dir = Path(S.P["output_dir"]) / safe_name(rec)
    info = build_catalogue(rec, S.cfg, out_dir)
    info["docx"] = build_docx(rec, S.cfg, out_dir, info)
    me = _me(request)
    with LOCK:
        rec["status"] = "approved"
        rec["approved_at"] = rec["updated"] = now_iso()
        S.store.save_approved(rec)
        rv = reviews.get(S.work, pid)
        approval = {"by": {"email": me.get("email", ""), "name": me.get("name") or me.get("email", "")},
                    "at": rec["approved_at"], "requested_by": rv["by"] if rv else None}
        completed.mark(S.work, pid, rec["name"], info["pdf"], info["docx"], "app", approval=approval)
        reviews.clear(S.work, pid)
    if rv:                  # someone sent it for approval: tell them (before the log entry, which resets "editors since approval")
        notify.safely(notify.approved, pid, rec["name"], approval, rv)
    audit.log("product.approve", "product", pid, rec["name"], f"Built {Path(info['pdf']).name} and Word",
              {"pdf": Path(info["pdf"]).name, "docx": Path(info["docx"]).name,
               "density": info.get("density", 1), "overflow_px": info.get("overflow_px", 0),
               "requested_by": rv["by"]["email"] if rv else None})
    return {"info": {"density": info.get("density", 1), "overflow_px": info.get("overflow_px", 0),
                     "pdf_name": Path(info["pdf"]).name, "docx_name": Path(info["docx"]).name},
            "status": S.store.status(pid), "next_to_review": next_to_review(pid)}

@router.post("/{pid}/submit")
def submit(pid: str, request: Request, body: dict = Body(...)):
    """Send for approval: {"record": {...}, "note": "..."}. The record is saved as the draft and editing is
    locked until it is approved or withdrawn."""
    j = get_product(pid)
    rec = body.get("record") or {}
    if rec.get("id") != pid:
        raise HTTPException(400, "Record id does not match the product.")
    if [c for c in rec.get("conflicts") or [] if not c.get("choice")]:
        raise HTTPException(400, "Resolve the source differences first (Sources).")
    cat = j.get("cat", "")
    with LOCK:
        if is_locked(pid):
            raise HTTPException(409, "This product is completed and locked. Reopen it to make changes.")
        if reviews.is_pending(S.work, pid):
            raise HTTPException(409, "This product is already waiting for approval.")
        rec["updated"] = now_iso()
        rec["status"] = "draft"
        S.store.save_draft(rec)
        approvers = roles.approvers_for(cat)
        rv = reviews.submit(S.work, pid, rec.get("name") or j.get("name", pid), cat, _me(request),
                            str(body.get("note") or ""), approvers)
    audit.log("product.submit", "product", pid, rv["name"],
              f"To {', '.join(approvers)}" if approvers else "No approvers listed (approvers.txt)",
              {"category": cat, "approvers": approvers, "note": rv["note"]})
    notify.safely(notify.submitted, pid, rv["name"], cat, rv)
    return {"status": S.store.status(pid)}


@router.post("/{pid}/withdraw")
def withdraw(pid: str, request: Request):
    """Take a product back from approval so it can be edited again: the person who sent it, or management."""
    j = get_product(pid)
    rv = reviews.get(S.work, pid)
    if not rv or rv.get("state", "pending") != "pending":
        raise HTTPException(409, "This product isn't waiting for approval.")
    me = _me(request)
    if me.get("email", "").lower() != rv["by"]["email"].lower() and me.get("role") != "management":
        raise HTTPException(403, f"Only {rv['by']['name']} (who sent it) or management can withdraw it.")
    with LOCK:
        reviews.clear(S.work, pid)
    audit.log("product.withdraw", "product", pid, j.get("name", pid), f"Sent by {rv['by']['name']}")
    notify.safely(notify.withdrawn, pid, rv.get("name") or j.get("name", pid), j.get("cat", ""), rv, me)
    return {"status": S.store.status(pid)}


@router.post("/{pid}/request-changes")
def request_changes(pid: str, request: Request, body: dict = Body(...)):
    """The approver sends it back: {"comments": {section: text}, "general": "..."} (at least one comment).
    The product becomes editable again, with the comments shown to the editor."""
    j = get_product(pid)
    me = _me(request)
    if not _can_approve(me, j.get("cat", "")):
        raise HTTPException(403, "Only an approver for this category or management can request changes.")
    raw = body.get("comments") or {}
    comments = {k: str(raw[k]).strip()[:2000] for k in REVIEW_SECTIONS if str(raw.get(k) or "").strip()}
    general = str(body.get("general") or "").strip()[:4000]
    if not comments and not general:
        raise HTTPException(400, "Write at least one comment so the editor knows what to change.")
    with LOCK:
        if not reviews.is_pending(S.work, pid):
            raise HTTPException(409, "This product isn't waiting for approval.")
        rv = reviews.request_changes(S.work, pid, me, comments, general)
    parts = list(comments) + (["general"] if general else [])
    audit.log("product.changes", "product", pid, j.get("name", pid),
              f"Sent back to {rv['by']['name']}: {', '.join(parts)}",
              {"comments": comments, "general": general, "requested_by": rv["by"]["email"]})
    notify.safely(notify.changes_requested, pid, rv.get("name") or j.get("name", pid), rv)
    return {"status": S.store.status(pid)}


@router.post("/{pid}/reopen")
def reopen(pid: str):
    with LOCK:
        completed.set_locked(S.work, pid, False)
    audit.log("product.reopen", "product", pid, _name(pid))
    return {"status": S.store.status(pid)}


@router.post("/{pid}/keep-delivered")
def keep_delivered(pid: str):
    """Lock again without building anything; edits stay saved as a draft."""
    _check_editable(pid)
    with LOCK:
        completed.set_locked(S.work, pid, True)
    audit.log("product.keep_delivered", "product", pid, _name(pid), "Locked again without rebuilding")
    return {"status": S.store.status(pid)}


@router.post("/{pid}/discard")
def discard(pid: str):
    """Discard my edits and rebuild from sources."""
    j = get_product(pid)
    _check_editable(pid)
    with LOCK:
        S.store.discard_draft(pid)
    audit.log("product.discard", "product", pid, j.get("name", pid), "Edits discarded, rebuilt from sources")
    return {"record": fresh_record(j), "status": S.store.status(pid)}


@router.post("/{pid}/reimport")
def reimport(pid: str, body: dict = Body(...)):
    """Rebuild the record from the chosen Master Catalogue pages (edits are discarded)."""
    j = get_product(pid)
    _check_editable(pid)
    mc = get_master()
    if not mc:
        raise HTTPException(400, "Master Catalogue PDF not found.")
    bsel, dsel = body.get("brief") or None, int(body.get("detailed") or 0)
    cur = (S.store.draft(pid) or S.store.approved(pid) or {}).get("sources", {})
    d = dsel or None
    if bsel != cur.get("brief_page") and bsel and not dsel:
        d = mc.detailed_for(bsel)
    with LOCK:
        S.store.set_mapping(pid, bsel, d)
    audit.log("product.reimport", "product", pid, j.get("name", pid), f"Brief page {bsel or '-'}, detailed page {d or '-'}",
              {"brief_page": bsel, "detailed_page": d})
    return {"record": fresh_record(j, bsel, d)}


@router.get("/{pid}/images")
def images(pid: str):
    return {"images": [{"path": p, "name": Path(p).name} for p in find_images(get_product(pid), S.P["images_dir"])]}


def _save_upload(up: UploadFile, stem: str, replace_glob: str | None = None):
    ext = Path(up.filename or "").suffix.lower()
    if ext not in IMG_TYPES:
        raise HTTPException(400, f"Unsupported image type {ext or '?'} (use webp, png or jpg).")
    dest = Path(S.P["images_dir"]) / "uploads" / f"{stem}{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if replace_glob:
        for old in dest.parent.glob(replace_glob):
            old.unlink()
    dest.write_bytes(up.file.read())
    return str(dest)


@router.post("/{pid}/image")
def upload_image(pid: str, file: UploadFile = File(...)):
    get_product(pid)
    _check_editable(pid)
    path = _save_upload(file, pid)
    audit.log("product.image", "product", pid, _name(pid), Path(path).name)
    return {"path": path}


@router.post("/{pid}/ordering-image")
def upload_ordering_image(pid: str, file: UploadFile = File(...)):
    get_product(pid)
    _check_editable(pid)
    path = _save_upload(file, f"{pid}_ordering", f"{pid}_ordering.*")
    audit.log("product.ordering_image", "product", pid, _name(pid), Path(path).name)
    return {"path": path}


@router.get("/{pid}/delivered.png")
def delivered_png(pid: str):
    entry = completed.load(S.work).get(pid)
    pdf = completed.files(entry)[0] if entry else None
    if not pdf:
        raise HTTPException(404, "No PDF to preview.")
    return Response(pdf_page_png(str(pdf), pdf.stat().st_mtime), media_type="image/png",
                    headers={"Cache-Control": "no-cache"})


@router.get("/{pid}/download/{kind}")
def download(pid: str, kind: str):
    entry = completed.load(S.work).get(pid)
    if not entry or kind not in ("pdf", "docx"):
        raise HTTPException(404, "Not built yet.")
    pdf, docx = completed.files(entry)
    f = pdf if kind == "pdf" else docx
    if not f:
        raise HTTPException(404, "File not found.")
    mt = "application/pdf" if kind == "pdf" else \
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    audit.log("product.download", "product", pid, entry.get("name") or _name(pid), f"{kind.upper()}: {f.name}")
    # no-store: the URL stays the same after a rebuild, so a cached copy would show the previous version
    return FileResponse(f, media_type=mt, filename=f.name, headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ new products (not on the website)
@router.post("")
def create_product(payload: str = Form(...), image: UploadFile | None = File(None)):
    """payload (JSON): {mode: blank|copy|master, name, cat, desc, order?, specs, additional_specs, use_cases,
    copy_from?, brief?, detailed?}. Creates the product JSON and its first draft; returns the new id."""
    data = json.loads(payload)
    mode = data.get("mode", "blank")
    with LOCK:
        prods = products()
        src_j = prods.get(data.get("copy_from")) if mode == "copy" else None
        if mode == "copy" and not src_j:
            raise HTTPException(400, "Pick the product to copy.")
        if src_j:  # copy the source product's specs so "rebuild from sources" still gives a full record
            from core.custom_products import SPEC_FIELDS
            if not any((data.get("specs") or {}).values()):
                data["specs"] = {f: src_j.get(f, "") for f in SPEC_FIELDS}
            data["additional_specs"] = data.get("additional_specs") or src_j.get("additional_specs") or []
            data["use_cases"] = data.get("use_cases") or src_j.get("use_cases") or []
            data["cat"] = data.get("cat") or src_j.get("cat")
        next_order = max([j.get("order") or 0 for j in prods.values() if (j.get("order") or 0) < 900] + [0]) + 1
        try:
            j = custom_products.create(S.P["json_dir"], data, prods.keys(), next_order)
        except ValueError as e:
            raise HTTPException(400, str(e))
        pid = j["id"]
        img_path = _save_upload(image, pid) if image and image.filename else None

        mc = get_master()
        if mode == "master" and mc and data.get("brief"):
            brief = int(data["brief"])
            detailed = int(data.get("detailed") or 0) or mc.detailed_for(brief)
        else:
            brief = detailed = None
        S.store.set_mapping(pid, brief, detailed)   # never auto-match a new product to another product's page
        j["_file"] = str(Path(S.P["json_dir"]) / "custom" / f"{pid}.json")

        if src_j:
            rec = deep(working_record(src_j["id"]))
            for k in ("approved_at", "updated", "footer_saved"):
                rec.pop(k, None)
            rec.update(id=pid, name=j["name"], order=j["order"], conflicts=[], status="draft",
                       created=now_iso(),
                       sources={"json": pid, "brief_page": None, "detailed_page": None, "match": f"copy of {src_j['name']}"})
            if data.get("desc"):
                rec["description"] = j["desc"]
            if img_path:
                rec["image"] = img_path
        else:
            rec = fresh_record(j, brief, detailed) if brief else fresh_record(j)
            if img_path:
                rec["image"] = img_path
            if mode == "master":
                rec["name"] = j["name"]
        rec["updated"] = now_iso()
        S.store.save_draft(rec)
    how = {"copy": f"Copy of {src_j['name']}" if src_j else "Copy",
           "master": f"From Master Catalogue page {brief}"}.get(mode, "From scratch")
    audit.log("product.create", "product", pid, j["name"], how,
              {"mode": mode, "category": j.get("cat"), "copied_from": src_j["id"] if src_j else None})
    return {"id": pid}


@router.delete("/{pid}")
def delete_product(pid: str):
    """Delete a product created in this app: its JSON, draft, approved record and completed entry.
    Built files in the output folder are kept."""
    get_product(pid)
    name = _name(pid)
    with LOCK:
        try:
            custom_products.delete(S.P["json_dir"], pid)
        except ValueError as e:
            raise HTTPException(400, str(e))
        S.store.discard_draft(pid)
        (Path(S.work) / "approved" / f"{pid}.json").unlink(missing_ok=True)
        completed.remove(S.work, pid)
        reviews.clear(S.work, pid)
        m = S.store.mappings()
        if m.pop(pid, None) is not None:
            S.store._write(S.store.map_file, m)
    audit.log("product.delete", "product", pid, name, "Built files in the output folder were kept")
    return {"ok": True}
