"""Record -> HTML (Jinja) -> PDF (Playwright/Chromium in a subprocess)."""
import base64
import copy
import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import segno
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .footer import company_ctx, effective_footer
from . import compliance, extra_pages
from .icons import icon, is_logo
from .sources import ROOT, prepared_image

ENV = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "j2"]))


@lru_cache(maxsize=1)
def _fonts():
    f = ROOT / "assets" / "fonts"
    return {"roboto": base64.b64encode((f / "Roboto.woff2").read_bytes()).decode(),
            "condensed": base64.b64encode((f / "RobotoCondensed.woff2").read_bytes()).decode()}


@lru_cache(maxsize=64)
def _image_uri(path, mtime):
    return "data:image/webp;base64," + base64.b64encode(prepared_image(path, "WEBP")).decode()


@lru_cache(maxsize=8)
def qr_svg_uri(url, color="#0B1F7A"):
    """Vector QR (data URI) for the HTML/PDF page."""
    return segno.make(url, error="m").svg_data_uri(scale=4, border=2, dark=color)


def qr_display_url(url):
    return url.split("://", 1)[-1].rstrip("/")


def _logo_uri():
    for ext, mime in ((".svg", "image/svg+xml"), (".png", "image/png")):
        p = ROOT / "assets" / f"logo{ext}"
        if p.exists():
            return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
    return None


MOVABLE = ["management", "physical", "ordering", "usecases", "compliance"]          # canonical order within a column
DEFAULT_SIDE = {"management": "right", "physical": "left", "ordering": "left", "usecases": "right", "compliance": "right"}


def layout(r, arrangement=None):
    """Two columns of sections. Hardware is always top-left and Software top-right; the other sections
    start on their default side and are re-arranged on the page (fitPage) to fit one A4 sheet.
    arrangement = {"left": [ids], "right": [ids]} (from the PDF build) applies a known arrangement."""
    shown = lambda rows: [x for x in rows if x.get("show", True) and (x.get("key") or x.get("value"))]
    variant = bool(r.get("variant_of"))     # a variant datasheet never shows ordering information (table or image)
    o = {} if variant else (r.get("ordering") or {})
    secs = {"hardware": ("Hardware Specifications", "kv", shown(r["hardware"])),
            "software": ("Software & Networking Specifications", "kv", shown(r["software"])),
            "physical": ("Physical Specifications", "kv", shown(r["physical"])),
            # rows editors move here from Software (CLI, SSH, SNMP, Web …); records before 2026-12-29 have none
            "management": ("Management Function", "kv", shown(r.get("management") or []))}
    oimg = None if variant else ordering_image(r)
    secs["ordering"] = ("Ordering Information", "ordering_image", [oimg]) if oimg else \
        ("Ordering Information", "ordering", o.get("rows", []))
    secs["usecases"] = ("Typical Applications / Use Cases", "usecases", [u for u in r["use_cases"] if u.get("title")])
    secs["compliance"] = ("Compliance", "compliance",
                          [dict(c, cls="ce" if c.get("icon") == "ce" else ("mk" if is_logo(c.get("icon")) else ""))
                           for c in compliance.shown(compliance.normalize(dict(r)))])
    pins = r.get("placement") or {}
    if arrangement:
        cols_ids = [list(arrangement.get("left", [])), list(arrangement.get("right", []))]
    else:
        side = {m: pins.get(m) if pins.get(m) in ("left", "right") else DEFAULT_SIDE[m] for m in MOVABLE}
        cols_ids = [["hardware"] + [m for m in MOVABLE if side[m] == "left"],
                    ["software"] + [m for m in MOVABLE if side[m] == "right"]]
    placed = {i for c in cols_ids for i in c}
    for i in ["hardware", "physical", "ordering"]:          # anything missing from a stale arrangement
        if i not in placed:
            cols_ids[0].append(i)
    for i in ["software", "management", "usecases", "compliance"]:
        if i not in placed:
            cols_ids[1].append(i)
    cols = []
    for ids in cols_ids:
        out = []
        for sid in ids:
            title, kind, rows = secs[sid]
            if not rows:
                continue
            sec = {"id": sid, "title": title, "kind": kind, "rows": rows,
                   "pin": pins.get(sid, "auto") if sid in MOVABLE else "fixed"}
            if kind == "ordering":
                sec["headers"] = o.get("headers", [])
            out.append(sec)
        cols.append(out)
    return cols


def ordering_image(r):
    """Path of the product's ordering-information image when it should replace the table."""
    p = r.get("ordering_image")
    if not p or not Path(p).exists():
        return None
    has_table = bool((r.get("ordering") or {}).get("rows"))
    mode = r.get("ordering_mode") or ("table" if has_table else "image")
    return p if mode == "image" else None


def _extra(r):
    """The additional pages (core.extra_pages), each picture with its data URI for the page."""
    pages = extra_pages.paginate(r)
    for pg in pages:
        for b in pg:
            for c in b.get("cells", []):
                c["src"] = "data:image/webp;base64," + base64.b64encode(extra_pages.prepared(c["image"])[0]).decode()
    return pages


