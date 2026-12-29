"""Variant datasheets: e.g. RTS04-1, RTS60 … under the main product RTSXX.

Which variants a product has comes from its website JSON ("variants": {"headers": [...], "rows": [[..., part]]}).
A variant only gets a datasheet when someone creates one; those are listed in work/variants.json:

    {"rtsxx~rts04-1": {"parent": "rtsxx", "part": "RTS04-1", "attrs": {"Cellular": "✓", "Wi-Fi": "—", ...},
                       "custom": false, "created": ISO time, "by": {email, name}}}

A variant's id is "<parent id>~<part number slug>", so the usual machinery (drafts, approval, emails, audit) works
on it unchanged. A variant's saved record holds ONLY what differs from its main product:

    {"id": "rtsxx~rts04-1", "variant_of": "rtsxx", "overrides": {...}}

and the full record is rebuilt on demand: the main product's (approved) record + the overrides (merge()). So a
change to the main product reaches every variant that doesn't override that part. Tables (hardware, software,
physical) are inherited row by row: a variant that changes only its Cellular row still gets the main product's
CPU row."""
import copy
import json
import re
from pathlib import Path

from .timeutil import now_iso

FILE = "variants.json"
SEP = "~"
TABLES = ("hardware", "software", "management", "physical")
# never inherited or overridden: identity, bookkeeping, the main product's source data, and the ordering section
# (a variant datasheet has no ordering information: it is one part number, already its title; see no_ordering())
NOT_INHERITED = {"id", "variant_of", "overrides", "status", "updated", "approved_at", "created", "conflicts",
                 "_built", "sources", "_json_ordering", "_pdf_ordering", "footer_saved",
                 "ordering", "ordering_mode", "ordering_image"}


def no_ordering(rec: dict) -> dict:
    """A variant datasheet never shows ordering information (table or image): the page leaves the section out."""
    o = rec.get("ordering") if isinstance(rec.get("ordering"), dict) else {}
    rec["ordering"] = {**o, "headers": o.get("headers") or [], "rows": []}
    rec["ordering_mode"] = "table"
    rec["ordering_image"] = ""
    return rec


# ---------------------------------------------------------------- ids
def slug(part: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (part or "").lower()).strip("-")


def make_id(parent: str, part: str) -> str:
    return f"{parent}{SEP}{slug(part)}"


def is_variant(pid: str) -> bool:
    return SEP in (pid or "")


def parent_of(pid: str) -> str:
    return pid.split(SEP, 1)[0]


# ---------------------------------------------------------------- the variants a product has (website JSON)
def table(j: dict) -> dict:
    """{"headers": [attribute names], "parts": [{"part", "attrs"}]} from the product JSON's variants table.
    The part number is the column called "Part Number" (else the last one)."""
    v = j.get("variants") or {}
    headers, rows = list(v.get("headers") or []), v.get("rows") or []
    if not headers or not rows:
        return {"headers": [], "parts": []}
    pi = next((i for i, h in enumerate(headers) if "part" in str(h).lower()), len(headers) - 1)
    attr_names = [h for i, h in enumerate(headers) if i != pi]
    parts = []
    for r in rows:
        if len(r) <= pi or not str(r[pi]).strip():
            continue
        parts.append({"part": str(r[pi]).strip(),
                      "attrs": {h: str(r[i]) for i, h in enumerate(headers) if i != pi and i < len(r)}})
    return {"headers": attr_names, "parts": parts}


# ---------------------------------------------------------------- the register (work/variants.json)
def _path(work_dir) -> Path:
    return Path(work_dir) / FILE


def load(work_dir) -> dict:
    f = _path(work_dir)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


def save(work_dir, reg: dict):
    _path(work_dir).write_text(json.dumps(reg, indent=2, ensure_ascii=False), encoding="utf-8")


def of_parent(work_dir, parent: str) -> dict:
    return {vid: v for vid, v in load(work_dir).items() if v.get("parent") == parent}


