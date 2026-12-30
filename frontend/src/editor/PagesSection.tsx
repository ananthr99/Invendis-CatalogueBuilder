// Editor step "Additional pages": sections after the one-page datasheet (backend core/extra_pages.py lays them out
// on A4 pages by itself, like the tables on page 1: nobody places anything by hand). Two kinds of section:
// pictures (drawings, views, 3D renders) and tables (Specification | Value, like Hardware).
import { useState } from "react";
import { ArrowDown, ArrowUp, ImagePlus, Loader2, Table2, Trash2 } from "lucide-react";
import { api, baseName, fileUrl } from "../api";
import { TableEditor } from "../components/TableEditor";
import { Alert, Card, Drop, Field, Seg, useUI } from "../ui";
import { kvCols, Mark, SecProps } from "./sections";

// dim_w / dim_h (optional): a dimension line under the picture (width) / on its right (height), labelled with this text
export type PicItem = { image: string; caption: string; size: "full" | "half"; dim_w?: string; dim_h?: string };
export type KvRow = { key: string; value: string; show?: boolean };
export type ExtraSection = { id: string; kind: "pictures" | "table"; title: string; items?: PicItem[]; rows?: KvRow[] };

const move = <T,>(list: T[], i: number, d: number): T[] => {
  const j = i + d;
  if (j < 0 || j >= list.length) return list;
  const out = [...list];
  [out[i], out[j]] = [out[j], out[i]];
  return out;
};

