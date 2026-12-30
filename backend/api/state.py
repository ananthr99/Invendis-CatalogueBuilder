"""Shared server state and the record logic the Streamlit app kept in app.py (fresh records, statuses, ...)."""
import copy
import threading
from functools import lru_cache
from pathlib import Path

import pymupdf

from core import compliance, completed, variants
from core.master_pdf import MasterCatalogue
from core.merge import build_record
from core.sources import ROOT, Store, find_images, hidden_images, load_config, load_products

# One lock around read-modify-write of the shared JSON files (completed register, mappings, drafts):
# every browser talks to this one process, so two users can't drop each other's changes.
LOCK = threading.RLock()

STATUS_TEXT = {"approved": "completed", "edited": "reopened", "draft": "draft", "new": "not started"}
SOURCE_TEXT = {"app": "Approved and built in this app",
               "detected": "Found in the output folder (built earlier, e.g. with the previous version of the tool)",
               "manual": "Marked as completed by hand"}


class _State:
    def __init__(self):
        self.reload()

    def reload(self):
        """(Re)read config.yaml, e.g. after the shared footer was saved."""
        self.cfg = load_config()
        self.P = self.cfg["paths"]
        self.store = Store(self.P["work_dir"])

    @property
    def work(self):
        return self.P["work_dir"]


S = _State()
_mc = {"key": None, "obj": None}


def get_master():
    p = Path(S.P["master_pdf"])
    if not p.exists():
        return None
    key = (str(p), p.stat().st_mtime)
    if _mc["key"] != key:
        _mc["obj"], _mc["key"] = MasterCatalogue(p), key
    return _mc["obj"]


def products():
    """The main products (website JSONs + products created in the app). Variants are separate: all_products()."""
    return load_products(S.P["json_dir"])


def variant_product(vid, prods=None):
    """A variant datasheet as a product: its main product's JSON, with the variant's id, part number and row."""
    v = variants.load(S.work).get(vid)
    pj = (prods or products()).get(variants.parent_of(vid)) if v else None
    if not v or not pj:
        return None
    vt = pj.get("variants") or {}
    pi = next((i for i, h in enumerate(vt.get("headers") or []) if "part" in str(h).lower()),
              len(vt.get("headers") or []) - 1)
    rows = [r for r in vt.get("rows") or [] if len(r) > pi and str(r[pi]).strip().lower() == v["part"].lower()]
    return {**pj, "id": vid, "name": v["part"], "parent": pj["id"], "parent_name": pj.get("name", pj["id"]),
            "variant": v, "custom": False, "variants": {"headers": vt.get("headers") or [], "rows": rows}}


def all_products():
    """Main products, each followed by its variant datasheets."""
    prods = products()
    reg = variants.load(S.work)
    out = {}
    for pid, j in prods.items():
        out[pid] = j
        for vid in sorted((v for v, e in reg.items() if e.get("parent") == pid), key=lambda v: reg[v]["part"]):
            vj = variant_product(vid, prods)
            if vj:
                out[vid] = vj
    return out


def get_product(pid):
    j = variant_product(pid) if variants.is_variant(pid) else products().get(pid)
    if not j:
        from fastapi import HTTPException
        raise HTTPException(404, f"Unknown product {pid}")
    return j


def parent_base(parent):
    """The main product's record a variant builds on: its approved version (so the main product's unapproved
    edits don't reach the variants), else its current draft / fresh record."""
    rec = S.store.approved(parent) or S.store.draft(parent) or fresh_record(get_product(parent))
    return compliance.normalize(rec, S.cfg)


def variant_doc(vid):
    """The variant's saved overrides: its draft, else its approved version, else None (not edited yet)."""
    return S.store.draft(vid) or S.store.approved(vid)


def variant_overrides(vid, base=None):
    doc = variant_doc(vid)
    if doc is not None:
        return doc.get("overrides") or {}
    v = variants.load(S.work).get(vid) or {}
    return variants.initial_overrides(base if base is not None else parent_base(variants.parent_of(vid)), v)


def fresh_record(j, brief=None, detailed=None):
    """Build a record from the sources (website JSON + Master Catalogue pages + image), as app.py did."""
    mc = get_master()
    how = "manual"
    if mc and brief is None:
        m = S.store.mappings().get(j["id"])
        if m:
            brief, detailed = m["brief"], m["detailed"]
        else:
            parts = [r[-1] for r in (j.get("variants") or {}).get("rows", [])]
            brief, how = mc.match_brief(j.get("name", ""), parts, j.get("cpu", ""))
            detailed = mc.detailed_for(brief) if brief else None
    imgs = find_images(j, S.P["images_dir"], hidden_images(S.work).get(j["id"], []))
    rec = build_record(j, mc, S.cfg, imgs[0] if imgs else "", brief, detailed, S.store.use_cases())
    rec["sources"]["match"] = how
    return compliance.normalize(rec, S.cfg)


def variant_record(vid, base, overrides):
    """A variant's full record: the main product's record + the variant's overrides (no ordering section)."""
    rec = variants.merge(base, overrides)
    rec.update(id=vid, variant_of=variants.parent_of(vid))
    variants.no_ordering(rec)              # never ordering information on a variant (also older saved drafts)
    return compliance.normalize(rec, S.cfg)


def variant_outdated(vid, base=None):
    """An approved variant whose main product was approved again with changes the variant inherits: what it would
    print now differs from what was approved and built. (False when it isn't approved, or is being edited.)"""
    e = completed.load(S.work).get(vid)
    ad = S.store.approved(vid)
    if not e or not e.get("locked", True) or not ad or S.store.draft(vid):
        return False
    base = base if base is not None else parent_base(variants.parent_of(vid))
    if ad.get("fingerprint"):
        return variants.fingerprint(variant_record(vid, base, ad.get("overrides") or {})) != ad["fingerprint"]
    return (base.get("approved_at") or None) != (ad.get("base_approved_at") or None)


def working_record(pid):
    """What the editor opens: the draft, else the approved record, else a fresh one from the sources.
    A variant: its main product's record + the variant's overrides."""
    if variants.is_variant(pid):
        base = parent_base(variants.parent_of(pid))
        return variant_record(pid, base, variant_overrides(pid, base))
    rec = S.store.draft(pid) or S.store.approved(pid) or fresh_record(get_product(pid))
    return compliance.normalize(rec, S.cfg)


def is_locked(pid):
    e = completed.load(S.work).get(pid)
    return bool(e and e.get("locked", True))


def next_to_review(after, prods=None):
    order = list(prods or products())
    if after not in order:
        return None
    i = order.index(after)
    rest = order[i + 1:] + order[:i]
    return next((p for p in rest if S.store.status(p) != "approved"), None)


@lru_cache(maxsize=32)
def pdf_page_png(path, mtime, page=0, zoom=2.0):
    doc = pymupdf.open(path)
    return doc[page].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


def safe_path(p):
    """Only serve files that belong to this app (project folder or the configured data folders)."""
    p = Path(p).resolve()
    roots = [ROOT] + [Path(S.P[k]).resolve() for k in ("json_dir", "images_dir", "output_dir", "work_dir")]
    roots.append(Path(S.P["output_dir"]).resolve().parent)
    if not any(p == r or r in p.parents for r in roots) or not p.is_file():
        from fastapi import HTTPException
        raise HTTPException(404, "File not found")
    return p


def deep(x):
    return copy.deepcopy(x)
