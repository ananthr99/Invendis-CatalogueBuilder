"""Products: list + status, the editor record, autosave, approve & build, lock/reopen, images, new products."""
import copy
import json
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from core import compliance, completed, custom_products, record_diff, reviews, variants
from core.docx_export import build_docx_versions
from core.render import build_catalogue, safe_name
from core.sources import content_key, find_images, hidden_images, hide_image
from core.timeutil import now_iso

from .. import audit, auth, edit_locks, notify, roles, workflow
from ..state import (LOCK, S, SOURCE_TEXT, all_products, deep, fresh_record, get_master, get_product, is_locked,
                     next_to_review, parent_base, pdf_page_png, products, variant_doc, variant_outdated,
                     variant_overrides, variant_record, working_record)
from .. import jobs

router = APIRouter(prefix="/api/products", tags=["products"])
IMG_TYPES = {".webp", ".png", ".jpg", ".jpeg"}
_VOLATILE = {"updated", "status", "approved_at", "created", "conflicts", "_built"}


def _name(pid):
    if variants.is_variant(pid):
        v = variants.load(S.work).get(pid) or {}
        return v.get("part", pid)
    j = products().get(pid) or {}
    return j.get("name", pid)




def _me(request: Request) -> dict:
    """The signed-in user with role (set by auth.current_user; the local user when sign-in is off)."""
    return getattr(request.state, "user", None) or auth.DEV_USER


def _waiting(pid: str, rv: dict | None = None) -> dict | None:
    """The review request if the datasheet is waiting (pending), else None."""
    rv = rv if rv is not None else reviews.get(S.work, pid)
    return rv if rv and rv.get("state", "pending") == "pending" else None


def _old_rules(me: dict, rv: dict) -> bool:
    """A request sent before the two stages: any one of its approvers, or management, decides it."""
    return me.get("role") == "management" or (me.get("email") or "").lower() in (rv.get("approvers") or [])


def _reviewer_turn(me: dict, pid: str, rv: dict | None = None) -> bool:
    """Two stages, first stage: this person is a picked reviewer who hasn't answered yet."""
    rv = _waiting(pid, rv)
    return bool(rv) and reviews.two_stage(rv) and rv.get("stage") == "review" \
        and reviews.reviewer_state(rv, me.get("email")) == "pending"


def _final_turn(me: dict, pid: str, rv: dict | None = None) -> bool:
    """May give the final approval (Approve & build) of a waiting datasheet: management once every reviewer
    approved; on an older request, any of its approvers or management."""
    rv = _waiting(pid, rv)
    if not rv:
        return False
    if not reviews.two_stage(rv):
        return _old_rules(me, rv)
    return rv.get("stage") == "management" and me.get("role") == "management"


def _can_send_back(me: dict, pid: str, rv: dict | None = None) -> bool:
    """May request changes: a reviewer who hasn't answered yet, or management at any stage."""
    rv = _waiting(pid, rv)
    if not rv:
        return False
    if not reviews.two_stage(rv):
        return _old_rules(me, rv)
    return me.get("role") == "management" or _reviewer_turn(me, pid, rv)


def _can_review(me: dict, pid: str, rv: dict | None = None) -> bool:
    """Something for this person to do on a waiting datasheet (it is listed under "Waiting for you")."""
    return _reviewer_turn(me, pid, rv) or _final_turn(me, pid, rv)


def _pick_reviewers(body: dict, me: dict) -> list[str]:
    """The reviewers chosen in Send for review: at least one, each ticked as a Reviewer in Settings, never the
    sender (nobody reviews their own datasheet)."""
    try:
        picked = roles.clean_emails(body.get("reviewers") or [])
    except ValueError as e:
        raise HTTPException(400, f"{e}.")
    if not picked:
        raise HTTPException(400, "Pick at least one reviewer.")
    mine = (me.get("email") or "").lower()
    if mine in picked:
        raise HTTPException(400, "You can't review your own datasheet: pick someone else.")
    unknown = [e for e in picked if not roles.is_reviewer(e)]
    if unknown:
        raise HTTPException(400, f"Not a reviewer (Settings > Users and approvers): {', '.join(unknown)}.")
    return picked


def _can_build(me: dict, cat: str, pid: str) -> bool:
    """May press Approve & build. Only management approves its own edits directly, without sending them for
    review; a datasheet waiting for review gets its final approval from management once every reviewer approved
    (_final_turn). With the approval workflow off (Settings, admin), everyone builds directly, editors too."""
    if reviews.is_pending(S.work, pid):
        return _final_turn(me, pid)
    if not workflow.approval_required():
        return True
    return me.get("role") == "management"


def _review_editor(me: dict, pid: str, rv: dict | None = None) -> bool:
    """May edit a datasheet while it waits for review: its picked reviewers and management while it is with the
    reviewers; only management once it is with management. Older requests: nobody (withdraw to edit)."""
    rv = _waiting(pid, rv)
    if not rv or not reviews.two_stage(rv):
        return False
    if me.get("role") == "management":
        return True
    return rv.get("stage") == "review" and (me.get("email") or "").lower() in (rv.get("reviewers") or {})


def _check_editable(pid, me: dict | None = None, during_review: bool = False):
    """No changes while the datasheet waits for review, except (during_review) by those _review_editor allows;
    and none while someone else is editing it (api/edit_locks.py). After "changes requested" it is editable."""
    rv = _waiting(pid)
    if rv and not (during_review and me is not None and _review_editor(me, pid, rv)):
        if reviews.two_stage(rv) and rv.get("stage") == "management":
            raise HTTPException(409, "This datasheet is with management for the final approval: only management can "
                                     "edit it now.")
        if reviews.two_stage(rv):
            raise HTTPException(409, "This datasheet is being reviewed: only its reviewers and management can edit "
                                     "it now. Withdraw it to make changes yourself.")
        raise HTTPException(409, "This product is waiting for approval. Withdraw it to make changes.")
    if me is not None:
        h = edit_locks.held_by_other(pid, me)
        if h:
            raise HTTPException(409, f"{h['name']} is editing this datasheet right now. You can view it; editing "
                                     "opens again when they're done.")


def _can_edit(me: dict, pid: str) -> bool:
    """For the product page: may this person change the datasheet now (ignoring who else is editing)?"""
    return not is_locked(pid) and (not reviews.is_pending(S.work, pid) or _review_editor(me, pid))


def _edited_during_review(pid, j, me, fields):
    """A save while it waits for review: note the sections per person; reviewers who had approved one of them
    are asked to check again (email), and it goes back to the reviewers if it was with management."""
    sections = reviews.fields_to_sections(fields)
    if not sections or not _waiting(pid):
        return
    with LOCK:
        reset = reviews.record_edit(S.work, pid, me, sections)
    if reset:
        rv = reviews.get(S.work, pid)
        audit.log("product.review_reset", "product", pid, j.get("name", pid),
                  f"{me.get('name') or me.get('email')} changed {', '.join(sections)}: "
                  f"{', '.join(rv['reviewers'][e].get('name') or e for e in reset)} must check again",
                  {"sections": sections, "reset": reset, "group": rv.get("group")})
        notify.safely(notify.recheck, pid, rv.get("name") or j.get("name", pid), rv, reset, me)


