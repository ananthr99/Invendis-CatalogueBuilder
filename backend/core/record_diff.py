"""What changed between two versions of a datasheet record, field by field, in words a reviewer can check:
"Hardware · RAM: 1 GB DDR4 -> 2 GB DDR4", "Software · row added: VPN = WireGuard", "Ordering · row 1: ... -> ...".

diff(before, after) -> [{"section", "field", "label", "changes": [change]}], in the editor's section order.
A change is {"what": short label, "before": text or None, "after": text or None}; before None = added,
after None = removed."""
import json

from .reviews import SECTION_FIELDS, _NOT_CONTENT

LABELS = {
    "name": "Product name", "subtitle": "Subtitle", "bar_title": "Header bar title", "category_plural": "Header bar category",
    "category": "Category", "eyebrow": "Red labels", "order": "Position", "description": "Description",
    "image": "Product image", "tiles": "Spec tiles", "badges": "Highlights", "hardware": "Hardware table",
    "software": "Software table", "management": "Management Function table", "ordering": "Ordering table", "ordering_mode": "Ordering table / image",
    "ordering_image": "Ordering image", "physical": "Physical table", "use_cases": "Use cases",
    "ip_rating": "IP rating", "compliance": "Compliance marks", "footer": "Footer", "placement": "Section placement",
    "density": "Text size",
}
KV_TABLES = {"hardware", "software", "management", "physical"}     # rows of {"key", "value", "show"}


def _t(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list) and all(isinstance(x, str) for x in v):
        return ", ".join(v)
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def _keyed(rows, key):
    """Rows by a key column; a repeated key gets #2, #3 so each row still has its own name."""
    out, seen = {}, {}
    for i, r in enumerate(rows or []):
        k = str((r or {}).get(key, "") if isinstance(r, dict) else r).strip() or f"row {i + 1}"
        seen[k] = seen.get(k, 0) + 1
        out[k if seen[k] == 1 else f"{k} #{seen[k]}"] = r
    return out


def _kv_table(b, a):
    """Hardware / software / physical: rows matched by their name (key)."""
    out = []
    bk, ak = _keyed(b, "key"), _keyed(a, "key")
    for k in list(bk) + [k for k in ak if k not in bk]:
        rb, ra = bk.get(k), ak.get(k)
        if rb is None:
            out.append({"what": f"row added: {k}", "before": None, "after": _t(ra.get("value"))
                        + ("" if ra.get("show", True) else " (hidden)")})
        elif ra is None:
            out.append({"what": f"row removed: {k}", "before": _t(rb.get("value")), "after": None})
        else:
            if _t(rb.get("value")) != _t(ra.get("value")):
                out.append({"what": k, "before": _t(rb.get("value")), "after": _t(ra.get("value"))})
            if bool(rb.get("show", True)) != bool(ra.get("show", True)):
                out.append({"what": f"{k}: shown on the page", "before": _t(bool(rb.get("show", True))),
                            "after": _t(bool(ra.get("show", True)))})
    order_b = [k for k in bk if k in ak]
    order_a = [k for k in ak if k in bk]
    if not out and order_b != order_a:
        out.append({"what": "row order", "before": ", ".join(order_b), "after": ", ".join(order_a)})
    return out


def _items(b, a, name, fields):
    """Tiles, highlights, use cases, compliance marks: by position, field by field."""
    out = []
    b, a = b or [], a or []
    for i in range(max(len(b), len(a))):
        x = b[i] if i < len(b) else None
        y = a[i] if i < len(a) else None
        tag = f"{name} {i + 1}"
        if x is None:
            out.append({"what": f"{tag} added", "before": None, "after": " · ".join(_t(y.get(f)) for f in fields if y.get(f) not in (None, ""))})
        elif y is None:
            out.append({"what": f"{tag} removed", "before": " · ".join(_t(x.get(f)) for f in fields if x.get(f) not in (None, "")), "after": None})
        else:
            for f in fields:
                if _t(x.get(f)) != _t(y.get(f)):
                    out.append({"what": f"{tag} · {f}", "before": _t(x.get(f)), "after": _t(y.get(f))})
    return out


def _ordering(b, a):
    """The ordering table: headers, then rows by position, shown as "cell | cell | cell"."""
    out = []
    b, a = b or {}, a or {}
    if not isinstance(b, dict) or not isinstance(a, dict):
        return [{"what": "ordering table", "before": _t(b), "after": _t(a)}]
    if b.get("headers") != a.get("headers"):
        out.append({"what": "columns", "before": " | ".join(map(_t, b.get("headers") or [])),
                    "after": " | ".join(map(_t, a.get("headers") or []))})
    rb, ra = b.get("rows") or [], a.get("rows") or []
    for i in range(max(len(rb), len(ra))):
        x = " | ".join(map(_t, rb[i])) if i < len(rb) else None
        y = " | ".join(map(_t, ra[i])) if i < len(ra) else None
        if x != y:
            out.append({"what": f"row {i + 1}" + (" added" if x is None else " removed" if y is None else ""),
                        "before": x, "after": y})
    return out