def create(work_dir, parent: str, part: str, attrs: dict, custom: bool, by: dict) -> str:
    vid = make_id(parent, part)
    if not slug(part):
        raise ValueError("Give the variant a part number.")
    reg = load(work_dir)
    if vid in reg:
        raise ValueError(f"{part} already has a datasheet.")
    reg[vid] = {"parent": parent, "part": part.strip(), "attrs": attrs or {}, "custom": bool(custom),
                "created": now_iso(), "by": {"email": by.get("email", ""), "name": by.get("name") or by.get("email", "")}}
    save(work_dir, reg)
    return vid


def remove(work_dir, vid: str):
    reg = load(work_dir)
    if reg.pop(vid, None) is not None:
        save(work_dir, reg)


# ---------------------------------------------------------------- a new variant's starting point
NONE = {"", "—", "-", "–", "✗", "x", "no", "na", "n/a", "0", "none"}


def _has(value) -> bool:
    return str(value if value is not None else "").strip().lower() not in NONE


def _attr(attrs: dict, *needles, exact=None):
    """The value of the first attribute whose name matches (exact name first, then "contains")."""
    low = {str(k).strip().lower(): v for k, v in (attrs or {}).items()}
    if exact and exact in low:
        return low[exact]
    for k, v in low.items():
        if any(n in k for n in needles):
            return v
    return None


def details(attrs: dict) -> dict:
    """What a variant's row says, in plain terms. None = the table doesn't say (so it isn't touched)."""
    cell, wifi = _attr(attrs, "cellular"), _attr(attrs, "wi-fi", "wifi")
    gen = _attr(attrs, "4g/5g", exact="gen")
    modems = _attr(attrs, exact="no. of modems") or _attr(attrs, exact="modem")
    has_cell = _has(cell) if cell is not None else (_has(gen) if gen is not None else None)
    has_wifi = _has(wifi) if wifi is not None else None
    wifi_name = str(wifi).strip() if has_wifi and str(wifi).strip() not in ("✓", "Yes", "yes") else None
    flag = lambda name: None if _attr(attrs, exact=name) is None else _has(_attr(attrs, exact=name))  # noqa: E731
    return {"cellular": has_cell, "gen": str(gen).strip() if _has(gen) else None,
            "modems": str(modems).strip().title() if _has(modems) else None,
            "wifi": has_wifi, "wifi_name": wifi_name,
            "rs485": flag("rs485"), "rs232": flag("rs232"), "poe": flag("poe"), "dio": flag("dio")}


def _subtitle(parent_sub: str, d: dict) -> str | None:
    """'Industrial 5G/4G Dual Modem Router' → 'Industrial 4G Single Modem Router' for RTS04-1, etc."""
    if d["cellular"] is None and d["wifi"] is None:
        return None
    words = (parent_sub or "").split()
    if not words:
        return None
    parts = ["Industrial"] if words[0].lower() == "industrial" else []
    if d["cellular"]:
        parts += [d["gen"]] if d["gen"] else ["Cellular"]
        if d["modems"]:
            parts += [f"{d['modems']} Modem"]
    if d["wifi_name"]:
        parts += [d["wifi_name"]]
    elif d["wifi"]:
        parts += ["Wi-Fi"]
    return " ".join(parts + [words[-1]])


def _show_rows(rows: list, pattern: str, show) -> list:
    """Switch table rows whose key matches on/off (show None = leave them)."""
    if show is None:
        return rows
    return [{**r, "show": bool(show)} if re.search(pattern, str(r.get("key", "")), re.I) else r for r in rows or []]