# the sections a reviewer can check or comment on ("general" is separate): core.reviews.SECTION_FIELDS, the
# editor's steps without Sources, so a new step (e.g. Additional pages) is reviewable everywhere at once
REVIEW_SECTIONS = tuple(reviews.SECTION_FIELDS)


def _approved_record(pid):
    """The last approved version of a datasheet as a full record (a variant: its main product's approved record +
    its approved overrides), or None when it was never approved in the app."""
    try:
        if variants.is_variant(pid):
            doc = S.store.approved(pid)
            if not doc:
                return None
            return variant_record(pid, parent_base(variants.parent_of(pid)), doc.get("overrides") or {})
        rec = S.store.approved(pid)
        return compliance.normalize(copy.deepcopy(rec), S.cfg) if rec else None
    except Exception as e:  # noqa: BLE001
        print(f"approved record of {pid} failed: {e}")
        return None


def _audit_changes(before, after):
    """What a save changed, in words, for the audit log (never fails the save)."""
    try:
        return record_diff.audit_changes(before, after)
    except Exception as e:  # noqa: BLE001
        print(f"audit change list failed: {e}")
        return []


def _changed_sections(new, old):
    """Top-level parts of the record that differ (hardware, tiles, footer, …) for the audit log."""
    if not old:
        return []
    keys = (set(new) | set(old)) - _VOLATILE
    return sorted(k for k in keys if new.get(k) != old.get(k))


def _summary(pid, j, status):
    out = {"id": pid, "name": j.get("name", pid), "cat": j.get("cat", ""), "status": status,
           "custom": bool(j.get("custom")), "order": j.get("order") or 0}
    if j.get("parent"):
        out["parent"] = j["parent"]
        if status == "approved" and variant_outdated(pid):
            out["outdated"] = True              # main product changed since: needs updating
    return out


@router.get("")
def list_products():
    """Main products, each followed by its variant datasheets (those have "parent")."""
    prods = all_products()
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
                        "pdf_name": download_name(pid, entry, "pdf") if pdf else None,
                        "docx_name": download_name(pid, entry, "docx") if docx else None,
                        "full": full_info(pid, entry),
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
    out["can_approve"] = _can_build(_me(request), j.get("cat", ""), pid)   # Approve & build (final approval)
    out["can_review"] = _reviewer_turn(_me(request), pid)                  # approve as a reviewer
    out["can_send_back"] = _can_send_back(_me(request), pid)               # request changes
    out["can_edit"] = _can_edit(_me(request), pid)                         # may change it now (review rules)
    out["needs_review"] = completed.needs_review(S.work, pid)              # Settings: every datasheet needs a review
    out["can_change_reviewers"] = _can_change_reviewers(_me(request), pid)
    out["can_approve_anyway"] = _can_approve_anyway(_me(request), pid)
    out["editing_by"] = edit_locks.held_by_other(pid, _me(request))        # someone else is editing it
    out["approval_required"] = workflow.approval_required()
    mine = (_me(request).get("email") or "").lower()
    out["reviewers_available"] = [e for e in roles.reviewers() if e != mine]   # for Send for review
    rv = reviews.get(S.work, pid)
    if rv:
        out["review"] = rv
    if j.get("parent"):                     # a variant datasheet: what it inherits and what it changes
        v = j["variant"]
        base = parent_base(j["parent"])
        out["variant"] = {"parent": j["parent"], "parent_name": j["parent_name"], "part": v["part"],
                          "attrs": v.get("attrs") or {}, "custom": bool(v.get("custom")),
                          "changed": variants.changed_parts(variant_overrides(pid, base)),
                          "base_approved_at": base.get("approved_at") or None}
        out["base"] = base                  # the main product's record: the editor compares against it live
        out["outdated"] = variant_outdated(pid, base)
    else:
        out["variants"] = len(variants.table(j)["parts"])
        out["outdated_variants"] = _outdated_variants(pid)
    return out


def _outdated_variants(parent):
    """Approved variant datasheets of this product that need updating after its latest approved change."""
    base = None
    out = []
    for vid, v in sorted(variants.of_parent(S.work, parent).items(), key=lambda x: x[1]["part"]):
        if base is None:
            base = parent_base(parent)
        if variant_outdated(vid, base):
            out.append({"id": vid, "name": v["part"]})
    return out


def _rebuild_variant(vid, me):
    """Build an approved variant again on its main product's current approved version (it was approved; the main
    product's change was approved too). Recorded as a new approval by this person."""
    j = get_product(vid)
    if not variants.is_variant(vid) or not variant_outdated(vid):
        raise HTTPException(409, f"{_name(vid)} doesn't need updating.")
    if not _can_build(me, j.get("cat", ""), vid):
        raise HTTPException(403, f"Only an approver for {j.get('cat') or 'this category'} or management can rebuild it.")
    base = parent_base(j["parent"])
    rec = variant_record(vid, base, (S.store.approved(vid) or {}).get("overrides") or {})
    with LOCK:
        completed.set_locked(S.work, vid, False)        # approved again below, which locks it
    try:
        info, status = _approve_one(vid, me, rec)
    except Exception:
        with LOCK:
            completed.set_locked(S.work, vid, True)
        raise
    audit.log("variant.rebuild", "product", vid, _name(vid), f"Rebuilt after {j['parent_name']} changed",
              {"parent": j["parent"], "parent_approved_at": base.get("approved_at")})
    return info, status


@router.post("/{pid}/rebuild")
def rebuild_variant(pid: str, request: Request):
    """Approve & rebuild one variant that needs updating after its main product changed."""
    info, status = _rebuild_variant(pid, _me(request))
    return {"info": info, "status": status}


def _rebuild_variants(progress, parent, me):
    todo = _outdated_variants(parent)
    done, failed = [], []
    for n, v in enumerate(todo):
        progress(n / max(len(todo), 1), f"Rebuilding {v['name']} ({n + 1} of {len(todo)})…")
        try:
            _rebuild_variant(v["id"], me)
            done.append(v["name"])
        except Exception as e:
            failed.append({"name": v["name"], "error": str(getattr(e, "detail", e))[:300]})
    return {"rebuilt": done, "failed": failed}


@router.post("/{pid}/rebuild-variants")
def rebuild_variants(pid: str, request: Request):
    """Approve & rebuild every variant of this main product that needs updating (a background job)."""
    j = get_product(pid)
    me = _me(request)
    if variants.is_variant(pid):
        raise HTTPException(400, "Use this on the main product.")
    if not _outdated_variants(pid):
        raise HTTPException(409, "No variant of this product needs updating.")
    if not _can_build(me, j.get("cat", ""), pid):
        raise HTTPException(403, f"Only an approver for {j.get('cat') or 'this category'} or management can rebuild them.")
    return jobs.start(_rebuild_variants, pid, me)


