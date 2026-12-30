"""Run as a subprocess: python -m core.pdf_worker in.html out.pdf start_density min_density [single.pdf]
Kept out of the Streamlit process because Playwright's sync API conflicts with Streamlit's event loop on Windows.
single.pdf (a datasheet with additional pages): after printing every page to out.pdf, print page 1 alone, without
its "Page 1 of N", from the same laid-out page, so the single-page version's page 1 is exactly the same."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright



SINGLE_JS = """() => {
  document.querySelectorAll('.page.xpage').forEach(function (e) { e.remove(); });
  document.querySelectorAll('.bar .p[data-cat]').forEach(function (e) { e.textContent = e.dataset.cat; });
}"""


def main(html, pdf, start, minimum, single=None):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 794, "height": 1123})
        page.goto(Path(html).resolve().as_uri())
        page.evaluate("document.fonts.ready")
        fit = page.evaluate(f"fitPage({float(start)}, {float(minimum)})")
        page.emulate_media(media="print")
        opts = dict(format="A4", print_background=True, margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                    prefer_css_page_size=True)
        page.pdf(path=pdf, **opts)
        if single:
            page.evaluate(SINGLE_JS)
            page.pdf(path=single, **opts)
        browser.close()
    print(json.dumps(fit))


if __name__ == "__main__":
    main(*sys.argv[1:6])