def _field(f, b, a):
    if f in KV_TABLES:
        return _kv_table(b, a)
    if f == "tiles":
        return _items(b, a, "tile", ["value", "label", "icon"])
    if f == "badges":
        return _items(b, a, "highlight", ["label", "icon"])
    if f == "use_cases":
        return _items(b, a, "use case", ["title", "desc"])
    if f == "compliance":
        return _items(b, a, "mark", ["icon", "label", "show"])
    if f == "ordering":
        return _ordering(b, a)
    if f in ("image", "ordering_image"):
        name = lambda p: str(p or "").replace("\\", "/").rsplit("/", 1)[-1]
        return [{"what": "Product image replaced" if f == "image" else "Ordering image replaced",
                 "before": name(b) or None, "after": name(a) or None}]
    return [{"what": LABELS.get(f, f), "before": _t(b) if b not in (None, "") else None,
             "after": _t(a) if a not in (None, "") else None}]


def diff(before: dict, after: dict) -> list:
    known = {f for fs in SECTION_FIELDS.values() for f in fs}
    out = []
    for sec, fields in SECTION_FIELDS.items():
        if sec == "layout":
            extra = {k for k in set(before) | set(after) if k not in known and k not in _NOT_CONTENT and not k.startswith("_")}
            fields = fields + sorted(extra)
        for f in fields:
            b, a = before.get(f), after.get(f)
            if json.dumps(b, sort_keys=True, default=str) == json.dumps(a, sort_keys=True, default=str):
                continue
            num = (int, float)
            if isinstance(b, num) and isinstance(a, num) and not isinstance(b, bool) and float(b) == float(a):
                continue                # 1.0 and 1 (e.g. the text size): the same
            changes = [c for c in _field(f, b, a) if c["before"] != c["after"]]
            if changes:
                out.append({"section": sec, "field": f, "label": LABELS.get(f, f), "changes": changes})
    return out


def _cut(v, n):
    if v is None:
        return None
    v = str(v)
    return v if len(v) <= n else v[: n - 1].rstrip() + "…"


def _around(b, a, n, ctx=50):
    """Long texts: the part that changed, with a little text either side ("…was 128MB and…"), so a short
    before / after still shows the difference."""
    if b is None or a is None or (len(str(b)) <= n and len(str(a)) <= n):
        return _cut(b, n), _cut(a, n)
    b, a = str(b), str(a)
    i = 0
    while i < min(len(b), len(a)) and b[i] == a[i]:
        i += 1
    j = 0
    while j < min(len(b), len(a)) - i and b[-1 - j] == a[-1 - j]:
        j += 1
    start = max(0, i - ctx)

    def part(t):
        end = min(len(t), len(t) - j + ctx)
        return ("…" if start > 0 else "") + t[start:end] + ("…" if end < len(t) else "")
    return _cut(part(b), n), _cut(part(a), n)


def audit_changes(before: dict | None, after: dict, limit: int = 80, cut: int = 240) -> list:
    """What an edit changed, for the audit log: [{"part": "Software table", "what": "row added: VPN", "before",
    "after"}] (before None = added, after None = removed). A row taken out of one table and put in another with the
    same name and value (e.g. Software -> Management Function) is one change: {"part": "Moved row", "what": name,
    "before": "Software table", "after": "Management Function table"}. Long texts are shortened."""
    flat = [{"part": g["label"], "field": g["field"], **c} for g in diff(before or {}, after or {}) for c in g["changes"]]
    gone = {}
    for c in flat:
        if c["field"] in KV_TABLES and c["what"].startswith("row removed: "):
            gone.setdefault((c["what"][13:], c["before"]), c)
    out, used = [], set()
    for c in flat:
        if c["field"] in KV_TABLES and c["what"].startswith("row added: "):
            name = c["what"][11:]
            src = gone.get((name, str(c["after"] or "").removesuffix(" (hidden)")))
            if src and src["field"] != c["field"] and id(src) not in used:
                used.add(id(src))
                out.append({"part": "Moved row", "what": name, "before": src["part"], "after": c["part"]})
                continue
        out.append(c)
    out = [c for c in out if id(c) not in used]
    res = []
    for c in out[:limit]:
        b, a = _around(c["before"], c["after"], cut)
        res.append({"part": c["part"], "what": c["what"], "before": b, "after": a})
    return res


def change_text(c: dict, cut: int = 140) -> str:
    """One change as a line of text: "RAM: 128MB -> 256MB", "row added: VPN = WireGuard", "Product image replaced:
    a.png -> b.png"."""
    b, a = _around(c.get("before"), c.get("after"), cut)
    what = c.get("what") or ""
    if b is None:
        return f"{what} = {a}" if what.startswith("row added") else f"{what}: {a}"
    if a is None:
        return f"{what} (was {b})"
    return f"{what}: {b} -> {a}"


def by_section(groups: list, per: int = 8) -> dict:
    """diff() output -> {section: [change lines]}, at most `per` lines a section (then "… and N more")."""
    out: dict = {}
    for g in groups:
        out.setdefault(g["section"], []).extend(change_text(c) for c in g["changes"])
    return {s: (lines[:per] + [f"… and {len(lines) - per} more"] if len(lines) > per else lines) for s, lines in out.items()}
