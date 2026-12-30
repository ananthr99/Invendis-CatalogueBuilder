"""Review requests (work/reviews.json): datasheets sent for review, and the answer while it is "changes requested".

One entry per product:
  {"state": "pending" | "changes", "name": ..., "category": ..., "by": {"email", "name"}, "at": ISO time,
   "note": "...", "approvers": [emails: the reviewers picked when sending],
   "flow": 2, "stage": "review" | "management",
   "reviewers": {email: {"state": "pending" | "approved" | "changes", "name", "at",
                         "sections": [sections checked], "comment": "...",          (approved)
                         "comments": {section: text}, "general": "..."}},         (changes)
   "review": {"by": {"email", "name"}, "at": ISO time, "comments": {section: text}, "general": "..."}}   (changes only)

Two stages (flow 2): every picked reviewer approves (stage "review"), then any one management member gives the
final approval (stage "management"). A reviewer who requests changes waits for the others; once every reviewer has
answered, the editor gets all the comments together. Management can send it back at any stage.
Entries without "flow" were sent before the two stages: any one of their approvers (or management) approves.

pending   waiting for reviewers or management; the product can't be edited (see api/routers/products.py)
changes   sent back; the editor fixes it and sends it again (which replaces the entry)
Approving or withdrawing removes the entry; the full history stays in the audit log."""
import json
from .timeutil import now_iso
from pathlib import Path

FILE = "reviews.json"


def _path(work_dir):
    return Path(work_dir) / FILE


def _now():
    return now_iso()


def _person(user):
    return {"email": user["email"], "name": user.get("name") or user["email"]}


def load(work_dir):
    f = _path(work_dir)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def save(work_dir, reg):
    _path(work_dir).write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")


def get(work_dir, pid):
    return load(work_dir).get(pid)


def is_pending(work_dir, pid):
    e = get(work_dir, pid)
    return bool(e and e.get("state", "pending") == "pending")


def submit(work_dir, pid, name, category, user, note, approvers, group=None, snap=None, kept=None, recheck=None,
           previous=None):
    """Send for review. kept: {email: their approval last time} that still holds (nothing they checked changed);
    recheck: {email: [their checked sections that changed]} for reviewers asked again because of that.
    Everyone kept: it goes straight to management."""
    kept, recheck = kept or {}, recheck or {}
    reviewers = {e: ({**kept[e], "kept": True} if e in kept else
                     {"state": "pending", **({"recheck": recheck[e]} if recheck.get(e) else {})}) for e in approvers}
    reg = load(work_dir)
    all_kept = bool(approvers) and all(e in kept for e in approvers)
    reg[pid] = {"state": "pending", "name": name, "category": category, "by": _person(user), "at": _now(),
                "note": (note or "").strip(), "approvers": approvers, "flow": 2,
                "stage": "management" if all_kept else "review", "reviewers": reviewers, "snapshot": snap or {}}
    if previous:                            # sent again after "changes": what was asked last time
        reg[pid]["previous"] = previous
    if all_kept:
        reg[pid]["management_at"] = reg[pid]["at"]
    if group:
        reg[pid]["group"] = group
    save(work_dir, reg)
    return reg[pid]


# ---------------------------------------------------------------- group requests (work/review_groups.json)
# Several datasheets of one family (a main product and/or its variants) sent in one request: one email, one review
# screen. Each item still has its own entry above (locking, statuses, approve / request changes one by one);
# the group record ties them together and collects the decisions, so one summary email goes out at the end.
#   {gid: {"family", "family_name", "category", "by", "at", "note", "approvers", "items": [{"id", "name"}],
#          "decisions": {id: {"state": "approved" | "changes" | "withdrawn", "by", "at"}}, "done": bool}}
GROUPS = "review_groups.json"


def _gpath(work_dir):
    return Path(work_dir) / GROUPS


def groups(work_dir) -> dict:
    f = _gpath(work_dir)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def _save_groups(work_dir, g):
    _gpath(work_dir).write_text(json.dumps(g, indent=2, ensure_ascii=False), encoding="utf-8")


def group_get(work_dir, gid):
    return groups(work_dir).get(gid)


def group_create(work_dir, gid, family, family_name, category, items, user, note, approvers=None):
    g = groups(work_dir)
    g[gid] = {"family": family, "family_name": family_name, "category": category, "by": _person(user), "at": _now(),
              "note": (note or "").strip(), "approvers": approvers or [], "items": items, "decisions": {},
              "done": False}
    _save_groups(work_dir, g)
    return g[gid]


def group_decide(work_dir, gid, pid, state, user):
    """Record one item's outcome. Returns the group; "done" is set once every item is decided."""
    g = groups(work_dir)
    grp = g.get(gid)
    if not grp:
        return None
    grp["decisions"][pid] = {"state": state, "by": _person(user), "at": _now()}
    grp["done"] = all(i["id"] in grp["decisions"] for i in grp["items"])
    _save_groups(work_dir, g)
    return grp


