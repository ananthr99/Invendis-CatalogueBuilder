"""Make the logo used in the emails: assets/email/invendis-logo.png.

The Invendis word mark (as drawn on the datasheets: "Inven" in brand blue, an italic red "dis", the tagline) on a
white rounded badge that is part of the image itself, rendered at 3x for sharp screens. Mail apps recolour
backgrounds and text in dark mode but never the pixels of an image, so the logo stays readable on any theme.

    .venv\\Scripts\\python.exe scripts\\make_email_logo.py        (from backend/; uses the Playwright Chromium)
"""
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

BACKEND = Path(__file__).resolve().parent.parent
OUT = BACKEND / "assets" / "email" / "invendis-logo.png"
W, H = 152, 54          # size shown in the email (CSS px); the PNG is 3x that

cfg = yaml.safe_load((BACKEND / "config.yaml").read_text(encoding="utf-8"))
blue, red = cfg["brand"]["primary"], cfg["brand"]["accent"]
tagline = (cfg.get("company") or {}).get("tagline", "Invent, Discover.")

html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; background: transparent; }}
.badge {{ width: {W}px; height: {H}px; box-sizing: border-box; background: #ffffff; border-radius: 9px;
  display: flex; flex-direction: column; justify-content: center; padding: 0 12px; }}
.word {{ font-family: "Times New Roman", "Liberation Serif", Georgia, serif; font-size: 30px; line-height: 1;
  color: {blue}; letter-spacing: -.3px; }}
.word i {{ color: {red}; }}
.tag {{ font-family: "Times New Roman", "Liberation Serif", Georgia, serif; font-size: 9.5px; color: #444;
  align-self: flex-end; margin-top: 2px; margin-right: 2px; }}
</style></head><body><div class="badge"><div class="word">Inven<i>dis</i></div><div class="tag">{tagline}</div></div>
</body></html>"""

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=3)
    pg.set_content(html)
    pg.locator(".badge").screenshot(path=str(OUT), omit_background=True)
    b.close()
print(f"wrote {OUT} ({W * 3}x{H * 3} px, shown at {W}x{H})")
