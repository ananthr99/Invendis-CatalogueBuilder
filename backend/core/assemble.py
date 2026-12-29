"""Master Catalogue Assembly
==============================================
Builds a single merged PDF (the Master Catalogue and custom catalogues):
  Page 1   — Branded cover page
  Page 2+  — Category-wise index with clickable hyperlinks (more pages when it doesn't fit on one)
  then     — The datasheets in the catalogue's order, each printed with the page number it lands on
             (a product's own PDF has none; see core.catalogue_pages).
"""

from __future__ import annotations

import io
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Optional imports — graceful failure message if library missing
# ---------------------------------------------------------------------------
try:
    import pymupdf                          # PDF reading + merging
    from pymupdf import Document as FitzDoc
except ImportError:
    pymupdf = None  # type: ignore

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas as rl_canvas
except ImportError:
    rl_canvas = None  # type: ignore

try:
    import numpy as np
    from PIL import Image as PILImage
except ImportError:
    PILImage = None  # type: ignore
    np = None  # type: ignore

# ---------------------------------------------------------------------------
# Brand constants
# ---------------------------------------------------------------------------
RED   = colors.HexColor("#FF0101") if rl_canvas else None
BLUE  = colors.HexColor("#05059B") if rl_canvas else None
WHITE = colors.white if rl_canvas else None
GREY  = colors.HexColor("#F0F2F5") if rl_canvas else None
DGREY = colors.HexColor("#B0B4BE") if rl_canvas else None

# Cover page colours. Lighter than the original navy (#05059B / #030354), which management found too dark.
# White text on each stays well above 4.5:1 contrast; red is used only for stripes and underlines on the cover,
# because red text on these blues is hard to read.
COVER_BG     = colors.HexColor("#2140C4") if rl_canvas else None   # main background   (white text 8.1:1)
COVER_PANEL  = colors.HexColor("#2C4FD6") if rl_canvas else None   # diagonal panel    (white text 6.6:1)
COVER_FOOTER = colors.HexColor("#1A38A8") if rl_canvas else None   # contact band      (white text 9.7:1)
COVER_LABEL  = colors.HexColor("#C9D6FF") if rl_canvas else None   # small labels      (6.7:1 on the band)

W, H = A4 if rl_canvas else (595.28, 841.89)  # 595.28 x 841.89 pt

# Temp files for pre-processed logos (file paths required by ReportLab drawImage)
_TMP_DIR = tempfile.gettempdir()
_INV_LOGO_TMP = os.path.join(_TMP_DIR, "inv_catalogue_tmp.png")
_SIL_LOGO_TMP = os.path.join(_TMP_DIR, "sil_catalogue_tmp.png")

# ---------------------------------------------------------------------------
# Helper: clean logo (remove dark background → transparent) and save to disk
# ---------------------------------------------------------------------------
def _prepare_logo(src_path: str, dst_path: str, threshold: int = 60) -> bool:
    """Clean near-black pixels (make transparent) and save to *dst_path*.

    Returns True if the file was written successfully.
    """
    if PILImage is None or np is None:
        # No PIL — just copy the file as-is
        try:
            import shutil
            shutil.copy2(src_path, dst_path)
            return True
        except Exception:
            return False
    try:
        img = PILImage.open(src_path).convert("RGBA")
        data = np.array(img)
        r, g, b, a = data[:, :, 0], data[:, :, 1], data[:, :, 2], data[:, :, 3]
        mask = (r < threshold) & (g < threshold) & (b < threshold)
        data[mask, 3] = 0
        result = PILImage.fromarray(data)
        result.save(dst_path)
        return True
    except Exception:
        return False


def _prepare_logos(invendis_logo: Optional[str], silbo_logo: Optional[str]) -> tuple[str | None, str | None]:
    """Prepare both logos for ReportLab use. Returns (inv_path, sil_path)."""
    inv_path = None
    sil_path = None

    if invendis_logo and os.path.exists(invendis_logo):
        if _prepare_logo(invendis_logo, _INV_LOGO_TMP, threshold=60):
            inv_path = _INV_LOGO_TMP

    if silbo_logo and os.path.exists(silbo_logo):
        if _prepare_logo(silbo_logo, _SIL_LOGO_TMP, threshold=60):
            sil_path = _SIL_LOGO_TMP

    return inv_path, sil_path


def _fit_text(c, text, font, size, x, y, max_w=None):
    """drawString, the font made smaller (down to 40%) so the text stays within the page."""
    max_w = max_w or (W - x - 14 * mm)
    s = size
    while s > size * 0.4 and c.stringWidth(text, font, s) > max_w:
        s -= 0.5
    c.setFont(font, s)
    c.drawString(x, y, text)


