"""New products that are not on the website: stored as product JSONs in <json_dir>/custom/, in the same
format as the website product-selector JSONs. They therefore go through exactly the same pipeline as every
other product (build_record -> tiles, highlights, compliance, editor, approve & build)."""
import json
import re
from datetime import datetime
from pathlib import Path

# Website-JSON fields a new product can fill in (all optional). Empty values are left off the page.
SPEC_FIELDS = {
    "cpu": "CPU", "ram": "RAM", "storage": "Storage", "cell": "Cellular", "cellular_gen": "Cellular generation",
    "wifi": "Wi-Fi", "ports": "Ethernet ports", "rs485": "RS485", "rs232": "RS232", "power": "Input power",
    "os": "Operating system", "housing": "Enclosure", "dims": "Dimensions (W × H × D)", "weight": "Weight",
    "op_temp": "Operating temperature", "ip": "IP rating",
}


def custom_dir(json_dir):
    return Path(json_dir) / "custom"


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def unique_id(base, existing):
    base = slugify(base) or "product"
    pid, n = base, 2
    while pid in existing:
        pid, n = f"{base}-{n}", n + 1
    return pid


def create(json_dir, data, existing_ids, next_order):
    """data: {name, id?, cat, desc, order?, specs{field: text}, additional_specs[{k,v}], use_cases[str]}.
    Writes the product JSON and returns it."""
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("A product name is required.")
    pid = unique_id(data.get("id") or name, set(existing_ids))
    specs = data.get("specs") or {}
    j = {
        "id": pid,
        "name": name,
        "cat": (data.get("cat") or "Other").strip(),
        "order": int(data.get("order") or next_order),
        "desc": (data.get("desc") or "").strip(),
        **{f: str(specs.get(f) or "").strip() for f in SPEC_FIELDS},
        "images": [],
        "use_cases": [u.strip() for u in data.get("use_cases") or [] if u and u.strip()],
        "hidden": False,
        "hidden_fields": [],
        "additional_specs": [{"k": s["k"].strip(), "v": s["v"].strip()} for s in data.get("additional_specs") or []
                             if (s.get("k") or "").strip() and (s.get("v") or "").strip()],
        "variants": None,
        "custom": True,
        "created": datetime.now().isoformat(timespec="seconds"),
    }
    d = custom_dir(json_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}.json").write_text(json.dumps(j, indent=2, ensure_ascii=False), encoding="utf-8")
    return j


def delete(json_dir, pid):
    """Remove a product created in this app (website products are never deleted)."""
    f = custom_dir(json_dir) / f"{pid}.json"
    if not f.exists():
        raise ValueError("Only products created in this app can be deleted.")
    f.unlink()