def apply_details(rec: dict, v: dict, parent_name: str = "") -> dict:
    """Fill a datasheet in from a variant's row (Cellular, Wi-Fi, 4G/5G, modems, RS485, RS232, PoE, DIO): title,
    subtitle, red label, spec tiles, highlights and the matching hardware/software rows; no ordering section.
    Anything the row doesn't mention is left as it is. Editors check and adjust the result."""
    rec = copy.deepcopy(rec or {})
    part = v.get("part", "")
    d = details(v.get("attrs") or {})
    parent_sub = rec.get("subtitle", "")
    rec["name"] = part

    sub = _subtitle(parent_sub, d)
    if sub:
        if rec.get("bar_title") == parent_sub:
            rec["bar_title"] = sub
        rec["subtitle"] = sub
    eb = list(rec.get("eyebrow") or [])
    if parent_name and len(eb) < 2:
        rec["eyebrow"] = (eb or [""])[:1] + [f"{parent_name} SERIES".upper()]

    # spec tiles: the cellular tile says this variant's modems; tiles for what it doesn't have go
    tiles = []
    for t in rec.get("tiles") or []:
        if t.get("icon") == "signal" and d["cellular"] is not None:
            if not d["cellular"]:
                continue
            if d["modems"]:
                t = {**t, "value": d["modems"],
                     "label": f"{d['gen'] + ' ' if d['gen'] else ''}MODEM{'S' if d['modems'] == 'Dual' else ''}"}
            elif d["gen"]:
                t = {**t, "value": d["gen"], "label": "CELLULAR"}
        if t.get("icon") == "wifi" and d["wifi"] is not None:
            if not d["wifi"]:
                continue
            if d["wifi_name"]:
                t = {**t, "value": d["wifi_name"]}
        tiles.append(t)
    rec["tiles"] = tiles

    badges = []
    for b in rec.get("badges") or []:
        if b.get("icon") == "signal" and d["cellular"] is not None:
            if not d["cellular"]:
                continue
            if d["gen"]:
                b = {**b, "label": re.sub(r"\b[2-5]G\b(/[2-5]G)*", d["gen"], b.get("label", ""))}
        if b.get("icon") == "wifi" and d["wifi"] is not None:
            if not d["wifi"]:
                continue
            if d["wifi_name"]:
                b = {**b, "label": d["wifi_name"]}
        badges.append(b)
    rec["badges"] = badges

    # hardware / software rows
    hw = rec.get("hardware") or []
    if d["cellular"]:
        desc = ", ".join(x for x in [f"{d['gen']} cellular" if d["gen"] else "Cellular",
                                     f"{d['modems'].lower()} modem" if d["modems"] else ""] if x)
        hw = [{**r, "show": True, "value": desc} if re.search(r"cellular|modem|\blte\b", str(r.get("key", "")), re.I)
              else r for r in hw]
    hw = _show_rows(hw, r"cellular|modem|\blte\b|\bsim\b", d["cellular"] if d["cellular"] is False else None)
    hw = _show_rows(hw, r"wi-?fi|wlan|wireless", d["wifi"] if d["wifi"] is False else None)
    for name, pat in (("rs485", r"rs-?485"), ("rs232", r"rs-?232"), ("poe", r"\bpoe\b"), ("dio", r"\bdio\b|digital i/?o")):
        hw = _show_rows(hw, pat, d[name])
    rec["hardware"] = hw
    sw = rec.get("software") or []
    sw = _show_rows(sw, r"wi-?fi|wlan|wireless|tx power", d["wifi"] if d["wifi"] is False else None)
    sw = _show_rows(sw, r"cellular|\blte\b|modem|\bsim\b|failover", d["cellular"] if d["cellular"] is False else None)
    rec["software"] = sw

    return no_ordering(rec)        # no ordering information on a variant datasheet


def initial_overrides(base: dict, v: dict) -> dict:
    """What a variant datasheet changes before anyone edits it: the main product's datasheet filled in from the
    variant's row (apply_details). Editors can change all of it."""
    return diff(base, apply_details(base, v, (base or {}).get("name", "")))