# ---------------------------------------------------------------------------
# 3. Cover page — professional branded design
# ---------------------------------------------------------------------------
def build_cover_pdf(out_path: str,
                    invendis_logo: Optional[str] = None,
                    silbo_logo: Optional[str] = None,
                    settings: Optional[dict] = None) -> str:
    """Generate the cover page PDF and return *out_path*.

    *settings* keys (all optional, fall back to defaults):
        year, title_top, title_main, tagline, eyebrow,
        company, address, email, phone, website, footer_tag
    """
    if rl_canvas is None:
        raise RuntimeError("reportlab is not installed — run: pip install reportlab")

    s = settings or {}
    year       = s.get("year",       "2026")
    title_top  = s.get("title_top",  "PRODUCT")
    title_main = s.get("title_main", "CATALOGUE")
    tagline    = s.get("tagline",    "Industrial Networking  ·  Edge Computing  ·  Smart Metering")
    eyebrow    = s.get("eyebrow",    "INVENDIS TECHNOLOGIES")
    company    = s.get("company",    "Invendis Technologies India Pvt. Ltd.")
    address    = s.get("address",    "No. 10, Marenahalli, Vijayanagar\nBangalore – 560 040, India")
    email      = s.get("email",      "sales@invendis.com")
    phone      = s.get("phone",      "+91 6361509463")
    website    = s.get("website",    "www.invendis.com")
    footer_tag = s.get("footer_tag", f"Invent, Discover.   |   {website}   |   {email}")

    inv_logo, sil_logo = _prepare_logos(invendis_logo, silbo_logo)
    c = rl_canvas.Canvas(out_path, pagesize=A4)

    # ── 1. Full-bleed blue background ────────────────────────────────────────
    c.setFillColor(COVER_BG)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    # ── 2. White header band (top, 28 mm) ────────────────────────────────────
    HEADER_H = 28 * mm
    c.setFillColor(WHITE)
    c.rect(0, H - HEADER_H, W, HEADER_H, fill=1, stroke=0)

    if inv_logo:
        try:
            logo_w = 44 * mm
            logo_h = 14 * mm
            c.drawImage(inv_logo,
                        10 * mm,
                        H - HEADER_H + (HEADER_H - logo_h) / 2,
                        width=logo_w, height=logo_h,
                        preserveAspectRatio=True, mask="auto")
        except Exception:
            pass

    c.setFillColor(BLUE)
    c.setFont("Helvetica", 8)
    label_text = f"PRODUCT CATALOGUE  {year}"
    c.drawRightString(W - 10 * mm,
                      H - HEADER_H + (HEADER_H / 2) + 2 * mm,
                      label_text)
    label_w = c.stringWidth(label_text, "Helvetica", 8)
    c.setFillColor(RED)
    c.rect(W - 10 * mm - label_w - 7 * mm,
           H - HEADER_H + (HEADER_H / 2) - 0.5 * mm,
           5 * mm, 1.2 * mm, fill=1, stroke=0)

    # ── 3. Red accent stripe below header (3 mm) ─────────────────────────────
    STRIPE_Y = H - HEADER_H - 3 * mm
    c.setFillColor(RED)
    c.rect(0, STRIPE_Y, W, 3 * mm, fill=1, stroke=0)

    # ── 4. Geometric accent — diagonal panel on right ────────────────────────
    c.saveState()
    c.setFillColor(COVER_PANEL)
    p2 = c.beginPath()
    p2.moveTo(W * 0.42, STRIPE_Y)
    p2.lineTo(W,        STRIPE_Y)
    p2.lineTo(W,        STRIPE_Y - H * 0.68)
    p2.lineTo(W * 0.55, STRIPE_Y - H * 0.68)
    p2.close()
    c.drawPath(p2, fill=1, stroke=0)
    c.restoreState()

    c.saveState()
    c.setStrokeColor(colors.Color(1, 1, 1, alpha=0.10))
    c.setLineWidth(0.6)
    for i in range(0, 18):
        y = STRIPE_Y - 15 * mm - i * 18 * mm
        x_start = W * 0.50 + i * 2 * mm
        c.line(x_start, y, W - 10 * mm, y)
        if i % 3 == 0 and i > 0:
            c.line(x_start, y, x_start, y + 18 * mm)
    c.restoreState()

    # ── 5. Main text block ───────────────────────────────────────────────────
    BODY_BOT = 68 * mm
    text_centre_y = BODY_BOT + (STRIPE_Y - BODY_BOT) * 0.56

    c.setFillColor(WHITE)
    _fit_text(c, eyebrow, "Helvetica-Bold", 9.5, 14 * mm, text_centre_y + 42 * mm)
    c.setStrokeColor(RED)
    c.setLineWidth(1.0)
    c.line(14 * mm, text_centre_y + 40 * mm, 65 * mm, text_centre_y + 40 * mm)

    c.setFillColor(WHITE)
    _fit_text(c, title_top, "Helvetica", 32, 14 * mm, text_centre_y + 24 * mm)
    _fit_text(c, title_main, "Helvetica-Bold", 54, 14 * mm, text_centre_y - 4 * mm)

    c.setStrokeColor(RED)
    c.setLineWidth(3.5)
    c.line(14 * mm, text_centre_y - 8 * mm, W * 0.68, text_centre_y - 8 * mm)

    c.setFillColor(WHITE)
    c.setFont("Helvetica", 18)
    c.drawString(14 * mm, text_centre_y - 18 * mm, year)

    c.setFillColor(WHITE)
    _fit_text(c, tagline, "Helvetica", 10.5, 14 * mm, text_centre_y - 27 * mm)

    # ── 6. Silbo logo ────────────────────────────────────────────────────────
    if sil_logo:
        try:
            sil_w = 62 * mm
            sil_h = 18 * mm
            c.drawImage(sil_logo,
                        W - sil_w - 12 * mm,
                        BODY_BOT + 28 * mm,
                        width=sil_w, height=sil_h,
                        preserveAspectRatio=True, mask="auto")
            c.setFillColor(COVER_LABEL)
            c.setFont("Helvetica", 7)
            c.drawRightString(W - 12 * mm, BODY_BOT + 25 * mm, "Networking Products by SILBO")
        except Exception:
            pass

    # ── 7. Contact footer band ───────────────────────────────────────────────
    FOOTER_H = 60 * mm
    c.setFillColor(COVER_FOOTER)
    c.rect(0, 0, W, FOOTER_H, fill=1, stroke=0)
    c.setFillColor(RED)
    c.rect(0, FOOTER_H - 1.5 * mm, W, 1.5 * mm, fill=1, stroke=0)

    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(14 * mm, FOOTER_H - 12 * mm, company)

    c.setStrokeColor(colors.Color(1, 1, 1, alpha=0.30))
    c.setLineWidth(0.5)
    c.line(14 * mm, FOOTER_H - 15 * mm, W - 14 * mm, FOOTER_H - 15 * mm)

    items = [
        ("ADDRESS", address),
        ("EMAIL",   email),
        ("PHONE",   phone),
        ("WEBSITE", website),
    ]
    block_w = (W - 28 * mm) / 4
    for i, (lbl, val) in enumerate(items):
        bx = 14 * mm + i * block_w
        c.setFillColor(COVER_LABEL)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawString(bx, FOOTER_H - 23 * mm, lbl)
        c.setFillColor(WHITE)
        c.setFont("Helvetica", 8.5)
        for j, ln in enumerate(val.split("\n")):
            c.drawString(bx, FOOTER_H - 30 * mm - j * 9, ln)

    c.setFillColor(RED)
    c.rect(0, 0, W, 7 * mm, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 7)
    c.drawCentredString(W / 2, 2.3 * mm, footer_tag)

    c.showPage()
    c.save()
    return out_path


