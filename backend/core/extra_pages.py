"""Additional pages: what comes after the one-page datasheet (page 1 stays exactly as it was).

The record holds sections, shown in order after page 1:

    "extra_sections": [{"id": "s1", "kind": "pictures", "title": "Spatial Measurement",
                        "items": [{"image": "<path>", "caption": "Top View", "size": "full" | "half"}, ...]}]

Only "pictures" sections exist for now; other kinds can be added later (each kind lays itself out in blocks).

Nobody arranges pages by hand. paginate() places the sections onto A4 pages the way the tables arrange themselves on
page 1: in order, a new page when one is full. A picture is never cut across pages: one that nearly fits is made a
little smaller, otherwise it moves to the next page (its section's heading is repeated there, "(continued)"). A
heading is never left alone at the bottom of a page. Two half-width pictures in a row sit side by side.

The layout is worked out here, from each picture's size, not by the browser, so the preview, the PDF and the Word file
have the same pages and the number of pages is known before anything is printed (page numbers, catalogue index).
All sizes are CSS pixels of the A4 page in templates/catalogue.html.j2 (794 x 1123)."""
from functools import lru_cache
from pathlib import Path

# the body of an additional page: below the header bar, above the footer (see the template's .xbody)
BODY_W = 754            # 794 - 2 x 20 page padding
BODY_TOP = 80           # 16 padding + 46 header bar + 18 gap
BODY_BOTTOM = 1025      # 1123 - 84 footer - 14 gap
BODY_H = BODY_BOTTOM - BODY_TOP
HEAD_H = 30             # a section heading (as page 1's: 14px capitals, navy rule underneath)
SEC_GAP = 18            # space above a section that doesn't start the page
ROW_GAP = 14            # space between rows of pictures
FRAME = 18              # a picture's frame: 8px padding + 1px border, each side
CAP_H = 20              # the caption under a picture (one line)
HALF_GAP = 16           # between two half-width pictures
SHRINK_TO = 0.7         # a picture is made at most this much smaller to stay on the page
MIN_IMG_H = 120         # ... and never smaller than this

FULL_W = BODY_W - FRAME
HALF_W = (BODY_W - HALF_GAP) // 2 - FRAME
MAX_IMG_H = BODY_H - HEAD_H - FRAME - CAP_H      # a single picture always fits an empty page under its heading

KINDS = ("pictures",)


@lru_cache(maxsize=64)
def _prepared(path: str, mtime: float):
    """The picture as the page shows it (white border trimmed, as the product photo), and its size."""
    import io
    from PIL import Image
    from .sources import prepared_image
    data = prepared_image(path, "WEBP")
    with Image.open(io.BytesIO(data)) as im:
        return data, im.size


def prepared(path: str):
    """(webp bytes, (width, height)) of the trimmed picture, or None when the file is missing or isn't a picture."""
    try:
        p = Path(path)
        return _prepared(str(p), p.stat().st_mtime)
    except Exception:          # noqa: BLE001  a missing / broken file: the picture is left out
        return None


def image_size(path: str):
    got = prepared(path)
    return got[1] if got else None


def sections(r: dict) -> list:
    """The sections that have something to show (pictures whose files exist), in order."""
    out = []
    for s in r.get("extra_sections") or []:
        if not isinstance(s, dict) or s.get("kind", "pictures") not in KINDS:
            continue
        items = [it for it in s.get("items") or [] if it.get("image") and image_size(it["image"])]
        if items:
            out.append({**s, "items": items})
    return out


def has_extra(r: dict) -> bool:
    return bool(sections(r))


def _fit(path: str, box_w: int) -> tuple[int, int]:
    """The picture's size in its slot: as wide as the slot, at most MAX_IMG_H tall, never stretched."""
    w, h = image_size(path)
    dw, dh = box_w, box_w * h / w
    if dh > MAX_IMG_H:
        dw, dh = MAX_IMG_H * w / h, MAX_IMG_H
    return round(dw), round(dh)


def _rows(items: list) -> list:
    """Pictures in rows: a full-width one alone, two half-width ones side by side."""
    rows, pending = [], None
    for it in items:
        if it.get("size") == "half":
            if pending:
                rows.append([pending, it]); pending = None
            else:
                pending = it
        else:
            if pending:
                rows.append([pending]); pending = None
            rows.append([it])
    if pending:
        rows.append([pending])
    return rows


def _row_block(row: list) -> dict:
    half = len(row) == 2 or row[0].get("size") == "half"
    cells = []
    for it in row:
        w, h = _fit(it["image"], HALF_W if half else FULL_W)
        cells.append({"image": it["image"], "caption": (it.get("caption") or "").strip(), "w": w, "h": h,
                      "half": half})
    return {"type": "row", "cells": cells}


def _row_h(block: dict) -> int:
    return max(c["h"] for c in block["cells"]) + FRAME + CAP_H


def _shrunk(block: dict, room: int):
    """The row made smaller to fit `room`, or None when that would shrink it too much."""
    img_h = max(c["h"] for c in block["cells"])
    target = room - FRAME - CAP_H
    if target >= img_h:
        return block
    if target < max(MIN_IMG_H, img_h * SHRINK_TO):
        return None
    f = target / img_h
    return {**block, "cells": [{**c, "w": int(c["w"] * f), "h": int(c["h"] * f)} for c in block["cells"]]}


def paginate(r: dict) -> list:
    """The additional pages: [[block, ...], ...], a block being {"type": "heading", "text"} or
    {"type": "row", "cells": [{"image", "caption", "w", "h", "half"}]}. [] when there is nothing to add."""
    pages, page, used = [], [], 0

    def new_page():
        nonlocal page, used
        if page:
            pages.append(page)
        page, used = [], 0

    for s in sections(r):
        title = (s.get("title") or "").strip()
        rows = [_row_block(x) for x in _rows(s["items"])]
        first = True
        for block in rows:
            need_head = bool(title) and (first or not page)      # a section's heading, or "(continued)" on a new page
            gap = 0 if not page else (SEC_GAP if first else ROW_GAP)
            room = BODY_H - used - gap - (HEAD_H if need_head else 0)
            fitted = _shrunk(block, room) if room > 0 else None
            if fitted is None:                   # doesn't fit here (with its heading): next page
                if page:
                    new_page()
                need_head, gap = bool(title), 0
                fitted = _shrunk(block, BODY_H - (HEAD_H if need_head else 0)) or block
            if need_head:
                page.append({"type": "heading", "text": title if first else f"{title} (continued)", "gap": gap})
                gap = 0
            page.append({**fitted, "gap": gap})
            used = _used(page)
            first = False
    new_page()
    return pages


def _used(page: list) -> int:
    """Height taken by the blocks on a page (the same sums the template's CSS produces)."""
    h = 0
    for b in page:
        h += b.get("gap", 0) + (HEAD_H if b["type"] == "heading" else _row_h(b))
    return h


def page_count(r: dict) -> int:
    """1 + the additional pages."""
    return 1 + len(paginate(r))
