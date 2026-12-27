"""The approval workflow switch (Settings > Approval workflow, admin only).

On (the default): editors send datasheets for approval; approvers and management approve them.
Off: nobody needs to send anything for approval. Editors build the PDF and Word themselves (Build PDF & Word) and can
download them at once. Datasheets already waiting for approval stay waiting (reviewers can still approve them, or
the editor withdraws and builds).

Saved in work/workflow.json, which deploys never replace."""
import json
import threading
from pathlib import Path

from core.timeutil import now_iso

from .state import S

_lock = threading.Lock()


def _file() -> Path:
    return Path(S.work) / "workflow.json"


def settings() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"approval_required": d.get("approval_required", True) is not False,
            "changed_by": d.get("changed_by"), "changed_at": d.get("changed_at")}


def approval_required() -> bool:
    return settings()["approval_required"]


def save(on: bool, by: dict):
    d = {"approval_required": bool(on), "changed_by": {"email": by.get("email", ""), "name": by.get("name", "")},
         "changed_at": now_iso()}
    f = _file()
    with _lock:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
        tmp.replace(f)