# ---------------------------------------------------------------------------
# 4. Index pages — category-wise TOC with clickable hyperlinks
# ---------------------------------------------------------------------------
IDX_HEADER_H = 22 * mm if rl_canvas else 0
IDX_COLS, IDX_MARGIN, IDX_COL_GAP = 2, 10 * mm, 6 * mm
IDX_ROW_H, IDX_CAT_H, IDX_GAP, IDX_BOTTOM = 6.0 * mm, 7.5 * mm, 3.5 * mm, 14 * mm


def _index_layout(groups):
    """groups: [(category, [(page_no, name), ...]), ...]. Places the category bars and rows in two columns per page,
    continuing onto further index pages (a category that doesn't fit carries on under a "(cont.)" bar).
    Returns a list of ops {"kind": "cat"|"row", "page", "col", "y", ...}; the layout doesn't depend on the page
    numbers, so the number of index pages is known before the datasheets are numbered."""
    title_y = H - IDX_HEADER_H - 14 * mm
    start_y = title_y - 7 * mm
    ops, page, col, y = [], 0, 0, start_y

    def next_col():
        nonlocal page, col, y
        col += 1
        if col >= IDX_COLS:
            page, col = page + 1, 0
        y = start_y

    for cat, rows in groups:
        # the bar plus at least one row (and the whole category if it fits in an empty column) on this column
        need = IDX_CAT_H + min(len(rows), 1) * IDX_ROW_H
        whole = IDX_CAT_H + len(rows) * IDX_ROW_H
        if y - need < IDX_BOTTOM:
            next_col()                  # not even the bar and one row fit
        elif y - whole < IDX_BOTTOM and y < start_y and whole <= start_y - IDX_BOTTOM:
            next_col()                  # keep a category together when it fits in a fresh column
        y -= IDX_CAT_H
        ops.append({"kind": "cat", "page": page, "col": col, "y": y, "cat": cat, "count": len(rows), "cont": False})
        for i, (pg, name) in enumerate(rows):
            if y - IDX_ROW_H < IDX_BOTTOM:
                next_col()
                y -= IDX_CAT_H
                ops.append({"kind": "cat", "page": page, "col": col, "y": y, "cat": cat, "count": len(rows), "cont": True})
            y -= IDX_ROW_H
            ops.append({"kind": "row", "page": page, "col": col, "y": y, "i": i, "name": name, "pg": pg})
        y -= IDX_GAP
    return ops


