"""Run as a subprocess: python -m core.pdf_batch_worker jobs.json
Prints many datasheet HTML files to PDF in one browser session (the catalogue's numbered pages, see
core.catalogue_pages). jobs.json = {"min_density": 0.86, "items": [{"i", "html", "pdf", "density"}]}.
Writes one JSON line per item as it finishes: {"i", "ok", "error"?}."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main(spec):
    jobs = json.loads(Path(spec).read_text(encoding="utf-8"))
    minimum = float(jobs.get("min_density", 0.86))
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for it in jobs["items"]:
            page = browser.new_page(viewport={"width": 794, "height": 1123})
            try:
                page.goto(Path(it["html"]).resolve().as_uri())
                page.evaluate("document.fonts.ready")
                page.evaluate(f"fitPage({float(it.get('density') or 1.0)}, {minimum})")
                page.emulate_media(media="print")
                page.pdf(path=it["pdf"], format="A4", print_background=True,
                         margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, prefer_css_page_size=True)
                print(json.dumps({"i": it["i"], "ok": True}), flush=True)
            except Exception as e:  # reported per page; that datasheet goes in without a page number
                print(json.dumps({"i": it["i"], "ok": False, "error": str(e)[:300]}), flush=True)
            finally:
                page.close()
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1])