# ---------------------------------------------------------------- two stages (flow 2)
def two_stage(e) -> bool:
    return bool(e) and e.get("flow") == 2


def reviewer_state(e, email) -> str | None:
    """This person's answer on a two-stage request: pending / approved / changes, or None (not a reviewer of it)."""
    r = ((e or {}).get("reviewers") or {}).get((email or "").lower())
    return r.get("state") if r else None


def reviewer_answer(work_dir, pid, user, state, **fields):
    """Record one reviewer's answer (state "approved" with sections + comment, or "changes" with comments)."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["reviewers"][user["email"].lower()] = {"state": state, "name": user.get("name") or user["email"], "at": _now(),
                                             **fields}
    save(work_dir, reg)
    return e


def counts(e) -> dict:
    """{"approved": n, "changes": n, "pending": n, "total": n} over the picked reviewers."""
    states = [r.get("state") for r in (e.get("reviewers") or {}).values()]
    return {k: states.count(k) for k in ("approved", "changes", "pending")} | {"total": len(states)}


def to_management(work_dir, pid):
    """Every reviewer approved: the request moves on to management."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["stage"] = "management"
    e["management_at"] = _now()
    save(work_dir, reg)
    return e


def combined_changes(e) -> dict:
    """Every reviewer's "changes" answer merged into one review for the editor: per section and general, each
    comment starts with the reviewer's name when more than one reviewer commented."""
    asked = [(em, r.get("name") or em, r) for em, r in (e.get("reviewers") or {}).items()
             if r.get("state") == "changes"]
    many = len(asked) > 1
    comments: dict[str, list] = {}
    general = []
    for _, name, r in asked:
        for k, v in (r.get("comments") or {}).items():
            comments.setdefault(k, []).append(f"{name}: {v}" if many else v)
        if r.get("general"):
            general.append(f"{name}: {r['general']}" if many else r["general"])
    by = {"email": asked[0][0], "name": asked[0][1]} if len(asked) == 1 else \
        {"email": "", "name": ", ".join(n for _, n, _ in asked)}
    return {"by": by, "comments": {k: "\n".join(v) for k, v in comments.items()}, "general": "\n".join(general)}


def send_back(work_dir, pid, review):
    """Back to the editor with this review ({by, comments, general}). The reviewers' answers stay in the entry."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["state"] = "changes"
    e["review"] = {**review, "at": _now()}
    save(work_dir, reg)
    return e


def request_changes(work_dir, pid, reviewer, comments, general):
    """The approver's answer: {section: comment} plus a general comment. The product becomes editable again."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["state"] = "changes"
    e["review"] = {"by": _person(reviewer), "at": _now(), "comments": comments, "general": general}
    save(work_dir, reg)
    return e


def clear(work_dir, pid):
    reg = load(work_dir)
    if reg.pop(pid, None) is not None:
        save(work_dir, reg)


# ---------------------------------------------------------------- sending again: keep approvals that still hold
# Which record fields each review section covers (the editor's steps; frontend/src/editor/inherit.ts STEP_FIELDS).
# The product image shows in the header. Anything else not listed counts as page layout.
SECTION_FIELDS = {
    "header": ["name", "subtitle", "bar_title", "category_plural", "category", "eyebrow", "order", "description",
               "image"],
    "tiles": ["tiles", "badges"],
    "hardware": ["hardware"],
    "software": ["software"],
    "management": ["management"],
    "ordering": ["ordering", "ordering_mode", "ordering_image"],
    "physical": ["physical", "use_cases", "ip_rating"],
    "compliance": ["compliance"],
    "footer": ["footer"],
    "layout": ["placement", "density"],
    "pages": ["extra_sections"],          # the additional pages after page 1 (core/extra_pages.py)
}
_NOT_CONTENT = {"id", "variant_of", "overrides", "status", "updated", "approved_at", "created", "conflicts", "_built",
                "sources", "footer_saved"}


def snapshot(rec: dict) -> dict:
    """A fingerprint per review section of the record as sent: {section: hash}."""
    import hashlib
    known = {f for fs in SECTION_FIELDS.values() for f in fs}
    out = {}
    for sec, fields in SECTION_FIELDS.items():
        if sec == "layout":
            fields = fields + sorted(k for k in rec if k not in known and k not in _NOT_CONTENT and not k.startswith("_"))
        blob = json.dumps({f: rec.get(f) for f in fields}, sort_keys=True, ensure_ascii=False, default=str)
        out[sec] = hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]
    return out