def index_page_count(groups) -> int:
    ops = _index_layout(groups)
    return (max(o["page"] for o in ops) + 1) if ops else 1


def build_index_pdf(out_path: str, groups, invendis_logo: Optional[str] = None,
                    settings: Optional[dict] = None, footer_label: str = "") -> tuple[str, list, int]:
    """The index pages. groups: [(category, [(page_no, name), ...])] in the order they appear; page_no is the
    catalogue page (1 = cover) printed as "p.NN" and linked to.
    Returns (out_path, link_specs, page_count); link_specs: {"index_page": 0-based page of the index,
    "rect": (x0, y0, x1, y1) in PDF points from the bottom, "target_page": 0-based page of the catalogue}."""
    if rl_canvas is None:
        raise RuntimeError("reportlab is not installed — run: pip install reportlab")

    s = settings or {}
    index_title = s.get("index_title") or "Product Index"
    footer_label = footer_label or f"PRODUCT CATALOGUE {s.get('year', '')}".strip()

    inv_logo = None
    if invendis_logo and os.path.exists(invendis_logo):
        if os.path.exists(_INV_LOGO_TMP) or _prepare_logo(invendis_logo, _INV_LOGO_TMP, threshold=60):
            inv_logo = _INV_LOGO_TMP

    ops = _index_layout(groups)
    n_pages = (max(o["page"] for o in ops) + 1) if ops else 1
    n_products = sum(len(r) for _, r in groups)
    n_cats = len({cat for cat, _ in groups})
    col_w = (W - 2 * IDX_MARGIN - IDX_COL_GAP) / 2
    left_x = [IDX_MARGIN, IDX_MARGIN + col_w + IDX_COL_GAP]
    title_y = H - IDX_HEADER_H - 14 * mm

    c = rl_canvas.Canvas(out_path, pagesize=A4)
    links: list[dict] = []

    def header(page):
        c.setFillColor(WHITE)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        if inv_logo:
            try:
                c.drawImage(inv_logo, 10 * mm, H - IDX_HEADER_H + (IDX_HEADER_H - 11 * mm) / 2,
                            width=36 * mm, height=11 * mm, preserveAspectRatio=True, mask="auto")
            except Exception:
                c.setFillColor(BLUE)
                c.setFont("Helvetica-Bold", 11)
                c.drawString(10 * mm, H - IDX_HEADER_H + IDX_HEADER_H / 2 - 4, "Invendis Technologies")
        c.setFillColor(DGREY)
        c.setFont("Helvetica", 8)
        c.drawRightString(W - 10 * mm, H - IDX_HEADER_H + IDX_HEADER_H / 2 - 3, "www.invendis.com")
        c.setFillColor(RED)
        c.rect(0, H - IDX_HEADER_H - 2.5 * mm, W, 2.5 * mm, fill=1, stroke=0)
        c.setFillColor(BLUE)
        c.setFont("Helvetica-Bold", 22)
        c.drawString(10 * mm, title_y, index_title + (" (continued)" if page else ""))
        c.setFillColor(DGREY)
        c.setFont("Helvetica", 8.5)
        right = f"{n_products} product{'s' if n_products != 1 else ''} across {n_cats} categor{'ies' if n_cats != 1 else 'y'}"
        if n_pages > 1:
            right += f"  ·  index page {page + 1} of {n_pages}"
        c.drawRightString(W - 10 * mm, title_y + 1 * mm, right)
        c.setStrokeColor(RED)
        c.setLineWidth(2.0)
        c.line(10 * mm, title_y - 2.5 * mm, W - 10 * mm, title_y - 2.5 * mm)
        c.setStrokeColor(GREY)
        c.setLineWidth(0.5)
        c.line(10 * mm, title_y - 3 * mm, W - 10 * mm, title_y - 3 * mm)

    def footer():
        c.setFillColor(BLUE)
        c.rect(0, 0, W, 10 * mm, fill=1, stroke=0)
        c.setFillColor(RED)
        c.rect(0, 10 * mm - 1.5 * mm, W, 1.5 * mm, fill=1, stroke=0)
        c.setFillColor(WHITE)
        c.setFont("Helvetica", 7)
        c.drawString(10 * mm, 3.5 * mm, "Invendis Technologies India Pvt. Ltd.  |  www.invendis.com")
        c.setFont("Helvetica-Bold", 7)
        c.drawRightString(W - 10 * mm, 3.5 * mm, footer_label.upper())

    for page in range(n_pages):
        header(page)
        for o in (o for o in ops if o["page"] == page):
            x, y = left_x[o["col"]], o["y"]
            if o["kind"] == "cat":
                c.setFillColor(BLUE)
                c.rect(x, y, col_w, IDX_CAT_H, fill=1, stroke=0)
                c.setFillColor(RED)
                c.rect(x, y, 3 * mm, IDX_CAT_H, fill=1, stroke=0)
                c.setFillColor(WHITE)
                c.setFont("Helvetica-Bold", 8.5)
                label = o["cat"].upper() + (" (CONT.)" if o["cont"] else "")
                while c.stringWidth(label, "Helvetica-Bold", 8.5) > col_w - 20 * mm and len(label) > 4:
                    label = label[:-2]
                c.drawString(x + 5 * mm, y + 2.3 * mm, label)
                count = str(o["count"])
                pill_w = c.stringWidth(count, "Helvetica-Bold", 7) + 4 * mm
                c.setFillColor(RED)
                c.roundRect(x + col_w - pill_w - 2 * mm, y + 1.2 * mm, pill_w, 5 * mm, 1.5 * mm, fill=1, stroke=0)
                c.setFillColor(WHITE)
                c.setFont("Helvetica-Bold", 7)
                c.drawCentredString(x + col_w - pill_w / 2 - 2 * mm, y + 2.4 * mm, count)
                continue
            if o["i"] % 2 == 0:
                c.setFillColor(colors.HexColor("#F5F6FA"))
                c.rect(x, y, col_w, IDX_ROW_H, fill=1, stroke=0)
            c.setStrokeColor(colors.HexColor("#E8EAF0"))
            c.setLineWidth(0.3)
            c.line(x, y, x + col_w, y)
            c.setFillColor(BLUE)
            c.setFont("Helvetica", 8)
            name = o["name"]
            while c.stringWidth(name, "Helvetica", 8) > col_w - 18 * mm and len(name) > 4:
                name = name[:-2]
            c.drawString(x + 4 * mm, y + 1.8 * mm, name)
            pg_label = f"p.{o['pg']:02d}"
            badge_w = c.stringWidth(pg_label, "Helvetica-Bold", 7.5) + 3.5 * mm
            c.setFillColor(colors.HexColor("#ECEFFE"))
            c.roundRect(x + col_w - badge_w - 1.5 * mm, y + 0.8 * mm, badge_w, 4.4 * mm, 1.2 * mm, fill=1, stroke=0)
            c.setFillColor(RED)
            c.setFont("Helvetica-Bold", 7.5)
            c.drawCentredString(x + col_w - badge_w / 2 - 1.5 * mm, y + 1.8 * mm, pg_label)
            links.append({"index_page": page, "rect": (x, y, x + col_w, y + IDX_ROW_H), "target_page": o["pg"] - 1})
        footer()
        c.showPage()
    c.save()
    return out_path, links, n_pages


