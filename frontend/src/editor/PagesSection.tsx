// Editor step "Additional pages": sections after the one-page datasheet (backend core/extra_pages.py lays them out
// on A4 pages by itself, like the tables on page 1: nobody places anything by hand). Only "pictures" sections for now.
import { useState } from "react";
import { ArrowDown, ArrowUp, ImagePlus, Loader2, Plus, Trash2 } from "lucide-react";
import { api, baseName, fileUrl } from "../api";
import { Alert, Card, Drop, Field, Seg, useUI } from "../ui";
import { Mark, SecProps } from "./sections";

// dim_w / dim_h (optional): a dimension line under the picture (width) / on its right (height), labelled with this text
export type PicItem = { image: string; caption: string; size: "full" | "half"; dim_w?: string; dim_h?: string };
export type ExtraSection = { id: string; kind: "pictures"; title: string; items: PicItem[] };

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
  const patchItem = (i: number, j: number, p: Partial<PicItem>) =>
    patch(i, { items: secs[i].items.map((it, k) => (k === j ? { ...it, ...p } : it)) });

  const add = () => save([...secs, { id: `s${Date.now().toString(36)}`, kind: "pictures", title: "", items: [] }]);
  const remove = async (i: number) => {
    const s = secs[i];
    if (s.items.length && !(await confirm({ title: "Delete this section?", ok: "Delete", danger: true,
      body: <>"{s.title || "Untitled"}" and its {s.items.length} picture{s.items.length === 1 ? "" : "s"} are taken off the
        datasheet.</> }))) return;
    save(secs.filter((_, k) => k !== i));
  };
  const upload = async (i: number, f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    setBusy(secs[i].id);
    try {
      const d = await api.post<{ path: string }>(`/api/products/${encodeURIComponent(pid)}/page-image`, fd);
      const caption = f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
      patch(i, { items: [...secs[i].items, { image: d.path, caption, size: "full" }] });
    } catch (e: any) { toast(e.message, true); } finally { setBusy(null); }
  };

  return (
    <div className="stack">
      <Card title={<>Additional pages<Mark f="extra_sections" rec={rec} set={set} base={base} baseName={mainName} /></>}
        sub="Pages after the one-page datasheet: drawings, front / back / top views, 3D renders. Page 1 stays as it is.">
        <div className="small muted">
          Add a section, give it a heading (e.g. "Spatial Measurement") and add pictures with a caption ("Top View"). Optionally give a picture its width and height (e.g. "123.2 mm"): dimension lines with arrows are drawn under it and on its right. The pages
          are laid out automatically, like the tables on page 1: in order, a new page when one is full; a picture is never
          cut across two pages. Two <b>half width</b> pictures sit side by side. Every page gets the header, the footer and a
          page number. The datasheet is then available both as the single page and with all its pages. Switch the preview
          to <b>All pages</b> to see them.
        </div>
      </Card>

      {secs.map((s, i) => (
        <Card key={s.id}
          title={<span className="row" style={{ gap: 8 }}><ImagePlus size={16} />Pictures section {i + 1}</span>}
          right={<span className="row" style={{ gap: 4 }}>
            <button className="iconbtn" disabled={i === 0} onClick={() => save(move(secs, i, -1))} title="Move the section up"><ArrowUp size={15} /></button>
            <button className="iconbtn" disabled={i === secs.length - 1} onClick={() => save(move(secs, i, 1))} title="Move the section down"><ArrowDown size={15} /></button>
            <button className="iconbtn" onClick={() => remove(i)} title="Delete the section"><Trash2 size={15} /></button>
          </span>}>
          <div className="stack" style={{ gap: 10 }}>
            <Field label="Heading">
              <input value={s.title} placeholder="e.g. Spatial Measurement" onChange={(e) => patch(i, { title: e.target.value })} />
            </Field>
            {s.items.length > 0 && (
              <div className="xp-items">
                {s.items.map((it, j) => (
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
                      <button className="iconbtn" disabled={j === 0} onClick={() => patch(i, { items: move(s.items, j, -1) })} title="Move up"><ArrowUp size={14} /></button>
                      <button className="iconbtn" disabled={j === s.items.length - 1} onClick={() => patch(i, { items: move(s.items, j, 1) })} title="Move down"><ArrowDown size={14} /></button>
                      <button className="iconbtn" onClick={() => patch(i, { items: s.items.filter((_, k) => k !== j) })} title="Remove this picture"><Trash2 size={14} /></button>
                    </div>
                  </div>
                ))}
              </div>
            )}
            {!s.items.length && <Alert kind="info">No pictures yet: this section isn't printed until it has one.</Alert>}
            {busy === s.id
              ? <div className="small muted row" style={{ gap: 6 }}><Loader2 size={14} className="spin" />Uploading…</div>
              : <Drop small accept=".png,.jpg,.jpeg" onFile={(f) => upload(i, f)} label="Add a picture: drop it here or click (PNG, JPG)" />}
          </div>
        </Card>
      ))}

      <div>
        <button className="btn" onClick={add}><Plus size={15} />Add a pictures section</button>
      </div>
    </div>
  );
}