@router.put("/{pid}/draft")
def save_draft(pid: str, request: Request, rec: dict = Body(...)):
    """Autosave: store the record as a draft when what the page shows has changed. Saving a change takes the
    edit hold (one person edits at a time); while it waits for review, its reviewers and management may edit."""
    j = get_product(pid)
    me = _me(request)
    if rec.get("id") != pid:
        raise HTTPException(400, "Record id does not match the product.")
    with LOCK:
        if is_locked(pid):
            raise HTTPException(409, "This product is completed and locked. Reopen it to edit.")
        _check_editable(pid, me, during_review=True)
        if variants.is_variant(pid):
            out, sections = _save_variant_draft(pid, rec)
        else:
            cur = S.store.draft(pid) or S.store.approved(pid)
            changed = cur is None or content_key(rec) != content_key(cur) or rec.get("density") != cur.get("density")
            sections = []
            if changed:
                sections = _changed_sections(rec, cur)
                rec["updated"] = now_iso()
                rec["status"] = "draft"
                S.store.save_draft(rec)
                audit.log("product.edit", "product", pid, rec.get("name") or _name(pid), "Draft saved",
                          {"changed": sections, "changes": _audit_changes(cur or fresh_record(j), rec)}, merge=True)
            out = {"saved": changed, "status": S.store.status(pid), "updated": rec.get("updated")}
        if out["saved"]:
            edit_locks.acquire(pid, me)
    if out["saved"]:
        _edited_during_review(pid, j, me, sections)
    return out


def _save_variant_draft(vid, rec):
    """A variant's draft holds only what differs from its main product (its overrides)."""
    parent = variants.parent_of(vid)
    ov = variants.diff(parent_base(parent), rec)
    cur = variant_doc(vid)
    # not edited yet: compare with its starting point, so merely opening a new variant saves nothing
    cur_ov = (cur or {}).get("overrides") if cur else variant_overrides(vid)
    changed = content_key(ov) != content_key(cur_ov or {})
    doc = {"id": vid, "variant_of": parent, "overrides": ov, "status": "draft", "updated": now_iso()}
    if changed:
        S.store.save_draft(doc)
        sections = sorted(k for k in set(ov) | set(cur_ov or {}) if ov.get(k) != (cur_ov or {}).get(k))
        base = parent_base(parent)
        audit.log("product.edit", "product", vid, _name(vid), "Draft saved",
                  {"changed": sections, "changes": _audit_changes(variant_record(vid, base, cur_ov or {}),
                                                                  variant_record(vid, base, ov))}, merge=True)
    return ({"saved": changed, "status": S.store.status(vid), "updated": doc["updated"] if changed else None,
             "changed": variants.changed_parts(ov)}, sections if changed else [])


@router.get("/{pid}/changes")
def changes_since_returned(pid: str):
    """Sent again after "changes": what changed since it went back to the editor, section by section, next to
    what was asked. -> {"available", "returned_at", "general": [asked], "sections": [{"section", "asked": [...],
    "fields": [diff]}], "asked_unchanged": [sections asked about where nothing changed]}"""
    get_product(pid)
    rv = reviews.get(S.work, pid) or {}
    prev, before = rv.get("previous"), reviews.returned(S.work, pid)
    if not prev or not before:
        return {"available": False}
    asked_c = (prev.get("review") or {}).get("comments") or {}
    general = [x for x in str((prev.get("review") or {}).get("general") or "").splitlines() if x.strip()]
    d = record_diff.diff(before["record"], working_record(pid))
    order = list(reviews.SECTION_FIELDS)
    secs = sorted({x["section"] for x in d} | set(asked_c), key=lambda s: order.index(s) if s in order else 99)
    out = [{"section": s, "asked": [x for x in str(asked_c.get(s) or "").splitlines() if x.strip()],
            "fields": [x for x in d if x["section"] == s]} for s in secs]
    return {"available": True, "returned_at": prev.get("returned_at"), "asked_by": (prev.get("review") or {}).get("by"),
            "general": general, "sections": out,
            "asked_unchanged": [x["section"] for x in out if x["asked"] and not x["fields"]]}


@router.get("/{pid}/history")
def history(pid: str):
    """One datasheet's story for its History page: every audit entry about it (oldest first: created, edited,
    sent for review and to whom, each reviewer's answer, edits during review, final approval, downloads,
    emails) and where it stands now."""
    try:
        name = _name(pid)
    except Exception:                       # deleted since: its history is still worth reading
        name = pid
    rows = audit.query(limit=5000, entity_id=pid)["items"]
    rows.reverse()
    entry = completed.load(S.work).get(pid) or {}
    return {"id": pid, "name": name, "status": S.store.status(pid) if pid in all_products() else "deleted",
            "needs_review": bool(entry.get("needs_review")),
            "variant_of": (all_products().get(pid) or {}).get("parent_name"),
            "review": reviews.get(S.work, pid), "approval": entry.get("approval"),
            "events": [{k: r[k] for k in ("id", "at", "last_at", "count", "user_email", "user_name", "action",
                                         "action_label", "summary", "detail")} for r in rows]}


@router.get("/{pid}/changes-since-approval")
def changes_since_approval(pid: str):
    """What the datasheet's current version changes compared with its last approved version (History, and audit
    entries saved before edits recorded their changes). Never approved: compared with how it started (the sources).
    -> {"basis": "approved" | "sources", "approved_at", "changes": [{part, what, before, after}]}"""
    j = get_product(pid)
    before = _approved_record(pid)
    entry = completed.load(S.work).get(pid) or {}
    basis = "approved"
    if before is None:
        basis = "sources"
        before = fresh_record(j) if not variants.is_variant(pid) else None
    changes = record_diff.audit_changes(before, working_record(pid), limit=300) if before else []
    return {"basis": basis, "approved_at": (entry.get("approval") or {}).get("at") or entry.get("generated_at"),
            "changes": changes}


@router.get("/{pid}/lock")
def lock_status(pid: str, request: Request):
    """Who is editing this datasheet: {"editing_by": {"email", "name", "since"} or None, "mine": bool}."""
    me = _me(request)
    h = edit_locks.holder(pid)
    return {"editing_by": edit_locks.held_by_other(pid, me), "mine": bool(h and not edit_locks.held_by_other(pid, me))}


@router.post("/{pid}/lock")
def lock_take(pid: str, request: Request, body: dict = Body(default={})):
    """Take or keep the edit hold (the page's heartbeat while someone edits). {"take": true}: management or the
    admin take over someone else's hold. -> {"ok": bool, "editing_by": the other holder or None}"""
    me = _me(request)
    if not _can_edit(me, pid):
        raise HTTPException(409, "You can't edit this datasheet now.")
    take = bool((body or {}).get("take")) and (me.get("role") == "management" or bool(me.get("admin")))
    before = edit_locks.held_by_other(pid, me)
    other = edit_locks.acquire(pid, me, take=take)
    if take and before and not other:
        audit.log("product.lock_take", "product", pid, _name(pid), f"Took over editing from {before['name']}",
                  {"from": before["email"]})
    return {"ok": other is None, "editing_by": other}


@router.post("/{pid}/unlock")
def lock_release(pid: str, request: Request):
    """Leaving the page: let others edit (also sent by the browser when the tab closes)."""
    edit_locks.release(pid, _me(request))
    return {"ok": True}