# ---------------------------------------------------------------------------
# 5. Merge PDFs with working GoTo hyperlinks
# ---------------------------------------------------------------------------
def merge_catalogue(cover_pdf: str, index_pdf: str, product_pdfs: list[str], out_path: str,
                    link_specs: list | None = None) -> int:
    """Merge cover + index pages + the datasheets (in order) into one file. Returns the page count."""
    if pymupdf is None:
        raise RuntimeError("pymupdf is not installed — run: pip install pymupdf")
    merged = pymupdf.open()
    with pymupdf.open(cover_pdf) as doc:
        merged.insert_pdf(doc)
    cover_pages = len(merged)
    with pymupdf.open(index_pdf) as doc:
        merged.insert_pdf(doc)
    for pdf_path in product_pdfs:
        with pymupdf.open(pdf_path) as doc:
            merged.insert_pdf(doc)
    for spec in link_specs or []:
        page = merged[cover_pages + spec["index_page"]]
        ph = page.rect.height
        x0, y0, x1, y1 = spec["rect"]
        if 0 <= spec["target_page"] < len(merged):
            page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(x0, ph - y1, x1, ph - y0),
                              "page": spec["target_page"], "to": pymupdf.Point(0, 0), "zoom": 0.0})
    n = len(merged)
    merged.save(out_path, garbage=4, deflate=True)
    merged.close()
    return n