def render_html(r, cfg, preview=False, page_number=False, full=False):
    """full: page 1 and the additional pages (core.extra_pages), each with "Page n of N" in the header bar when there
    are several; otherwise page 1 alone, as always.
    page_number: print "| Page NN" in the header bar (r.order). Nothing uses it any more: a product's own files
    have no page number, and catalogues add it when they are built (core.catalogue_pages.with_page, which looks for
    the header bar's <div class="p"> in templates/catalogue.html.j2)."""
    r = compliance.normalize(copy.deepcopy(r), cfg)          # older records: e.g. Made in Bharat -> Made in India
    extra = _extra(r) if full else []
    foot = effective_footer(r, cfg)
    img = r.get("image")
    image = _image_uri(img, Path(img).stat().st_mtime) if img and Path(img).exists() else None
    return ENV.get_template("catalogue.html.j2").render(
        r=r, columns=layout(r), image=image, ordering_img=_ordering_img_uri(r), logo=_logo_uri(), fonts=_fonts(), icon=icon,
        company=company_ctx(foot, cfg), brand=cfg["brand"], preview=preview, page_number=page_number,
        qr=qr_ctx(foot, cfg), extra=extra, pages=1 + len(extra),
        min_density=cfg.get("min_density", 0.86))


def _ordering_img_uri(r):
    p = ordering_image(r)
    if not p:
        return None
    return "data:image/png;base64," + base64.b64encode(_ordimg_png(p, Path(p).stat().st_mtime)).decode()


@lru_cache(maxsize=16)
def _ordimg_png(path, mtime):
    return prepared_image(path, "PNG")


def qr_ctx(foot, cfg):
    url = (foot.get("qr_url") or "").strip()
    if not url:
        return None
    return {"img": qr_svg_uri(url, cfg["brand"].get("primary_dark", "#0B1F7A")), "url": url,
            "display": qr_display_url(url), "title": foot.get("qr_title", ""), "caption": foot.get("qr_caption", "")}


def safe_name(r):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in r["name"])


# built files are named <NAME>_Datasheet.pdf / .docx / .html (before 2026-12-26: <NAME>_Catalogue.*)
FILE_WORD, OLD_FILE_WORD = "Datasheet", "Catalogue"


FULL_SUFFIX = "_Full"      # <NAME>_Datasheet_Full.pdf / .docx: page 1 + the additional pages


def build_pdf(r, cfg, out_dir, page_number=False, suffix="", full=False):
    """Write HTML + PDF. Auto-reduces density (down to cfg min_density) if the page overflows.
    full: page 1 and the additional pages (written as <NAME>_Datasheet_Full.*)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / f"{safe_name(r)}_{FILE_WORD}{suffix}"
    for ext in (".pdf", ".html"):           # files from before the rename (X_Catalogue…): replaced by this build
        (out_dir / f"{safe_name(r)}_{OLD_FILE_WORD}{suffix}{ext}").unlink(missing_ok=True)
    html_path = base.with_suffix(".html")
    html_path.write_text(render_html(r, cfg, page_number=page_number, full=full), encoding="utf-8")
    pdf_path = base.with_suffix(".pdf")
    res = subprocess.run([sys.executable, "-m", "core.pdf_worker", str(html_path), str(pdf_path),
                          str(r.get("density") or 1.0), str(cfg.get("min_density", 0.86))],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip()[-1500:] or "PDF rendering failed")
    info = json.loads(res.stdout.strip().splitlines()[-1])
    info.update(html=str(html_path), pdf=str(pdf_path))
    return info


MASTER_SUBDIR = "master"     # before 2026-12-29: out_dir/master/ held a copy with the page number


def full_paths(out_dir, r) -> dict:
    """Where the all-pages version of this datasheet goes: {"pdf", "html"}."""
    base = Path(out_dir) / f"{safe_name(r)}_{FILE_WORD}{FULL_SUFFIX}"
    return {"pdf": base.with_suffix(".pdf"), "html": base.with_suffix(".html")}


def build_catalogue(r, cfg, out_dir, master=True):
    """Approve & build: the product's own PDF (+ the HTML it was printed from), without a page number. Catalogues
    number their pages when they are built, from that HTML (core.catalogue_pages). Returns the PDF's info.
    With additional pages, the all-pages version is built too (<NAME>_Datasheet_Full.pdf, "full_pdf" in the info,
    "pages" its page count); without them, an old all-pages version is removed.
    master: no longer used (kept for callers)."""
    import shutil
    shutil.rmtree(Path(out_dir) / MASTER_SUBDIR, ignore_errors=True)   # the old numbered copy: no longer used
    if not extra_pages.has_extra(r):
        info = build_pdf(r, cfg, out_dir)
        for f in full_paths(out_dir, r).values():       # it had additional pages before: not any more
            f.unlink(missing_ok=True)
        info.update(master_pdf=None, full_pdf=None, full_html=None, pages=1)
        return info
    # printed once, all pages; the single-page PDF is its first page, so page 1 is the same in both versions
    full = build_pdf(r, cfg, out_dir, suffix=FULL_SUFFIX, full=True)
    single = Path(out_dir) / f"{safe_name(r)}_{FILE_WORD}"
    single.with_suffix(".html").write_text(render_html(r, cfg), encoding="utf-8")   # what catalogues re-print
    first_page(full["pdf"], single.with_suffix(".pdf"))
    for ext in (".pdf", ".html"):
        (Path(out_dir) / f"{safe_name(r)}_{OLD_FILE_WORD}{ext}").unlink(missing_ok=True)
    return {**full, "pdf": str(single.with_suffix(".pdf")), "html": str(single.with_suffix(".html")),
            "full_pdf": full["pdf"], "full_html": full["html"], "pages": extra_pages.page_count(r), "master_pdf": None}


def first_page(src, dest):
    """Write page 1 of the PDF src to dest."""
    import pymupdf as fitz
    with fitz.open(src) as d, fitz.open() as out:
        out.insert_pdf(d, from_page=0, to_page=0)
        tmp = Path(str(dest) + ".tmp")
        out.save(tmp, garbage=3, deflate=True)
    tmp.replace(dest)
