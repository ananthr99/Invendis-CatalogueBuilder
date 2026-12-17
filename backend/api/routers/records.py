"""Record helpers used by the editor: live preview HTML and source-difference (conflict) choices."""
from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import HTMLResponse

from core import compliance
from core.merge import apply_conflict
from core.render import render_html

from ..state import S

router = APIRouter(prefix="/api/records", tags=["records"])

# The page is shown in an iframe exactly one A4 page in size; the UI scales the iframe to fit.
_FRAME_CSS = "<style>html,body{margin:0;background:#fff;overflow:hidden}</style>"


@router.post("/preview", response_class=HTMLResponse)
def preview(rec: dict = Body(...)):
    html = render_html(rec, S.cfg, preview=True)
    return HTMLResponse(html.replace("</head>", _FRAME_CSS + "</head>", 1))


@router.post("/apply-conflict")
def conflict(body: dict = Body(...)):
    """body: {record, index, choice: json|pdf} -> record with that value applied."""
    rec, i, choice = body["record"], int(body["index"]), body["choice"]
    if choice not in ("json", "pdf") or not 0 <= i < len(rec.get("conflicts") or []):
        raise HTTPException(400, "Bad conflict choice.")
    c = rec["conflicts"][i]
    c["choice"] = choice
    apply_conflict(rec, c)
    return rec


@router.post("/normalize")
def normalize(rec: dict = Body(...)):
    return compliance.normalize(rec, S.cfg)
