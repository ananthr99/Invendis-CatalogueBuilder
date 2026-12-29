import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowRightLeft, ArrowUp, Plus, Trash2, Undo2 } from "lucide-react";
import { IconPicker } from "./IconPicker";
import { Toggle } from "../ui";
import { rowIds } from "../editor/inherit";

export type Col = {
  key: string; label: string; type?: "text" | "long" | "bool" | "icon";
  icons?: string[]; logos?: string[]; width?: string | number; placeholder?: string;
};
type Row = Record<string, any>;

const blank = (cols: Col[]): Row => Object.fromEntries(cols.map((c) => [c.key, c.type === "bool" ? true : ""]));
/** Rows that go into the record: trimmed, and fully empty rows left out (as the Streamlit editor did).
 *  A picked symbol counts as content (e.g. a compliance mark that is a logo without a label). */
const clean = (rows: Row[], cols: Col[]) =>
  rows.map((r) => Object.fromEntries(cols.map((c) => [c.key, c.type === "bool" ? r[c.key] !== false : String(r[c.key] ?? "").trim()])))
    .filter((r) => cols.some((c) => c.type !== "bool" && r[c.key]));

/** Editable table: add / delete / move rows, show toggles, icon pickers. Rows keep extra keys untouched.
 *  On a variant datasheet (baseRows = the main product's rows), each row shows whether it is the main product's,
 *  changed, or new, and changed / removed rows can be put back. Rows are matched by rowKey, else by position. */
