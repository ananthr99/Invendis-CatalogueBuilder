"""The datasheets that catalogues are built from (the Master Catalogue and custom catalogues).

A datasheet can go in a catalogue when it has approved files: its last approved PDF and the HTML it was printed
from. While a newer version is being edited or reviewed, the last approved version is the one used.
"""
from core import catalogue_pages, completed, mc_state
from core.sources import ROOT

from .state import S, all_products


def logos() -> tuple[str, str]:
    """The Invendis and SILBO logos for the cover and index pages (data/images/invendis*, silbo*)."""
    d = ROOT / "data" / "images"
    inv = next(d.glob("invendis*"), None) if d.exists() else None
    if not inv and (ROOT / "invendis_logo.png").exists():
        inv = ROOT / "invendis_logo.png"
    sil = next(d.glob("silbo*"), None) if d.exists() else None
    return str(inv or ""), str(sil or "")


def datasheets() -> dict[str, dict]:
    """{pid: {id, name, category, pdf, html, pages, version, parent, order}} for every datasheet with approved
    files. category: the label in its header bar (as the index shows it); version: when its files were built."""
    prods = all_products()
    out = {}
    for pid, e in completed.load(S.work).items():
        j = prods.get(pid)
        pdf, _ = completed.files(e)
        if not j or not pdf:
            continue
        html = catalogue_pages.html_of(pdf)
        hi, pi = catalogue_pages.html_info(html), catalogue_pages.pdf_info(pdf)
        out[pid] = {"id": pid, "name": e.get("name") or j.get("name") or pid,
                    "category": hi.get("category") or pi.get("category") or j.get("cat") or "Other",
                    "pdf": str(pdf), "html": str(html) if html else None, "pages": pi.get("pages") or 1,
                    "version": e.get("generated_at"), "parent": j.get("parent"), "order": j.get("order") or 0}
    return out


def for_index(d: dict, settings: dict) -> dict:
    """The datasheet with the Master Catalogue settings' display name / category for the index applied."""
    return {**d, "name": (settings.get("name_overrides") or {}).get(d["name"], d["name"]),
            "category": (settings.get("cat_overrides") or {}).get(d["name"], d["category"]),
            "own_name": d["name"]}


def cat_order(settings: dict) -> list[str]:
    return [c.strip() for c in str(settings.get("cat_order") or "").split(",") if c.strip()]


def master_items(settings: dict | None = None) -> list[dict]:
    """The full Master Catalogue: every approved main product (no variants), by category (the settings' category
    order), then by its Position (the product's header section), then by name."""
    settings = settings or mc_state.load(S.work)
    items = [for_index(d, settings) for d in datasheets().values() if not d["parent"]]
    order = cat_order(settings)
    rank = {c.lower(): i for i, c in enumerate(order)}
    items.sort(key=lambda d: (rank.get(d["category"].lower(), len(rank)), d["category"].lower(),
                              d["order"] or 999, d["name"].lower()))
    return items
