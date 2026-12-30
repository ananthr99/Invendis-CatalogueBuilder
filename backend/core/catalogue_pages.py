"""Datasheet pages for a catalogue (the Master Catalogue and custom catalogues).

A product's own PDF / Word file has no page number. When a catalogue is built, every datasheet in it is printed
again from its approved HTML (the file saved beside the PDF at approval: exactly what was approved), with
"| Page NN" added to the header bar for the page it lands on. A datasheet with additional pages, put in with all its
pages, is printed from its all-pages HTML: each of its pages gets its catalogue page number (its own "Page 2 of 3"
is replaced). The pages print in a few browsers side by side
(core.pdf_batch_worker), each printing many pages in one session.

Datasheets without that HTML (files made outside the app) go in as they are, without a page number.
"""
import html as _html
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from .sources import ROOT

# the header bar's category label: <div class="p">Routers</div>, or <div class="p">Routers<span>|</span>Page 06</div>
# in files from before page numbers were left off the single-product downloads, or (all pages of a datasheet with
# additional pages) <div class="p" data-cat="Routers">Routers<span>|</span>Page 2 of 3</div> (templates/catalogue.html.j2)
_P = re.compile(r'(<div class="p"[^>]*>)(.*?)(</div>)', re.S)
_PAGE = re.compile(r'\s*<span>\|</span>\s*Page\s*\d+(\s*of\s*\d+)?\s*$')
WORKERS = 4                      # browsers printing at the same time (at most half the CPU cores)
_DENSITY = re.compile(r'--d:\s*([\d.]+)\s*;')


def html_of(pdf: str | Path) -> Path | None:
    """The approved HTML saved beside a datasheet's PDF (<NAME>_Datasheet.html), if there is one."""
    h = Path(pdf).with_suffix(".html")
    return h if h.is_file() else None


@lru_cache(maxsize=512)
def _html_info(path: str, mtime: float) -> dict:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    m = _P.search(text)
    cat = _html.unescape(re.sub(r"<[^>]+>", "", _PAGE.sub("", m.group(2)))).strip() if m else ""
    d = _DENSITY.search(text)
    return {"category": cat, "density": float(d.group(1)) if d else 1.0, "numberable": bool(m)}


def html_info(path: Path | None) -> dict:
    """{category, density, numberable} read from the approved HTML ({} without one)."""
    if not path:
        return {}
    try:
        return _html_info(str(path), path.stat().st_mtime)
    except OSError:
        return {}


@lru_cache(maxsize=512)
def _pdf_info(path: str, mtime: float) -> dict:
    import pymupdf
    with pymupdf.open(path) as doc:
        lines = [ln.strip() for ln in doc[0].get_text().splitlines() if ln.strip()] if len(doc) else []
        return {"pages": len(doc), "category": lines[4] if len(lines) > 4 else ""}


def pdf_info(path: str | Path) -> dict:
    """{pages, category (read from the page: files without HTML)}."""
    try:
        return _pdf_info(str(path), Path(path).stat().st_mtime)
    except Exception:
        return {"pages": 1, "category": ""}


def with_page(text: str, page: int) -> str | None:
    """The HTML with "| Page NN" in the header bar (an existing page number replaced), counting on for each further
    page (a datasheet with additional pages: page, page + 1, ...); None if it has no header bar."""
    k = iter(range(page, page + 10000))

    def rep(m):
        return f"{m.group(1)}{_PAGE.sub('', m.group(2)).rstrip()}<span>|</span>Page {next(k):02d}{m.group(3)}"
    out, n = _P.subn(rep, text)
    return out if n else None


def numbered(items: list[dict], min_density: float, progress=None) -> tuple[list[str], list[str]]:
    """items: [{"pdf", "html" (or None), "page" (its first page in the catalogue), "name"}] in catalogue order.
    Returns (one PDF per item, warnings). Items that can't be numbered keep their approved PDF as it is."""
    tmp = Path(tempfile.mkdtemp(prefix="catpages_"))
    out = [it["pdf"] for it in items]
    warnings, jobs = [], []
    for i, it in enumerate(items):
        text = None
        if it.get("html"):
            try:
                text = with_page(Path(it["html"]).read_text(encoding="utf-8", errors="replace"), it["page"])
            except OSError:
                text = None
        if text is None:
            warnings.append(f"{it['name']}: no page number (its approved HTML is missing, so the PDF is used as it is)")
            continue
        h = tmp / f"p{i:04d}.html"
        h.write_text(text, encoding="utf-8")
        jobs.append({"i": i, "html": str(h), "pdf": str(tmp / f"p{i:04d}.pdf"),
                     "density": html_info(Path(it["html"])).get("density", 1.0)})
    if not jobs:
        return out, warnings
    # several browsers side by side (each prints every n-th page): about 2.5 s per page in one browser
    n = max(1, min(WORKERS, len(jobs), (os.cpu_count() or 2) // 2))
    procs, lines = [], queue.Queue()
    for k in range(n):
        spec = tmp / f"jobs{k}.json"
        spec.write_text(json.dumps({"min_density": min_density, "items": jobs[k::n]}), encoding="utf-8")
        errf = open(tmp / f"stderr{k}.txt", "w+", encoding="utf-8", errors="replace")  # a file: a full pipe blocks
        proc = subprocess.Popen([sys.executable, "-m", "core.pdf_batch_worker", str(spec)], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=errf, text=True)
        procs.append((proc, errf))
        threading.Thread(target=lambda pr=proc: ([lines.put(ln) for ln in pr.stdout], lines.put(None)),
                         daemon=True).start()
    done, finished, by_i = 0, 0, {j["i"]: j for j in jobs}
    while finished < n:                            # one line per printed page; None when a browser is done
        line = lines.get()
        if line is None:
            finished += 1
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        j = by_i.get(r.get("i"))
        if j is None:
            continue
        done += 1
        if r.get("ok") and Path(j["pdf"]).is_file():
            out[j["i"]] = j["pdf"]
        else:
            warnings.append(f"{items[j['i']]['name']}: no page number (printing failed: {r.get('error', '')[:120]})")
        if progress:
            progress(done, len(jobs))
    errors = []
    for proc, errf in procs:
        rc = proc.wait()
        errf.seek(0)
        if rc != 0:
            errors.append(errf.read().strip()[-800:])
        errf.close()
    if errors and done < len(jobs):
        raise RuntimeError("Printing the numbered pages failed: " + (errors[0] or "unknown error"))
    return out, warnings
