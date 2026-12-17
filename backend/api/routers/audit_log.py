"""Audit log: read and export (every signed-in editor can see it). Nothing here changes or deletes entries."""
from fastapi import APIRouter
from fastapi.responses import Response

from .. import audit

router = APIRouter(prefix="/api/audit", tags=["audit log"])


def _filters(q, user, action, entity_id, since, until, exclude):
    return {"q": q.strip(), "user": user, "action": action, "entity_id": entity_id, "since": since,
            "until": until, "exclude": exclude}


@router.get("")
def list_entries(q: str = "", user: str = "", action: str = "", entity_id: str = "", since: str = "",
                 until: str = "", exclude: str = "", limit: int = 50, offset: int = 0):
    """Newest first. action: an exact key (product.approve) or a group ending in '.' (product.).
    since/until: ISO date or date-time (UTC). exclude: comma-separated actions to leave out."""
    return audit.query(limit=max(1, min(limit, 500)), offset=max(0, offset),
                       **_filters(q, user, action, entity_id, since, until, exclude))


@router.get("/export.csv")
def export(q: str = "", user: str = "", action: str = "", entity_id: str = "", since: str = "", until: str = "",
           exclude: str = ""):
    data = audit.export_csv(**_filters(q, user, action, entity_id, since, until, exclude))
    return Response("﻿" + data, media_type="text/csv; charset=utf-8",          # BOM so Excel reads UTF-8
                    headers={"Content-Disposition": 'attachment; filename="catalogue-builder-audit-log.csv"'})