@router.post("/{pid}/approve")
def approve(pid: str, request: Request, rec: dict = Body(...)):
    """Approve & build: PDF + HTML + Word into output/<NAME>/, then lock the product as completed.
    Approvers and management (their own edits, any category); while it waits for approval, only its reviewers.
    Editors send it for approval instead."""
    info, status = _approve_one(pid, _me(request), rec)
    return {"info": info, "status": status, "next_to_review": next_to_review(pid)}


def _group_decision(rv, pid, state, me):
    """An item of a group request was decided: record it; once all are, one summary email (instead of one per item)."""
    if not rv or not rv.get("group"):
        return False
    with LOCK:
        g = reviews.group_decide(S.work, rv["group"], pid, state, me)
    if g and g["done"]:
        notify.safely(notify.group_decided, rv["group"], g)
    return True


def _approve_one(pid, me, rec, force=False):
    """Build and approve one datasheet (the Approve & build button, and a group's "Approve all").
    force: management's "Approve anyway" (checked by the caller), without waiting for every reviewer."""
    j = get_product(pid)
    is_var = variants.is_variant(pid)
    if is_var:
        rec = variants.no_ordering({**rec, "id": pid, "variant_of": j["parent"]})
    if not force and not _can_build(me, j.get("cat", ""), pid):
        rv = reviews.get(S.work, pid)
        if reviews.is_pending(S.work, pid):
            if reviews.two_stage(rv) and rv.get("stage") == "review":
                n = reviews.counts(rv)
                raise HTTPException(403, f"Still with the reviewers ({n['approved']} of {n['total']} approved): "
                                         "management gives the final approval once all of them have.")
            raise HTTPException(403, "Only management gives the final approval.")
        raise HTTPException(403, "Only management builds directly: send it for review instead.")
    if [c for c in rec.get("conflicts") or [] if not c.get("choice")]:
        raise HTTPException(400, "Resolve the source differences first (Sources).")
    if is_locked(pid):
        raise HTTPException(409, "This product is already completed and locked.")
    if is_var:      # output/<MAIN>/variants/<PART>/ : beside the main product, never in the Master Catalogue
        base = parent_base(j["parent"])
        out_dir = Path(S.P["output_dir"]) / safe_name(base) / "variants" / safe_name(rec)
    else:
        out_dir = Path(S.P["output_dir"]) / safe_name(rec)
    before = _approved_record(pid)          # the previous approved version: what this approval changes
    info = build_catalogue(rec, S.cfg, out_dir, master=not is_var)
    info["docx"], info["full_docx"] = build_docx_versions(rec, S.cfg, out_dir, info)
    with LOCK:
        rec["status"] = "approved"
        rec["approved_at"] = rec["updated"] = now_iso()
        if is_var:  # a variant keeps only its differences, which main-product version it was built on, and a
            #         fingerprint of what it printed (to notice later when the main product changes under it)
            ov = variants.diff(base, rec)
            S.store._write(Path(S.work) / "approved" / f"{pid}.json",
                           {"id": pid, "variant_of": j["parent"], "overrides": ov,
                            "status": "approved", "approved_at": rec["approved_at"], "updated": rec["updated"],
                            "base_approved_at": base.get("approved_at"),
                            "fingerprint": variants.fingerprint(variant_record(pid, base, ov))})
            S.store.discard_draft(pid)
        else:
            S.store.save_approved(rec)
        rv = reviews.get(S.work, pid)
        approval = {"by": {"email": me.get("email", ""), "name": me.get("name") or me.get("email", "")},
                    "at": rec["approved_at"], "requested_by": rv["by"] if rv else None}
        completed.mark(S.work, pid, rec["name"], info["pdf"], info["docx"], "app", approval=approval, full={"pdf": info.get("full_pdf"), "docx": info.get("full_docx"), "pages": info.get("pages", 1)})
        reviews.clear(S.work, pid)
        edit_locks.release(pid, me)
    # someone sent it for approval: tell them (before the log entry, which resets "editors since approval").
    # In a group request, one summary email goes out when every item is decided.
    if rv and not _group_decision(rv, pid, "approved", me):
        notify.safely(notify.approved, pid, rec["name"], approval, rv)
    audit.log("product.approve", "product", pid, rec["name"], f"Built {Path(info['pdf']).name} and Word",
              {"pdf": Path(info["pdf"]).name, "docx": Path(info["docx"]).name,
               "density": info.get("density", 1), "overflow_px": info.get("overflow_px", 0),
               "requested_by": rv["by"]["email"] if rv else None, "group": (rv or {}).get("group"),
               # what changed since the previous approved version (none: the first approval)
               **({"changes": _audit_changes(before, rec)} if before else {})})
    return ({"density": info.get("density", 1), "overflow_px": info.get("overflow_px", 0),
             "pdf_name": Path(info["pdf"]).name, "docx_name": Path(info["docx"]).name,
             "pages": info.get("pages", 1)}, S.store.status(pid))

@router.post("/{pid}/submit")
def submit(pid: str, request: Request, body: dict = Body(...)):
    """Send for review: {"record": {...}, "reviewers": [emails], "note": "..."}. The record is saved as the draft
    and editing is locked until it is approved or withdrawn."""
    j = get_product(pid)
    rec = body.get("record") or {}
    if rec.get("id") != pid:
        raise HTTPException(400, "Record id does not match the product.")
    if [c for c in rec.get("conflicts") or [] if not c.get("choice")]:
        raise HTTPException(400, "Resolve the source differences first (Sources).")
    me = _me(request)
    picked = _pick_reviewers(body, me)
    with LOCK:
        _check_can_send(pid, rec)
        rv = _submit_one(pid, j, rec, me, str(body.get("note") or ""), picked, fresh=bool(body.get("fresh")))
        edit_locks.release(pid, me)         # the reviewers may edit it now
    if rv.get("stage") == "management":     # every approval still holds
        notify.safely(notify.final_needed, pid, rv["name"], j.get("cat", ""), rv)
    else:
        notify.safely(notify.submitted, pid, rv["name"], j.get("cat", ""), rv)
    return {"status": S.store.status(pid)}


def _check_can_send(pid, rec):
    if not workflow.approval_required():
        raise HTTPException(409, "Sending for approval is turned off (Settings, admin): build the datasheet instead.")
    if [c for c in (rec or {}).get("conflicts") or [] if not c.get("choice")]:
        raise HTTPException(400, f"{_name(pid)}: resolve the source differences first (Sources).")
    if is_locked(pid):
        raise HTTPException(409, f"{_name(pid)} is completed and locked. Reopen it to make changes.")
    if reviews.is_pending(S.work, pid):
        raise HTTPException(409, f"{_name(pid)} is already waiting for approval.")


