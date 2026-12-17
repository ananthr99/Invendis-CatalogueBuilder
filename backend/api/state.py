"""Shared server state and the record logic the Streamlit app kept in app.py (fresh records, statuses, ...)."""
import copy
import threading
from functools import lru_cache
from pathlib import Path

import pymupdf

from core import compliance, completed
from core.master_pdf import MasterCatalogue
from core.merge import build_record
from core.sources import ROOT, Store, find_images, load_config, load_products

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
    return load_products(S.P["json_dir"])


def get_product(pid):
    j = products().get(pid)
    if not j:
        from fastapi import HTTPException
        raise HTTPException(404, f"Unknown product {pid}")
    return j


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
    imgs = find_images(j, S.P["images_dir"])
    rec = build_record(j, mc, S.cfg, imgs[0] if imgs else "", brief, detailed, S.store.use_cases())
    rec["sources"]["match"] = how
    return compliance.normalize(rec, S.cfg)


def working_record(pid):
    """What the editor opens: the draft, else the approved record, else a fresh one from the sources."""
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