export function TableEditor({ cols, rows, onChange, addLabel = "Add row", emptyText = "No rows yet.", baseRows, rowKey, baseName, moveTo }:
  { cols: Col[]; rows: Row[]; onChange: (rows: Row[]) => void; addLabel?: string; emptyText?: string;
    baseRows?: Row[] | null; rowKey?: string; baseName?: string;
    /** a button on each row that takes it out of this table and hands it to onMove (e.g. Software → Management Function) */
    moveTo?: { label: string; onMove: (row: Row) => void } }) {
  const [local, setLocal] = useState<Row[]>(rows);
  const sent = useRef(JSON.stringify(rows));
  useEffect(() => {                       // the record changed from outside (reset, re-import, …): show it
    const s = JSON.stringify(rows);
    if (s !== sent.current) { sent.current = s; setLocal(rows); }
  }, [rows]);
  const update = (next: Row[]) => {
    setLocal(next);
    const out = clean(next, cols).map((r, i) => ({ ...(next.filter((x) => clean([x], cols).length)[i] || {}), ...r }));
    sent.current = JSON.stringify(out);
    onChange(out);
  };
  const set = (i: number, k: string, v: any) => update(local.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const move = (i: number, d: number) => { const n = [...local]; [n[i], n[i + d]] = [n[i + d], n[i]]; update(n); };
  const hasShow = cols.some((c) => c.key === "show");

  // ---- variant: compare with the main product's rows
  const pick = (r: Row) => JSON.stringify(cols.map((c) => (c.type === "bool" ? r?.[c.key] !== false : String(r?.[c.key] ?? "").trim())));
  const ids = baseRows ? rowIds(local, rowKey) : [];
  const baseIds = baseRows ? rowIds(baseRows, rowKey) : [];
  const baseById = Object.fromEntries(baseIds.map((id, i) => [id, baseRows![i]]));
  const rowState = (i: number): "" | "changed" | "new" => {
    if (!baseRows) return "";
    const b = baseById[ids[i]];
    if (!b) return clean([local[i]], cols).length ? "new" : "";
    return pick(b) === pick(local[i]) ? "" : "changed";
  };
  const removed = baseRows ? baseIds.filter((id) => !ids.includes(id)).map((id) => ({ id, row: baseById[id] })) : [];
  const restoreRow = (i: number) => update(local.map((r, j) => (j === i ? { ...baseById[ids[i]] } : r)));
  const bringBack = (id: string) => {
    const at = baseIds.indexOf(id);
    const n = [...local];
    n.splice(Math.min(at, n.length), 0, { ...baseById[id] });
    update(n);
  };
  const label = (r: Row) => String(r?.[rowKey || cols.find((c) => c.type !== "bool" && c.type !== "icon")?.key || ""] || "(empty)");

  return (
    <div className="tbl">
      <table>
        <thead><tr>{cols.map((c) => <th key={c.key} style={{ width: c.width }}>{c.label}</th>)}<th style={{ width: 1 }} /></tr></thead>
        <tbody>
          {local.length === 0 && <tr><td colSpan={cols.length + 1} className="empty">{emptyText}</td></tr>}
          {local.map((r, i) => (
            <tr key={i} className={`${hasShow && r.show === false ? "off" : ""} ${rowState(i) ? `inh-${rowState(i)}` : ""}`}
              title={rowState(i) === "changed" ? `Changed from ${baseName || "the main product"}` : rowState(i) === "new" ? `Added for this variant (not in ${baseName || "the main product"})` : undefined}>
              {cols.map((c) => (
                <td key={c.key} className={c.type === "bool" ? "ctl" : ""} style={{ width: c.width }}>
                  {c.type === "bool" ? <Toggle on={r[c.key] !== false} onChange={(v) => set(i, c.key, v)} title="Show on the page" />
                    : c.type === "icon" ? <IconPicker value={r[c.key] || ""} icons={c.icons || []} logos={c.logos || []} onChange={(v) => set(i, c.key, v)} />
                    : c.type === "long" ? <AutoText value={r[c.key] ?? ""} placeholder={c.placeholder} onChange={(v) => set(i, c.key, v)} />
                    : <input type="text" value={r[c.key] ?? ""} placeholder={c.placeholder} onChange={(e) => set(i, c.key, e.target.value)} />}
                </td>
              ))}
              <td className="ctl">
                {rowState(i) === "changed" && (
                  <button className="iconbtn inh-restore" onClick={() => restoreRow(i)} title={`Use ${baseName || "the main product"}'s row again`}><Undo2 size={15} /></button>
                )}
                <button className="iconbtn" disabled={i === 0} onClick={() => move(i, -1)} title="Move up"><ArrowUp size={15} /></button>
                <button className="iconbtn" disabled={i === local.length - 1} onClick={() => move(i, 1)} title="Move down"><ArrowDown size={15} /></button>
                {moveTo && clean([r], cols).length > 0 && (
                  <button className="iconbtn" title={`Move to ${moveTo.label}`}
                    onClick={() => { const row = { ...r, ...clean([r], cols)[0] }; update(local.filter((_, j) => j !== i)); moveTo.onMove(row); }}>
                    <ArrowRightLeft size={15} /></button>
                )}
                <button className="iconbtn del" onClick={() => update(local.filter((_, j) => j !== i))} title="Delete row"><Trash2 size={15} /></button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {removed.length > 0 && (
        <div className="inh-removed">
          <span className="small muted">Not on this variant (from {baseName || "the main product"}):</span>
          {removed.map(({ id, row }) => (
            <button key={id} className="chip" onClick={() => bringBack(id)} title="Put this row back">
              <Plus size={11} style={{ verticalAlign: -1 }} /> {label(row)}
            </button>
          ))}
        </div>
      )}
      <div className="tbl-foot">
        <button className="btn sm ghost" onClick={() => update([...local, blank(cols)])}><Plus size={15} />{addLabel}</button>
        <span className="small muted">{clean(local, cols).length} row{clean(local, cols).length === 1 ? "" : "s"}</span>
      </div>
    </div>
  );
}

/** Text box that grows with its content (no inner scrolling). */
function AutoText({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { const t = ref.current; if (t) { t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; } }, [value]);
  return <textarea ref={ref} rows={1} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />;
}