# ---------------------------------------------------------------------------
# 6. High-level entry point: a catalogue from datasheets in a given order
# ---------------------------------------------------------------------------
def group_by_category(items: list[dict], cat_order: list[str] | None = None) -> list[tuple[str, list]]:
    """items (in catalogue order, each with "category", "name", "page") -> [(category, [(page, name)])].
    cat_order: the category order (the Master Catalogue's setting); otherwise categories appear in the order of
    their first datasheet (a custom catalogue: the order the user arranged)."""
    groups: dict[str, list] = {}
    for it in items:
        groups.setdefault(it["category"] or "Other", []).append((it["page"], it["name"]))
    names = list(groups)
    if cat_order:
        names = [c for c in cat_order if c in groups] + [c for c in names if c not in cat_order]
    return [(c, groups[c]) for c in names]


def assign_pages(items: list[dict], cat_order: list[str] | None = None) -> list[dict]:
    """Copies of items with "page": the page each datasheet starts on. The cover is page 1, then the index pages
    (as many as the index needs), then the datasheets in order (a datasheet of several pages takes several)."""
    items = [dict(it) for it in items]

    def number(first):
        pg = first
        for it in items:
            it["page"] = pg
            pg += max(1, int(it.get("pages") or 1))

    number(3)
    number(2 + index_page_count(group_by_category(items, cat_order)))
    return items


def build_catalogue_pdf(items: list[dict], out_pdf: str, settings: dict, invendis_logo: Optional[str] = None,
                        silbo_logo: Optional[str] = None, cat_order: list[str] | None = None,
                        min_density: float = 0.86, footer_label: str = "", progress_callback=None) -> dict:
    """Cover + index + datasheets, each datasheet numbered with the page it lands on.
    items: [{"id", "name", "category", "pdf", "html", "pages"}] in catalogue order (name and category as the index
    shows them). Returns {pdf, page_count, product_count, categories, warnings}."""
    from .catalogue_pages import numbered

    def progress(p, msg):
        if progress_callback:
            progress_callback(p, msg)

    if not items:
        raise ValueError("No datasheets to put in the catalogue.")
    tmp = tempfile.mkdtemp(prefix="catalogue_")
    progress(0.03, "Preparing the cover page…")
    _prepare_logos(invendis_logo, silbo_logo)
    cover_path = os.path.join(tmp, "_cover.pdf")
    build_cover_pdf(cover_path, invendis_logo, silbo_logo, settings=settings)

    items = assign_pages(items, cat_order)

    progress(0.08, "Making the index…")
    index_path = os.path.join(tmp, "_index.pdf")
    _, links, _ = build_index_pdf(index_path, group_by_category(items, cat_order), invendis_logo=invendis_logo,
                                  settings=settings, footer_label=footer_label)

    progress(0.1, f"Numbering the pages (0 of {len(items)})…")
    pdfs, warnings = numbered(items, min_density,
                              lambda d, n: progress(0.1 + 0.8 * d / n, f"Numbering the pages ({d} of {n})…"))

    progress(0.92, "Merging all pages…")
    page_count = merge_catalogue(cover_path, index_path, pdfs, out_pdf, link_specs=links)
    progress(1.0, "Done!")
    return {"pdf": out_pdf, "page_count": page_count, "product_count": len(items),
            "categories": [c for c, _ in group_by_category(items, cat_order)], "warnings": warnings}