# ---------------------------------------------------------------- inheritance
def _idents(rows: list) -> list:
    """A stable name for each table row: its key, numbered if the same key appears more than once."""
    seen, out = {}, []
    for r in rows:
        k = str((r or {}).get("key", ""))
        seen[k] = seen.get(k, 0) + 1
        out.append(f"{k}#{seen[k]}")
    return out


def diff_table(base: list, rows: list):
    """What a variant's table changes, row by row: {"rows": {ident: changed fields}, "extra": [new rows],
    "removed": [idents], "order": [idents] or None}. None when it is the same as the main product's."""
    base, rows = base or [], rows or []
    if base == rows:
        return None
    bids, rids = _idents(base), _idents(rows)
    bmap = dict(zip(bids, base))
    out = {"rows": {}, "extra": [], "removed": [i for i in bids if i not in rids], "order": None}
    extra_n = 0
    order = []
    for ident, r in zip(rids, rows):
        if ident in bmap:
            changed = {k: v for k, v in r.items() if bmap[ident].get(k) != v}
            if changed:
                out["rows"][ident] = changed
            order.append(ident)
        else:
            extra_n += 1
            out["extra"].append({"_id": f"+{extra_n}", **r})
            order.append(f"+{extra_n}")
    natural = [i for i in bids if i not in out["removed"]] + [e["_id"] for e in out["extra"]]
    if order != natural:
        out["order"] = order
    return out


def merge_table(base: list, t: dict) -> list:
    rows = []
    for ident, r in zip(_idents(base or []), base or []):
        if ident in (t.get("removed") or []):
            continue
        rows.append((ident, {**r, **(t.get("rows") or {}).get(ident, {})}))
    rows += [(e["_id"], {k: v for k, v in e.items() if k != "_id"}) for e in t.get("extra") or []]
    if t.get("order"):
        pos = {ident: n for n, ident in enumerate(t["order"])}
        rows.sort(key=lambda x: pos.get(x[0], len(pos)))    # rows new in the main product go at the end
    return [r for _, r in rows]


def merge(base: dict, overrides: dict) -> dict:
    """The variant's full record: the main product's record with the variant's overrides applied."""
    rec = copy.deepcopy(base or {})
    for k, v in (overrides or {}).items():
        if k in TABLES and isinstance(v, dict) and "rows" in v:
            rec[k] = merge_table(rec.get(k) or [], v)
        else:
            rec[k] = copy.deepcopy(v)
    return rec


def diff(base: dict, rec: dict) -> dict:
    """What a variant's full record changes compared with the main product's: its overrides."""
    out = {}
    for k, v in (rec or {}).items():
        if k in NOT_INHERITED or (base or {}).get(k) == v:
            continue
        if k in TABLES and isinstance(v, list):
            t = diff_table((base or {}).get(k) or [], v)
            if t:
                out[k] = t
        else:
            out[k] = copy.deepcopy(v)
    return out


def fingerprint(rec: dict) -> str:
    """A short hash of what a datasheet prints (timestamps, status and the like left out). Stored when a variant is
    approved; if the same variant built on the main product's current version prints something else, the main
    product changed in a part the variant inherits: the variant "needs update"."""
    import hashlib
    skip = {"updated", "status", "approved_at", "created", "conflicts", "_built", "sources", "_json_ordering",
            "_pdf_ordering", "footer_saved", "id", "variant_of", "overrides"}
    body = json.dumps({k: v for k, v in (rec or {}).items() if k not in skip}, sort_keys=True, default=str)
    return hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]


def changed_parts(overrides: dict) -> dict:
    """For the editor: which sections are changed for this variant, and which table rows."""
    sections = sorted(overrides or {})
    rows = {}
    for t in TABLES:
        o = (overrides or {}).get(t)
        if isinstance(o, dict) and "rows" in o:
            rows[t] = sorted({i.rsplit("#", 1)[0] for i in o.get("rows", {})}
                             | {e.get("key", "") for e in o.get("extra", [])})
    return {"sections": sections, "rows": rows}