def _submit_one(pid, j, rec, me, note, picked, group=None, fresh=False):
    """Save what is sent (a variant: only its differences) and lock it as waiting for review. Call within LOCK.
    Sent again after "changes": reviewers whose checked sections are unchanged keep their approval (unless
    fresh: everyone reviews again); if that is everyone, it goes straight to management."""
    cat = j.get("cat", "")
    prev = reviews.get(S.work, pid)
    prev = prev if prev and prev.get("state") == "changes" else None
    carry = reviews.carry_over(prev, rec, picked, fresh)
    kept = {e: prev["reviewers"][e] for e, c in carry.items() if c["keep"]}
    recheck = {e: c["changed"] for e, c in carry.items() if c["changed"]}
    snap = reviews.snapshot(rec)
    previous = None
    if prev and prev.get("review"):         # what was asked last time, and which sections changed since
        before = reviews.returned(S.work, pid)
        d = record_diff.diff(before["record"], rec) if before else None
        changed = sorted({g["section"] for g in d}) if d is not None else None
        previous = {"review": prev["review"], "returned_at": (before or {}).get("at") or prev["review"].get("at"),
                    "changed_sections": changed,
                    # what changed, in words, per section (the email: "Product image replaced: a.png -> b.png")
                    "changes": record_diff.by_section(d) if d else {}}
    rec["updated"] = now_iso()
    rec["status"] = "draft"
    if variants.is_variant(pid):            # what the approver reviews: the variant's differences, saved now
        S.store.save_draft({"id": pid, "variant_of": j["parent"], "status": "draft", "updated": rec["updated"],
                            "overrides": variants.diff(parent_base(j["parent"]), rec)})
    else:
        S.store.save_draft(rec)
    rv = reviews.submit(S.work, pid, rec.get("name") or j.get("name", pid), cat, me, note, picked, group,
                        snap=snap, kept=kept, recheck=recheck, previous=previous)
    asked = [e for e in picked if e not in kept]
    audit.log("product.submit", "product", pid, rv["name"],
              (f"To {', '.join(asked)}" if asked else "Every reviewer's approval still holds: to management")
              + (f"; approval kept: {', '.join(kept)}" if kept and asked else "")
              + (" (in a group request)" if group else ""),
              {"category": cat, "approvers": picked, "kept": list(kept), "recheck": recheck, "note": rv["note"],
               "group": group, "fresh": bool(fresh)})
    return rv


@router.post("/{pid}/submit-group")
def submit_group(pid: str, request: Request, body: dict = Body(...)):
    """Send several datasheets of one family in ONE request: {"ids": [...], "reviewers": [emails], "note": "...",
    "record": {...}}.
    "record" is the open product's current record; the others are sent as saved. One email, one review screen."""
    j0 = get_product(pid)
    family = variants.parent_of(pid) if variants.is_variant(pid) else pid
    fam_j = get_product(family)
    allowed = {family} | set(variants.of_parent(S.work, family))
    ids = [i for i in dict.fromkeys(body.get("ids") or []) if i in allowed]
    if len(ids) < 2:
        raise HTTPException(400, "Pick at least two datasheets to send together (or use Send for approval).")
    me = _me(request)
    picked = _pick_reviewers(body, me)
    note = str(body.get("note") or "")
    gid = f"g{now_iso()[:19].replace('-', '').replace(':', '').replace('T', '')}-{family}"
    with LOCK:
        recs = {i: (body.get("record") if i == pid and body.get("record") else working_record(i)) for i in ids}
        for i in ids:                       # check all first: nothing is sent unless everything can be
            _check_can_send(i, recs[i])
        items = []
        for i in ids:
            rv = _submit_one(i, get_product(i), recs[i], me, note, picked, gid, fresh=bool(body.get("fresh")))
            items.append({"id": i, "name": rv["name"]})
        g = reviews.group_create(S.work, gid, family, fam_j.get("name", family), j0.get("cat", ""), items, me, note,
                                 picked)
    if any(reviews.get(S.work, it["id"]).get("stage") == "review" for it in items):
        notify.safely(notify.submitted_group, gid, g)
    else:                                   # every approval still holds, for every datasheet
        notify.safely(notify.final_needed_group, gid, g)
    return {"group": gid, "status": S.store.status(pid)}


@router.post("/{pid}/resend-preview")
def resend_preview(pid: str, body: dict = Body(...)):
    """For the Send for review dialog after "changes": {"record": {...}, "reviewers": [emails]} ->
    {"reviewers": {email: {"keep", "changed", "before"}}, "compared": bool}. Nothing is saved."""
    get_product(pid)
    prev = reviews.get(S.work, pid)
    prev = prev if prev and prev.get("state") == "changes" else None
    rec = body.get("record") or working_record(pid)
    picked = [e for e in (body.get("reviewers") or []) if isinstance(e, str)]
    return {"reviewers": reviews.carry_over(prev, rec, [e.lower() for e in picked]),
            "compared": bool(prev and reviews.two_stage(prev) and prev.get("snapshot"))}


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
    if not _group_decision(rv, pid, "withdrawn", me):
        notify.safely(notify.withdrawn, pid, rv.get("name") or j.get("name", pid), j.get("cat", ""), rv, me)
    return {"status": S.store.status(pid)}


def _sent_back(pid, j, rv, me):
    """It went back to the editor: keep a copy of it as it is now (the "before" for the reviewers next time),
    log it, and email (one summary for a group request)."""
    try:
        reviews.save_returned(S.work, pid, working_record(pid))
    except Exception as e:                  # never stop a send-back over the comparison copy
        print(f"review_versions: couldn't save {pid}: {e}")
    rev = rv["review"]
    parts = list(rev.get("comments") or {}) + (["general"] if rev.get("general") else [])
    audit.log("product.changes", "product", pid, j.get("name", pid),
              f"Sent back to {rv['by']['name']} by {rev['by']['name']}: {', '.join(parts)}",
              {"comments": rev.get("comments"), "general": rev.get("general"), "requested_by": rv["by"]["email"],
               "reviewers": {e: r.get("state") for e, r in (rv.get("reviewers") or {}).items()},
               "group": rv.get("group")})
    if not _group_decision(rv, pid, "changes", me):
        notify.safely(notify.changes_requested, pid, rv.get("name") or j.get("name", pid), rv)


def _after_answer(pid, j, me):
    """A reviewer answered. Everyone approved: on to management. Everyone answered and someone asked for changes:
    back to the editor with all the comments together. Otherwise keep waiting for the others."""
    with LOCK:
        rv = reviews.get(S.work, pid)
        n = reviews.counts(rv)
        if n["pending"]:
            return rv
        if n["changes"]:
            rv = reviews.send_back(S.work, pid, reviews.combined_changes(rv))
            moved = None
        else:
            rv = moved = reviews.to_management(S.work, pid)
    if moved:
        audit.log("product.to_management", "product", pid, rv.get("name") or j.get("name", pid),
                  f"All {n['total']} reviewer{'s' if n['total'] != 1 else ''} approved: waiting for management",
                  {"reviewers": list(rv.get("reviewers") or {}), "group": rv.get("group")})
        g = rv.get("group")
        if not g:
            notify.safely(notify.final_needed, pid, rv.get("name") or j.get("name", pid), j.get("cat", ""), rv)
        elif not any(r.get("group") == g and r.get("state", "pending") == "pending" and r.get("stage") == "review"
                     for r in reviews.load(S.work).values()):
            notify.safely(notify.final_needed_group, g, reviews.group_get(S.work, g))   # the group's last one
    else:
        _sent_back(pid, j, rv, me)
    return rv


