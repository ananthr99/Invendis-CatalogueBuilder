"""Additional pages: what comes after the one-page datasheet (page 1 stays exactly as it was).

The record holds sections, shown in order after page 1:

    "extra_sections": [{"id": "s1", "kind": "pictures", "title": "Spatial Measurement",
                        "items": [{"image": "<path>", "caption": "Top View", "size": "full" | "half",
                                   "dim_w": "123.2 mm", "dim_h": "120.6 mm"}, ...]}]

dim_w / dim_h (optional): a dimension line with arrows under the picture (its width) / on its right (its height),
labelled with the text given, as on a technical drawing. Empty: no line.

Only "pictures" sections exist for now; other kinds can be added later (each kind lays itself out in blocks).

Nobody arranges pages by hand. paginate() places the sections onto A4 pages the way the tables arrange themselves on
page 1: in order, a new page when one is full. A picture is never cut across pages: one that nearly fits is made a
little smaller, otherwise it moves to the next page (its section's heading is repeated there, "(continued)"). A
heading is never left alone at the bottom of a page. Two half-width pictures in a row sit side by side.
A section with a single half-width picture doesn't leave the other half of its row empty: it sits beside the next
section that also has a single half-width picture, each with its heading (e.g. "Top View | Front View", then
"Side View" with its two pictures); the other sections keep their order.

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
DIM_H = 24              # a width dimension under a picture: the line, then its label
DIM_W = 26              # a height dimension on a picture's right: the line, then its label (turned sideways)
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


def _dims(it: dict) -> tuple[str, str]:
    return (it.get("dim_w") or "").strip(), (it.get("dim_h") or "").strip()


def _fit(path: str, box_w: int, dim_w: str = "", dim_h: str = "") -> tuple[int, int]:
    """The picture's size in its slot: as wide as the slot (less a height dimension on its right), at most MAX_IMG_H
    tall (less a width dimension under it), never stretched."""
    w, h = image_size(path)
    box_w -= DIM_W if dim_h else 0
    max_h = MAX_IMG_H - (DIM_H if dim_w else 0)
    dw, dh = box_w, box_w * h / w
    if dh > max_h:
        dw, dh = max_h * w / h, max_h
    return round(dw), round(dh)


def _inner(cells: list) -> int:
    """The tallest picture of a row with its width dimension: the height inside the frames."""
    return max(c["h"] + (DIM_H if c["dim_w"] else 0) for c in cells)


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
        dw, dh = _dims(it)
        w, h = _fit(it["image"], HALF_W if half else FULL_W, dw, dh)
        cells.append({"image": it["image"], "caption": (it.get("caption") or "").strip(), "w": w, "h": h,
                      "half": half, "dim_w": dw, "dim_h": dh})
    return {"type": "row", "cells": cells, "inner": _inner(cells)}


def _head(block: dict) -> int:
    """A pair of small sections has its two headings inside the row."""
    return HEAD_H if block["type"] == "pair" and any(block.get("titles") or []) else 0


def _row_h(block: dict) -> int:
    return _head(block) + block["inner"] + FRAME + CAP_H


def _small(s: dict) -> bool:
    """A section with a single half-width picture: it can share its row with another one."""
    return len(s["items"]) == 1 and s["items"][0].get("size") == "half"


def _units(secs: list) -> list:
    """The sections in order, a small section paired with the next small one (pulled up beside it):
    [("section", s) | ("pair", s1, s2)]."""
    out, used = [], set()
    for i, s in enumerate(secs):
        if i in used:
            continue
        if _small(s):
            j = next((k for k in range(i + 1, len(secs)) if k not in used and _small(secs[k])), None)
            if j is not None:
                used.add(j)
                out.append(("pair", s, secs[j]))
                continue
        out.append(("section", s))
    return out


def _shrunk(block: dict, room: int):
    """The row made smaller to fit `room`, or None when that would shrink it too much."""
    img_h = max(c["h"] for c in block["cells"])
    # room for the pictures, less a width dimension and the headings of a pair
    target = room - FRAME - CAP_H - (block["inner"] - img_h) - _head(block)
    if target >= img_h:
        return block
    if target < max(MIN_IMG_H, img_h * SHRINK_TO):
        return None
    f = target / img_h
    cells = [{**c, "w": int(c["w"] * f), "h": int(c["h"] * f)} for c in block["cells"]]
    return {**block, "cells": cells, "inner": _inner(cells)}


def paginate(r: dict) -> list:
    """The additional pages: [[block, ...], ...], a block being {"type": "heading", "text"},
    {"type": "row", "cells": [{"image", "caption", "w", "h", "half", "dim_w", "dim_h"}], "inner"} or
    {"type": "pair", "titles": [two headings], "cells": [two half-width pictures], "inner"}: two small sections side by
    side. [] when there is nothing to add."""
    pages, page, used = [], [], 0

    def new_page():
        nonlocal page, used
        if page:
            pages.append(page)
        page, used = [], 0

    for unit in _units(sections(r)):
        if unit[0] == "pair":                    # two small sections side by side, their headings in the row
            block = {**_row_block([unit[1]["items"][0], unit[2]["items"][0]]), "type": "pair",
                     "titles": [(unit[1].get("title") or "").strip(), (unit[2].get("title") or "").strip()]}
            gap = SEC_GAP if page else 0
            fitted = _shrunk(block, BODY_H - used - gap) if BODY_H - used - gap > 0 else None
            if fitted is None:
                if page:
                    new_page()
                gap, fitted = 0, _shrunk(block, BODY_H) or block
            page.append({**fitted, "gap": gap})
            used = _used(page)
            continue
        s = unit[1]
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