def changed_since(old_snap: dict | None, rec: dict) -> list[str] | None:
    """Sections that differ from the snapshot; None when there is no snapshot to compare with."""
    if not old_snap:
        return None
    new = snapshot(rec)
    # a section added after the snapshot was taken (e.g. "pages"): changed only if the record has something in it
    return [s for s in SECTION_FIELDS if (new.get(s) != old_snap.get(s)) if s in old_snap
            or any(rec.get(f) for f in SECTION_FIELDS[s])]


def carry_over(prev: dict | None, rec: dict, picked: list[str], fresh: bool = False) -> dict:
    """Sending again after "changes": which earlier approvals still hold. A picked reviewer who approved last time
    keeps the approval when none of the sections they checked has changed since; everyone else reviews again.
    -> {email: {"keep": bool, "changed": [their checked sections that changed], "before": state last time}}"""
    out = {}
    last = (prev or {}).get("reviewers") or {}
    changed = changed_since((prev or {}).get("snapshot"), rec) if two_stage(prev) else None
    for e in picked:
        r = last.get(e) or {}
        if r.get("snap"):                   # compare with what they saw when they approved (edits during review)
            changed = changed_since(r["snap"], rec)
        else:
            changed = changed_since((prev or {}).get("snapshot"), rec) if two_stage(prev) else None
        mine = [s for s in r.get("sections") or [] if changed is not None and s in changed]
        keep = (not fresh and changed is not None and r.get("state") == "approved" and not mine)
        out[e] = {"keep": keep, "changed": mine, "before": r.get("state")}
    return out


# ---------------------------------------------------------------- editing during review
def fields_to_sections(fields) -> list[str]:
    """Record fields (hardware, tiles, image, ...) -> the review sections they belong to."""
    out = []
    for f in fields or []:
        if f in _NOT_CONTENT or f.startswith("_"):
            continue
        sec = next((s for s, fs in SECTION_FIELDS.items() if f in fs), "layout")
        if sec not in out:
            out.append(sec)
    return [s for s in SECTION_FIELDS if s in out]


def record_edit(work_dir, pid, user, sections) -> list[str]:
    """Someone edited a datasheet that waits for review: note which sections, per person, and put back to
    "hasn't answered" every other reviewer who had approved one of those sections (they checked an earlier
    version). Their own approval stays. If the request was with management, it goes back to the reviewers.
    Returns the emails whose approval was reset."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not two_stage(e) or e.get("state", "pending") != "pending" or not sections:
        return []
    me = (user.get("email") or "").lower()
    ed = e.setdefault("edits", {}).setdefault(me, {"name": user.get("name") or me, "sections": []})
    ed["sections"] = [s for s in SECTION_FIELDS if s in set(ed["sections"]) | set(sections)]
    ed["at"] = _now()
    reset = []
    for em, r in (e.get("reviewers") or {}).items():
        if em == me or r.get("state") != "approved":
            continue
        hit = [s for s in r.get("sections") or [] if s in sections]
        if hit:
            e["reviewers"][em] = {"state": "pending", "recheck": hit, "changed_by": user.get("name") or me}
            reset.append(em)
    if reset and e.get("stage") == "management":
        e["stage"] = "review"
        e.pop("management_at", None)
    save(work_dir, reg)
    return reset


# ---------------------------------------------------------------- changing the reviewers mid-review
def change_reviewers(work_dir, pid, add, remove):
    """Add reviewers (they start at "hasn't answered") and take others off. If someone is added while it is with
    management, it goes back to the reviewers. The caller decides what follows (everyone approved -> management)."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    for em in remove:
        e["reviewers"].pop(em, None)
    for em in add:
        e["reviewers"].setdefault(em, {"state": "pending", "added": True})
    e["approvers"] = list(e["reviewers"])
    if add and e.get("stage") == "management":
        e["stage"] = "review"
        e.pop("management_at", None)
    save(work_dir, reg)
    return e


def mark_override(work_dir, pid, user, reason, waiting):
    """Management approves without waiting for every reviewer: remember who, why and who hadn't approved."""
    reg = load(work_dir)
    e = reg.get(pid)
    if not e:
        return None
    e["override"] = {"by": _person(user), "at": _now(), "reason": reason, "waiting_for": waiting}
    save(work_dir, reg)
    return e


# ---------------------------------------------------------------- "what changed since it was sent back"
# The datasheet as it went back to the editor (work/review_versions/<id>.json), so that when it is sent again
# the reviewers see exactly what changed next to what they asked for (core/record_diff.py).
def _vpath(work_dir, pid):
    return Path(work_dir) / "review_versions" / f"{pid}.json"


def save_returned(work_dir, pid, record):
    p = _vpath(work_dir, pid)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"at": _now(), "record": record}, ensure_ascii=False), encoding="utf-8")


def returned(work_dir, pid) -> dict | None:
    """{"at", "record"}: the version that was last sent back to the editor, or None."""
    p = _vpath(work_dir, pid)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except ValueError:
        return None