def _sections(raw, j) -> list:
    keep = [k for k in REVIEW_SECTIONS if not (j.get("parent") and k == "ordering")]
    return [k for k in keep if k in (raw or [])]


@router.post("/{pid}/review-approve")
def review_approve(pid: str, request: Request, body: dict = Body(...)):
    """A picked reviewer approves: {"sections": [the sections they checked], "comment": "..."}. Builds nothing:
    once every reviewer has approved, it moves to management for the final approval."""
    j = get_product(pid)
    me = _me(request)
    if not _reviewer_turn(me, pid):
        raise HTTPException(403, "Only a reviewer it was sent to, who hasn't answered yet, can approve it here.")
    sections = _sections(body.get("sections"), j)
    if not sections:
        raise HTTPException(400, "Tick the sections you checked.")
    comment = str(body.get("comment") or "").strip()[:2000]
    with LOCK:
        if not _reviewer_turn(me, pid):
            raise HTTPException(409, "This datasheet isn't waiting for your review any more.")
        reviews.reviewer_answer(S.work, pid, me, "approved", sections=sections, comment=comment,
                                snap=reviews.snapshot(working_record(pid)))   # what they approved (step 4)
    audit.log("product.review_ok", "product", pid, j.get("name", pid),
              f"Reviewed and approved: {', '.join(sections)}" + (f". {comment}" if comment else ""),
              {"sections": sections, "comment": comment, "group": (reviews.get(S.work, pid) or {}).get("group")})
    rv = _after_answer(pid, j, me)
    return {"status": S.store.status(pid), "review": rv}


def _can_change_reviewers(me: dict, pid: str, rv: dict | None = None) -> bool:
    """The person who sent it, or management, may add or take off reviewers while it waits (two stages only)."""
    rv = _waiting(pid, rv)
    return bool(rv) and reviews.two_stage(rv) and (
        me.get("role") == "management" or (me.get("email") or "").lower() == rv["by"]["email"].lower())


def _can_approve_anyway(me: dict, pid: str, rv: dict | None = None) -> bool:
    """Management may give the final approval while reviewers still haven't all approved (logged, with a reason)."""
    rv = _waiting(pid, rv)
    return bool(rv) and reviews.two_stage(rv) and rv.get("stage") == "review" and me.get("role") == "management"


@router.post("/{pid}/reviewers")
def change_reviewers(pid: str, request: Request, body: dict = Body(...)):
    """Add or take off reviewers while it waits: {"add": [emails], "remove": [emails]} (the sender or management).
    New reviewers are emailed; removed ones are told they needn't review it. At least one reviewer stays. If the
    rest have all approved, it moves on to management."""
    j = get_product(pid)
    me = _me(request)
    if not _can_change_reviewers(me, pid):
        raise HTTPException(403, "Only the person who sent it, or management, can change the reviewers.")
    try:
        add, remove = roles.clean_emails(body.get("add")), roles.clean_emails(body.get("remove"))
    except ValueError as e:
        raise HTTPException(400, f"{e}.")
    with LOCK:
        rv = _waiting(pid)
        if not rv:
            raise HTTPException(409, "This datasheet isn't waiting for review any more.")
        cur = set(rv.get("reviewers") or {})
        add = [e for e in add if e not in cur]
        remove = [e for e in remove if e in cur and e not in add]
        if not add and not remove:
            return {"status": S.store.status(pid), "review": rv, "changed": False}
        sender = rv["by"]["email"].lower()
        if sender in add:
            raise HTTPException(400, f"{rv['by']['name']} sent it, so they can't review it.")
        unknown = [e for e in add if not roles.is_reviewer(e)]
        if unknown:
            raise HTTPException(400, f"Not a reviewer (Settings > Users and approvers): {', '.join(unknown)}.")
        if not (cur - set(remove)) | set(add):
            raise HTTPException(400, "Keep at least one reviewer (or withdraw it).")
        gone = {e: rv["reviewers"][e] for e in remove}
        rv = reviews.change_reviewers(S.work, pid, add, remove)
    name = rv.get("name") or j.get("name", pid)
    audit.log("product.reviewers", "product", pid, name,
              ", ".join([f"+{e}" for e in add] + [f"-{e}" for e in remove]),
              {"added": add, "removed": remove, "group": rv.get("group")})
    if add:
        notify.safely(notify.reviewers_added, pid, name, j.get("cat", ""), rv, add, me)
    if gone:
        notify.safely(notify.reviewers_removed, pid, name, rv, list(gone), me)
    if rv.get("stage") == "review" and not reviews.counts(rv)["pending"]:
        rv = _after_answer(pid, j, me)          # the rest have all answered
    return {"status": S.store.status(pid), "review": rv, "changed": True}


@router.post("/{pid}/approve-anyway")
def approve_anyway(pid: str, request: Request, body: dict = Body(...)):
    """Management: final approval without waiting for every reviewer. {"record": {...}, "reason": "..."}.
    Logged with the reason and who hadn't approved yet; builds the PDF and Word files like Approve & build."""
    me = _me(request)
    if not _can_approve_anyway(me, pid):
        raise HTTPException(403, "Only management can approve it before every reviewer has (while it is with them).")
    reason = str(body.get("reason") or "").strip()[:1000]
    if not reason:
        raise HTTPException(400, "Say why it is approved without waiting for every reviewer.")
    rv = reviews.get(S.work, pid)
    waiting = [e for e, r in (rv.get("reviewers") or {}).items() if r.get("state") != "approved"]
    with LOCK:
        reviews.mark_override(S.work, pid, me, reason, waiting)
    j = get_product(pid)
    audit.log("product.approve_anyway", "product", pid, rv.get("name") or j.get("name", pid),
              f"Approved without waiting for {', '.join(waiting) or 'nobody'}: {reason}",
              {"reason": reason, "waiting_for": waiting, "group": rv.get("group")})
    info, status = _approve_one(pid, me, body.get("record") or working_record(pid), force=True)
    return {"info": info, "status": status, "next_to_review": next_to_review(pid)}


@router.post("/{pid}/request-changes")
def request_changes(pid: str, request: Request, body: dict = Body(...)):
    """Request changes: {"comments": {section: text}, "general": "..."} (at least one comment).
    A reviewer's answer waits for the other reviewers (the editor then gets all the comments together);
    management sends it back at once. Older requests: back to the editor at once."""
    j = get_product(pid)
    me = _me(request)
    if not _can_send_back(me, pid):
        raise HTTPException(403, "Only the reviewers it was sent to (before they answer), or management, can "
                                 "request changes.")
    raw = body.get("comments") or {}
    comments = {k: str(raw[k]).strip()[:2000] for k in REVIEW_SECTIONS if str(raw.get(k) or "").strip()}
    general = str(body.get("general") or "").strip()[:4000]
    if not comments and not general:
        raise HTTPException(400, "Write at least one comment so the editor knows what to change.")
    with LOCK:
        rv = _waiting(pid)
        if not rv:
            raise HTTPException(409, "This product isn't waiting for approval.")
        as_reviewer = _reviewer_turn(me, pid, rv)
        if as_reviewer:
            reviews.reviewer_answer(S.work, pid, me, "changes", comments=comments, general=general)
        elif reviews.two_stage(rv):         # management: back to the editor now, with any reviewer comments so far
            both = {**rv, "reviewers": {**(rv.get("reviewers") or {}),
                                        " management": {"state": "changes", "name": me.get("name") or me["email"],
                                                        "comments": comments, "general": general}}}
            review = reviews.combined_changes(both)
            if review["by"]["email"] == " management":
                review["by"]["email"] = me["email"]
            rv = reviews.send_back(S.work, pid, review)
        else:
            rv = reviews.request_changes(S.work, pid, me, comments, general)
    if as_reviewer:
        parts = list(comments) + (["general"] if general else [])
        audit.log("product.review_changes", "product", pid, j.get("name", pid),
                  f"Reviewed: asks for changes to {', '.join(parts)}",
                  {"comments": comments, "general": general, "group": (rv or {}).get("group")})
        _after_answer(pid, j, me)
    else:
        _sent_back(pid, j, rv, me)
    return {"status": S.store.status(pid)}


