"""Saved custom catalogues (work/custom_catalogues.json): a name, the chosen datasheets in order, the cover text,
who created it and when, and the built PDF (output/_catalogues/<id>.pdf), so nobody has to choose and arrange the
products again.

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


def pdf_path(output_dir, cid: str) -> Path:
    d = Path(output_dir) / FOLDER
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{cid}.pdf"


def file_name(name: str) -> str:
    """The download's name: the catalogue's name as a plain file name, ending in .pdf."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip()).strip(" .") or "Catalogue"
    return n if n.lower().endswith(".pdf") else f"{n}.pdf"


def clean_cover(cover: dict | None) -> dict:
    return {k: str((cover or {}).get(k) or "").strip()[:200] for k in COVER_KEYS}
