"""Saved custom catalogues (work/custom_catalogues.json): a name, the chosen datasheets in order, the cover text,
who created it and when, and the built PDF (output/_catalogues/<name>.pdf: the name the user gave it; a second
catalogue with the same name gets "<name> (2).pdf"), so nobody has to choose and arrange the products again.

  {"<id>": {"id", "name", "items": [product ids in order], "cover": {eyebrow, title_top, title_main, year, tagline,
            index_title}, "created_by": {email, name}, "created_at", "built_by", "built_at", "pdf", "page_count",
            "product_count", "versions": {pid: generated_at of the datasheet it used}, "warnings": [...]}}
"""
import json
import re
import uuid
from pathlib import Path

from .sources import relocate

FILE = "custom_catalogues.json"
FOLDER = "_catalogues"          # in the output folder (folders starting with "_" aren't product folders)
COVER_KEYS = ("eyebrow", "title_top", "title_main", "year", "tagline", "index_title")


def _path(work_dir) -> Path:
    return Path(work_dir) / FILE


def load(work_dir) -> dict:
    f = _path(work_dir)
    try:
        reg = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        reg = {}
    for e in reg.values():
        if e.get("pdf"):
            e["pdf"] = relocate(e["pdf"])
    return reg


def save(work_dir, reg) -> None:
    _path(work_dir).write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def pdf_path(output_dir, name: str, cid: str, reg: dict) -> Path:
    """Where the catalogue's PDF is saved: output/_catalogues/<name>.pdf. Its own current file keeps its name; a name
    another catalogue's file already has gets " (2)", " (3)" … (compared ignoring case, as Windows does)."""
    d = Path(output_dir) / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    mine = Path((reg.get(cid) or {}).get("pdf") or "")
    taken = {Path(e["pdf"]).name.lower() for k, e in reg.items() if k != cid and e.get("pdf")}
    base = file_name(name)[:-4]
    for n in range(1, 1000):
        p = d / (f"{base}.pdf" if n == 1 else f"{base} ({n}).pdf")
        if p.name.lower() in taken:
            continue
        if p.exists() and p.resolve() != (mine.resolve() if mine.name else None):
            continue                    # a file nobody's entry points at (copied in by hand): left alone
        return p
    return d / f"{cid}.pdf"


def name_files(work_dir) -> None:
    """Catalogues saved before PDFs were named after the catalogue (output/_catalogues/<id>.pdf): renamed to
    <name>.pdf, once."""
    reg = load(work_dir)
    changed = False
    for cid, e in reg.items():
        p = Path(e.get("pdf") or "")
        if p.stem == cid and p.is_file():
            new = pdf_path(p.parent.parent, e.get("name", ""), cid, reg)
            if new != p:
                p.replace(new)
                e["pdf"] = str(new)
                changed = True
    if changed:
        save(work_dir, reg)


def file_name(name: str) -> str:
    """The download's name: the catalogue's name as a plain file name, ending in .pdf."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip()).strip(" .") or "Catalogue"
    return n if n.lower().endswith(".pdf") else f"{n}.pdf"


def clean_cover(cover: dict | None) -> dict:
    return {k: str((cover or {}).get(k) or "").strip()[:200] for k in COVER_KEYS}