export function PagesSection({ rec, set, pid, base, baseName: mainName }: SecProps) {
  const { toast, confirm } = useUI();
  const secs: ExtraSection[] = rec.extra_sections || [];
  const [busy, setBusy] = useState<string | null>(null);     // the section a picture is being uploaded to
  const save = (next: ExtraSection[]) => set({ extra_sections: next });
  const patch = (i: number, p: Partial<ExtraSection>) => save(secs.map((s, k) => (k === i ? { ...s, ...p } : s)));
  const itemsOf = (i: number) => secs[i].items || [];
  const patchItem = (i: number, j: number, p: Partial<PicItem>) =>
    patch(i, { items: itemsOf(i).map((it, k) => (k === j ? { ...it, ...p } : it)) });

  const newId = () => `s${Date.now().toString(36)}`;
  const addPictures = () => save([...secs, { id: newId(), kind: "pictures", title: "", items: [] }]);
  const addTable = () => save([...secs, { id: newId(), kind: "table", title: "", rows: [] }]);
  const remove = async (i: number) => {
    const s = secs[i];
    const n = s.kind === "table" ? (s.rows || []).length : (s.items || []).length;
    const what = s.kind === "table" ? `row${n === 1 ? "" : "s"}` : `picture${n === 1 ? "" : "s"}`;
    if (n && !(await confirm({ title: "Delete this section?", ok: "Delete", danger: true,
      body: <>"{s.title || "Untitled"}" and its {n} {what} are taken off the datasheet.</> }))) return;
    save(secs.filter((_, k) => k !== i));
  };
  const upload = async (i: number, f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    setBusy(secs[i].id);
    try {
      const d = await api.post<{ path: string }>(`/api/products/${encodeURIComponent(pid)}/page-image`, fd);
      const caption = f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
      patch(i, { items: [...itemsOf(i), { image: d.path, caption, size: "full" }] });
    } catch (e: any) { toast(e.message, true); } finally { setBusy(null); }
  };

  return (
    <div className="stack">
      <Card title={<>Additional pages<Mark f="extra_sections" rec={rec} set={set} base={base} baseName={mainName} /></>}
        sub="Pages after the one-page datasheet: drawings, front / back / top views, 3D renders, more specification tables. Page 1 stays as it is.">
        <div className="small muted">
          Add sections in the order they should appear, each with a heading: a <b>pictures</b> section (e.g. "Spatial
          Measurement", pictures with a caption such as "Top View"; optionally their width and height, drawn as dimension
          lines) or a <b>table</b> section (Specification | Value, like Hardware). The pages are laid out automatically: every
          table has the same size as the tables on page 1, and tables that follow one another sit in two columns, as on page 1
          (a long table goes on in the next column or on the next page); a picture or a table row is never cut across two
          pages. Two <b>half width</b> pictures sit side by side. Every page gets the
          header, the footer and a page number. The datasheet is then available both as the single page and with all its
          pages. Switch the preview to <b>All pages</b> to see them.
        </div>
      </Card>

      {secs.map((s, i) => {
        const table = s.kind === "table";
        const items = s.items || [];
        return (
          <Card key={s.id}
            title={<span className="row" style={{ gap: 8 }}>{table ? <Table2 size={16} /> : <ImagePlus size={16} />}
              {table ? "Table" : "Pictures"} section {i + 1}</span>}
            right={<span className="row" style={{ gap: 4 }}>
              <button className="iconbtn" disabled={i === 0} onClick={() => save(move(secs, i, -1))} title="Move the section up"><ArrowUp size={15} /></button>
              <button className="iconbtn" disabled={i === secs.length - 1} onClick={() => save(move(secs, i, 1))} title="Move the section down"><ArrowDown size={15} /></button>
              <button className="iconbtn" onClick={() => remove(i)} title="Delete the section"><Trash2 size={15} /></button>
            </span>}>
            <div className="stack" style={{ gap: 10 }}>
              <Field label="Heading">
                <input value={s.title} placeholder={table ? "e.g. Interfaces" : "e.g. Spatial Measurement"}
                  onChange={(e) => patch(i, { title: e.target.value })} />
              </Field>
              {table ? (
                <>
                  <TableEditor rows={s.rows || []} onChange={(rows) => patch(i, { rows: rows as KvRow[] })} cols={kvCols}
                    addLabel="Add specification" emptyText="No rows yet: this section isn't printed until it has one." rowKey="key" />
                  <div className="small muted">Switch a row off to leave it off the page. Line breaks in a value are kept.</div>
                </>
              ) : (
                <>
                  {items.length > 0 && (
                    <div className="xp-items">
                      {items.map((it, j) => (
                        <div className="xp-item" key={it.image + j}>
                          <a href={fileUrl(it.image)} target="_blank" rel="noreferrer" title={baseName(it.image)}>
                            <img src={fileUrl(it.image)} alt={it.caption} />
                          </a>
                          <div className="xp-fields">
                            <input value={it.caption} placeholder="Caption, e.g. Top View" onChange={(e) => patchItem(i, j, { caption: e.target.value })} />
                            <Seg value={it.size} options={[["full", "Full width"], ["half", "Half width"]]} onChange={(v) => patchItem(i, j, { size: v })} />
                            <div className="xp-dims" title="Optional: a dimension line with this label is drawn under the picture (width) and on its right (height)">
                              <label>↔ Width<input value={it.dim_w || ""} placeholder="e.g. 123.2 mm" onChange={(e) => patchItem(i, j, { dim_w: e.target.value })} /></label>
                              <label>↕ Height<input value={it.dim_h || ""} placeholder="e.g. 120.6 mm" onChange={(e) => patchItem(i, j, { dim_h: e.target.value })} /></label>
                              <span className="small muted">optional dimension lines</span>
                            </div>
                          </div>
                          <div className="xp-btns">
                            <button className="iconbtn" disabled={j === 0} onClick={() => patch(i, { items: move(items, j, -1) })} title="Move up"><ArrowUp size={14} /></button>
                            <button className="iconbtn" disabled={j === items.length - 1} onClick={() => patch(i, { items: move(items, j, 1) })} title="Move down"><ArrowDown size={14} /></button>
                            <button className="iconbtn" onClick={() => patch(i, { items: items.filter((_, k) => k !== j) })} title="Remove this picture"><Trash2 size={14} /></button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  {!items.length && <Alert kind="info">No pictures yet: this section isn't printed until it has one.</Alert>}
                  {busy === s.id
                    ? <div className="small muted row" style={{ gap: 6 }}><Loader2 size={14} className="spin" />Uploading…</div>
                    : <Drop small accept=".png,.jpg,.jpeg" onFile={(f) => upload(i, f)} label="Add a picture: drop it here or click (PNG, JPG)" />}
                </>
              )}
            </div>
          </Card>
        );
      })}

      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button className="btn" onClick={addPictures}><ImagePlus size={15} />Add a pictures section</button>
        <button className="btn" onClick={addTable}><Table2 size={15} />Add a table section</button>
      </div>
    </div>
  );
}
