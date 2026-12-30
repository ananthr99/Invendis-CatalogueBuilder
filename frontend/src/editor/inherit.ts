// Variant datasheets: what a variant changes compared with its main product (live, while editing).
import type { Rec } from "../api";

/** Record fields that are never inherited or compared (identity, bookkeeping, the main product's sources). */
const NOT_INHERITED = new Set(["id", "variant_of", "overrides", "status", "updated", "approved_at", "created",
  "conflicts", "_built", "sources", "_json_ordering", "_pdf_ordering", "footer_saved",
  // a variant datasheet has no ordering information (one part number, already its title)
  "ordering", "ordering_mode", "ordering_image"]);

/** Which record fields each editor step edits. */
export const STEP_FIELDS: Record<string, string[]> = {
  sources: ["image"],
  header: ["name", "subtitle", "bar_title", "category_plural", "category", "eyebrow", "order", "description"],
  tiles: ["tiles", "badges"],
  hardware: ["hardware"],
  software: ["software"],
  management: ["management"],
  ordering: ["ordering", "ordering_mode", "ordering_image"],
  physical: ["physical", "use_cases", "ip_rating"],
  compliance: ["compliance"],
  footer: ["footer"],
  layout: ["placement", "density"],
  pages: ["extra_sections"],
};

/** Friendly names for fields, for "Changed for RTS04-1: subtitle, description". */
export const FIELD_LABEL: Record<string, string> = {
  image: "product image", name: "product name", subtitle: "subtitle", bar_title: "header bar title",
  category_plural: "header bar category", category: "category", eyebrow: "red labels", order: "position",
  description: "description", tiles: "spec tiles", badges: "highlights", hardware: "hardware table",
  software: "software table", management: "Management Function table", ordering: "ordering table", ordering_mode: "ordering table/image",
  ordering_image: "ordering image", physical: "physical table", use_cases: "use cases", ip_rating: "IP rating",
  compliance: "compliance marks", footer: "footer", placement: "section placement", density: "text size",
  extra_sections: "additional pages",
};

export const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

/** Fields of the record that differ from the main product's. */
export function changedFields(rec: Rec | null, base: Rec | null): string[] {
  if (!rec || !base) return [];
  return [...new Set([...Object.keys(rec), ...Object.keys(base)])]
    .filter((k) => !NOT_INHERITED.has(k) && k in rec && !same(rec[k], base[k]));
}

export function stepOf(field: string): string {
  return Object.keys(STEP_FIELDS).find((s) => STEP_FIELDS[s].includes(field)) || "layout";
}

/** The record with the given fields put back to the main product's values. */
export function resetFields(rec: Rec, base: Rec, fields: string[]): Rec {
  const out: Rec = { ...rec };
  for (const f of fields) {
    if (f in base) out[f] = JSON.parse(JSON.stringify(base[f]));
    else delete out[f];
  }
  return out;
}

type Row = Record<string, any>;

/** A stable name for each table row: by a key column (numbered when repeated), or by position. */
export function rowIds(rows: Row[], key?: string): string[] {
  const seen: Record<string, number> = {};
  return rows.map((r, i) => {
    if (!key) return `#${i}`;
    const k = String(r?.[key] ?? "");
    seen[k] = (seen[k] || 0) + 1;
    return `${k}#${seen[k]}`;
  });
}