@router.post("/{pid}/reopen")
def reopen(pid: str):
    with LOCK:
        completed.set_locked(S.work, pid, False)
    audit.log("product.reopen", "product", pid, _name(pid))
    return {"status": S.store.status(pid)}


@router.post("/{pid}/keep-delivered")
def keep_delivered(pid: str, request: Request):
    """Lock again without building anything; edits stay saved as a draft. Not for a datasheet that needs its
    review (Settings > Approval workflow): only an approval locks it again."""
    _check_editable(pid, _me(request))
    if completed.needs_review(S.work, pid):
        raise HTTPException(409, "This datasheet needs a review: send it for review. Its current files stay "
                                 "downloadable until the new version is approved.")
    with LOCK:
        completed.set_locked(S.work, pid, True)
    audit.log("product.keep_delivered", "product", pid, _name(pid), "Locked again without rebuilding")
    return {"status": S.store.status(pid)}


@router.post("/{pid}/discard")
def discard(pid: str, request: Request):
    """Discard my edits and rebuild from sources."""
    j = get_product(pid)
    _check_editable(pid, _me(request))
    with LOCK:
        S.store.discard_draft(pid)
    if variants.is_variant(pid):            # back to the last approved version, or the main product + its row
        audit.log("product.discard", "product", pid, j.get("name", pid), "Edits discarded")
        return {"record": working_record(pid), "status": S.store.status(pid)}
    audit.log("product.discard", "product", pid, j.get("name", pid), "Edits discarded, rebuilt from sources")
    return {"record": fresh_record(j), "status": S.store.status(pid)}


@router.post("/{pid}/reimport")
def reimport(pid: str, request: Request, body: dict = Body(...)):
    """Rebuild the record from the chosen Master Catalogue pages (edits are discarded)."""
    j = get_product(pid)
    if variants.is_variant(pid):
        raise HTTPException(400, "A variant takes its sources from its main product: re-import there.")
    _check_editable(pid, _me(request))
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


def _images(pid: str) -> list[str]:
    return find_images(get_product(pid), S.P["images_dir"], hidden_images(S.work).get(pid, []))


@router.get("/{pid}/images")
def images(pid: str):
    return {"images": [{"path": p, "name": Path(p).name} for p in _images(pid)]}


def _image_in_use(path: Path) -> bool:
    """Whether any saved datasheet (a draft or an approved version, products and variants) points at this file."""
    name = path.name.lower()
    for folder in ("drafts", "approved"):
        for f in (Path(S.work) / folder).glob("*.json"):
            try:
                if name in f.read_text(encoding="utf-8").lower():
                    return True
            except OSError:
                continue
    return False


@router.delete("/{pid}/images")
def remove_image(pid: str, name: str, request: Request):
    """Take a picture off this datasheet's list (the X on a thumbnail). An upload no saved datasheet uses is deleted;
    a website image, or one a saved version still uses, is only hidden from this list (its file stays, so nothing
    built from it breaks). The picture the datasheet uses now can't be removed: pick another one first."""
    _check_editable(pid, _me(request), during_review=True)
    path = next((Path(p) for p in _images(pid) if Path(p).name == name), None)
    if path is None:
        raise HTTPException(404, "That picture isn't in this datasheet's list.")
    if Path(working_record(pid).get("image") or "").name.lower() == name.lower():
        raise HTTPException(409, "This is the picture the datasheet uses now: pick another one first.")
    with LOCK:
        uploads = (Path(S.P["images_dir"]) / "uploads").resolve()
        deleted = path.resolve().parent == uploads and not _image_in_use(path)
        if deleted:
            path.unlink(missing_ok=True)
        else:
            hide_image(S.work, pid, path.name)
    audit.log("product.image_remove", "product", pid, _name(pid),
              f"{'Deleted' if deleted else 'Took off the list'}: {path.name}", {"file": path.name, "deleted": deleted})
    return {"deleted": deleted, "images": [{"path": p, "name": Path(p).name} for p in _images(pid)]}


def _save_upload(up: UploadFile, stem: str):
    """Save an uploaded picture as uploads/<stem>-<yyyymmdd-hhmmss>.<ext>: every upload gets its own file, so a
    replaced picture shows as a change (reviews, History, audit log), the approved version keeps the picture it was
    built with, and browsers don't show a cached old one. Pictures nobody uses can be removed with the X."""
    ext = Path(up.filename or "").suffix.lower()
    if ext not in IMG_TYPES:
        raise HTTPException(400, f"Unsupported image type {ext or '?'} (use webp, png or jpg).")
    folder = Path(S.P["images_dir"]) / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = folder / f"{stem}-{stamp}{ext}"
    n = 2
    while dest.exists():
        dest = folder / f"{stem}-{stamp}-{n}{ext}"
        n += 1
    dest.write_bytes(up.file.read())
    return str(dest)


@router.post("/{pid}/image")
def upload_image(pid: str, request: Request, file: UploadFile = File(...)):
    get_product(pid)
    _check_editable(pid, _me(request), during_review=True)
    path = _save_upload(file, pid)
    audit.log("product.image", "product", pid, _name(pid), Path(path).name)
    return {"path": path}


@router.post("/{pid}/ordering-image")
def upload_ordering_image(pid: str, request: Request, file: UploadFile = File(...)):
    get_product(pid)
    if variants.is_variant(pid):
        raise HTTPException(400, "A variant datasheet has no ordering information.")
    _check_editable(pid, _me(request), during_review=True)
    path = _save_upload(file, f"{pid}_ordering")
    audit.log("product.ordering_image", "product", pid, _name(pid), Path(path).name)
    return {"path": path}


PAGE_IMG_TYPES = {".png", ".jpg", ".jpeg"}


@router.post("/{pid}/page-image")
def upload_page_image(pid: str, request: Request, file: UploadFile = File(...)):
    """A picture for the additional pages (drawings, views, 3D renders): png or jpg. Saved as
    uploads/<pid>_page-<time>.<ext>, kept out of the product-photo list."""
    get_product(pid)
    if Path(file.filename or "").suffix.lower() not in PAGE_IMG_TYPES:
        raise HTTPException(400, "Use a PNG or JPG picture.")
    _check_editable(pid, _me(request), during_review=True)
    path = _save_upload(file, f"{pid}_page")
    audit.log("product.page_image", "product", pid, _name(pid), Path(path).name)
    return {"path": path}


@router.get("/{pid}/delivered.png")
def delivered_png(pid: str):
    entry = completed.load(S.work).get(pid)
    pdf = completed.files(entry)[0] if entry else None
    if not pdf:
        raise HTTPException(404, "No PDF to preview.")
    return Response(pdf_page_png(str(pdf), pdf.stat().st_mtime), media_type="image/png",
                    headers={"Cache-Control": "no-cache"})


KINDS = ("pdf", "docx", "full-pdf", "full-docx")    # full-*: the all-pages version (with the additional pages)


def download_name(pid: str, entry: dict, kind: str) -> str:
    """What a download is called: <NAME>_Datasheet.pdf / .docx (<NAME>_Datasheet_Full.* for the all-pages version),
    also for files built before the rename that are still <NAME>_Catalogue.* on disk (or have another name)."""
    base = "_".join(p for p in safe_name({"name": entry.get("name") or _name(pid)}).split("_") if p)  # no "__"
    full = "_Full" if kind.startswith("full-") else ""
    return f"{base or pid}_Datasheet{full}.{'pdf' if kind.endswith('pdf') else 'docx'}"


def full_info(pid: str, entry: dict) -> dict | None:
    """The all-pages version of a delivered datasheet: {"pages", "pdf_name", "docx_name"}, or None (it has none)."""
    pdf, docx = completed.full_files(entry or {})
    if not (pdf or docx):
        return None
    return {"pages": entry.get("pages") or 0, "pdf_name": download_name(pid, entry, "full-pdf") if pdf else None,
            "docx_name": download_name(pid, entry, "full-docx") if docx else None}


@router.get("/{pid}/download/{kind}")
def download(pid: str, kind: str):
    if S.store.status(pid) in ("pending", "changes"):
        raise HTTPException(409, "Not available while the datasheet is in a review (sent for review, waiting for "
                                 "approval or sent back for changes): PDF and Word can be downloaded once it is approved.")
    entry = completed.load(S.work).get(pid)
    if not entry or kind not in KINDS:
        raise HTTPException(404, "Not built yet.")
    pdf, docx = completed.full_files(entry) if kind.startswith("full-") else completed.files(entry)
    f = pdf if kind.endswith("pdf") else docx
    if not f:
        raise HTTPException(404, "File not found.")
    mt = "application/pdf" if kind.endswith("pdf") else \
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    name = download_name(pid, entry, kind)
    what = ("All pages " if kind.startswith("full-") else "") + kind.split("-")[-1].upper()
    audit.log("product.download", "product", pid, entry.get("name") or _name(pid), f"{what}: {name}")
    # no-store: the URL stays the same after a rebuild, so a cached copy would show the previous version
    return FileResponse(f, media_type=mt, filename=name, headers={"Cache-Control": "no-store"})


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
    if variants.is_variant(pid):
        return _delete_variant(pid, name)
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

# ------------------------------------------------------------------ variant datasheets
@router.get("/{pid}/variants")
def list_variants(pid: str):
    """A main product's variants (from its variants table, plus ones added by hand) and which have datasheets."""
    j = get_product(pid)
    if variants.is_variant(pid):
        raise HTTPException(400, "A variant has no variants of its own.")
    t = variants.table(j)
    reg = variants.of_parent(S.work, pid)
    by_part = {v["part"].lower(): (vid, v) for vid, v in reg.items()}
    items = []
    for p in t["parts"]:
        vid, v = by_part.pop(p["part"].lower(), (None, None))
        items.append({"part": p["part"], "attrs": p["attrs"], "id": vid or variants.make_id(pid, p["part"]),
                      "created": bool(vid), "custom": False, "status": S.store.status(vid) if vid else None,
                      "outdated": bool(vid) and variant_outdated(vid)})
    for vid, v in by_part.values():                 # added by hand (not in the website's table)
        items.append({"part": v["part"], "attrs": v.get("attrs") or {}, "id": vid, "created": True, "custom": True,
                      "status": S.store.status(vid)})
    return {"headers": t["headers"], "variants": items}


@router.post("/{pid}/variants")
def create_variants(pid: str, request: Request, body: dict = Body(...)):
    """Create variant datasheets: {"parts": ["RTS04-1", ...]} or {"all": true} from the variants table, or
    {"custom": {"part": "RTS99", "attrs": {...}}} for a variant that isn't in the table."""
    j = get_product(pid)
    if variants.is_variant(pid):
        raise HTTPException(400, "A variant has no variants of its own.")
    me = _me(request)
    t = variants.table(j)
    made = []
    with LOCK:
        have = {v["part"].lower() for v in variants.of_parent(S.work, pid).values()}
        if body.get("custom"):
            c = body["custom"]
            part = str(c.get("part") or "").strip()
            if part.lower() in {p["part"].lower() for p in t["parts"]}:
                raise HTTPException(400, f"{part} is already in {j.get('name')}'s variants table: create it from the list.")
            try:
                made.append(variants.create(S.work, pid, part, {k: str(v) for k, v in (c.get("attrs") or {}).items()},
                                            True, me))
            except ValueError as e:
                raise HTTPException(400, str(e))
        else:
            wanted = {str(p).lower() for p in body.get("parts") or []}
            for p in t["parts"]:
                if (body.get("all") or p["part"].lower() in wanted) and p["part"].lower() not in have:
                    made.append(variants.create(S.work, pid, p["part"], p["attrs"], False, me))
    for vid in made:
        audit.log("variant.create", "product", vid, _name(vid), f"Variant datasheet of {j.get('name', pid)}",
                  {"parent": pid, "attrs": variants.load(S.work)[vid].get("attrs")})
    return {"created": made}


@router.post("/{pid}/prefill")
def prefill_variant(pid: str, request: Request, body: dict = Body(...)):
    """Fill a variant's current record in from its row (title, subtitle, tiles, highlights, cellular / Wi-Fi /
    RS485 … rows, ordering). Returns the record; the editor shows it and autosave stores it."""
    j = get_product(pid)
    if not variants.is_variant(pid):
        raise HTTPException(400, "Only variant datasheets are filled in from a variants table.")
    _check_editable(pid, _me(request))
    rec = body.get("record") or working_record(pid)
    return {"record": variants.apply_details(rec, j["variant"], j["parent_name"]),
            "details": variants.details(j["variant"].get("attrs") or {})}


def _delete_variant(vid, name):
    """Remove a variant datasheet: its register entry, draft, approved version and completed entry.
    Built files are kept."""
    _check_editable(vid)
    with LOCK:
        variants.remove(S.work, vid)
        S.store.discard_draft(vid)
        (Path(S.work) / "approved" / f"{vid}.json").unlink(missing_ok=True)
        completed.remove(S.work, vid)
        reviews.clear(S.work, vid)
    audit.log("variant.delete", "product", vid, name, "Variant datasheet removed; built files were kept")
    return {"ok": True}
