import { useEffect, useState } from "react";
import { ArrowRightLeft, FileJson, FileText, Plus, RotateCcw, Trash2, Wand2 } from "lucide-react";
import { api, baseName, fileUrl, masterPageUrl, Meta, Rec } from "../api";
import { TableEditor, Col } from "../components/TableEditor";
import { same } from "./inherit";
import { LogoLibrary } from "../components/LogoLibrary";
import { Alert, Card, Drop, Field, Seg, useUI } from "../ui";

export type SecProps = {
  rec: Rec;
  set: (patch: Partial<Rec> | ((r: Rec) => Rec)) => void;
  meta: Meta;
  pid: string;
  cat: string;
  refreshMeta: () => void;
  replaceRecord: (r: Rec, saved?: boolean) => void;
  base?: Rec | null;   // a variant datasheet: its main product's record, to show what is changed
  baseName?: string;   // … and the main product's name
};

/** On a variant: "changed · use RTSXX's" next to a field label when the field differs from the main product. */
function Mark({ f, rec, set, base, baseName }: { f: string } & Pick<SecProps, "rec" | "set" | "base" | "baseName">) {
  if (!base || same(rec[f], base[f])) return null;
  return (
    <span className="inh-mark">
      changed ·{" "}
      <button type="button" onClick={() => set({ [f]: JSON.parse(JSON.stringify(base[f] ?? null)) })}
        title={`Use ${baseName || "the main product"}'s value again`}>use {baseName || "main product"}'s</button>
    </span>
  );
}

const kvCols: Col[] = [
  { key: "show", label: "Show", type: "bool", width: 56 },
  { key: "key", label: "Specification", width: "34%" },
  { key: "value", label: "Value", type: "long" },
];

// ------------------------------------------------------------------ 1. Sources
export function SourcesSection({ rec, set, meta, pid, replaceRecord, base, baseName: mainName }: SecProps) {
  const { toast, confirm } = useUI();
  const isVariant = !!rec.variant_of;
  const src = rec.sources || {};
  const mc = meta.master;
  const [brief, setBrief] = useState<number | null>(src.brief_page ?? null);
  const [detailed, setDetailed] = useState<number>(src.detailed_page || 0);
  const [images, setImages] = useState<{ path: string; name: string }[]>([]);
  useEffect(() => { setBrief(src.brief_page ?? null); setDetailed(src.detailed_page || 0); }, [src.brief_page, src.detailed_page]);
  useEffect(() => { api.get(`/api/products/${pid}/images`).then((d) => setImages(d.images)); }, [pid]);

  const imgs = [...images];
  if (rec.image && !imgs.some((i) => i.path === rec.image)) imgs.unshift({ path: rec.image, name: baseName(rec.image) });
  const linked = brief ? mc.briefs.find((b) => b.number === brief)?.detailed : null;

  const choose = async (i: number, choice: "json" | "pdf") => {
    try { replaceRecord(await api.post("/api/records/apply-conflict", { record: rec, index: i, choice })); }
    catch (e: any) { toast(e.message, true); }
  };
  const reimport = async () => {
    if (!(await confirm({ title: "Re-import from these pages?", body: "The record is rebuilt from the chosen Master Catalogue pages. Your edits are discarded.", ok: "Re-import", danger: true }))) return;
    try { const d = await api.post(`/api/products/${pid}/reimport`, { brief, detailed }); replaceRecord(d.record, true); toast("Re-imported from the Master Catalogue."); }
    catch (e: any) { toast(e.message, true); }
  };
  const upload = async (f: File) => {
    const fd = new FormData(); fd.append("file", f);
    try { const d = await api.post(`/api/products/${pid}/image`, fd); set({ image: d.path }); setImages((x) => x.some((i) => i.path === d.path) ? x : [...x, { path: d.path, name: baseName(d.path) }]); toast("Image uploaded."); }
    catch (e: any) { toast(e.message, true); }
  };
  const discard = async () => {
    if (!(await confirm(isVariant
      ? { title: "Discard your edits?", body: `This variant goes back to its last approved version, or to ${mainName || "the main product"}'s datasheet with this variant's own details.`, ok: "Discard edits", danger: true }
      : { title: "Discard your edits?", body: "The draft is deleted and the datasheet is rebuilt from the website JSON, the Master Catalogue and the image.", ok: "Discard edits", danger: true }))) return;
    const d = await api.post(`/api/products/${pid}/discard`);
    replaceRecord(d.record, true);
    toast(isVariant ? "Edits discarded." : "Rebuilt from sources.");
  };

  const prefill = async () => {
    if (!(await confirm({ title: `Fill in from ${rec.name}'s details?`, body: "The title, subtitle, cellular and Wi-Fi tiles, highlights and rows are set from this variant's row. Your other changes stay. You can undo any part with “use " + (mainName || "the main product") + "'s”.", ok: "Fill in" }))) return;
    try {
      const d = await api.post(`/api/products/${pid}/prefill`, { record: rec });
      replaceRecord(d.record);
      toast(`Filled in from ${rec.name}'s details. Check each step.`);
    } catch (e: any) { toast(e.message, true); }
  };

  if (isVariant)
    return (
      <div className="stack">
        <Card title={`Inherits from ${mainName}`}>
          <div className="stack" style={{ gap: 8 }}>
            <div className="small">
              This variant datasheet is built on <b>{mainName}</b>'s {base?.approved_at ? "approved " : ""}datasheet.
              Change anything in the steps; everything you don't change follows {mainName}, including its later
              approved changes. Changed steps are marked <span className="step-mark">✎</span> in the step bar.
            </div>
            <div className="small muted">
              The sources (website JSON and Master Catalogue pages) and their differences are managed on {mainName}.
            </div>
            <div><a className="btn sm" href={`#/p/${encodeURIComponent(rec.variant_of)}`}>Open {mainName}</a></div>
          </div>
        </Card>
        <Card title={`Fill in from ${rec.name}'s details`}
          sub={`Uses this variant's row in ${mainName}'s variants table (Cellular, Wi-Fi, 4G/5G, modems, RS485, RS232, PoE, DIO).`}>
          <div className="stack" style={{ gap: 8 }}>
            <div className="small">
              Sets the title and subtitle, the red label ("{mainName} SERIES"), the cellular and Wi-Fi spec tiles and
              highlights, and the matching hardware and software rows. A variant datasheet has no ordering
              information: its part number is the title.
              New variant datasheets start this way; use it again after changing {mainName}, or to start over.
              Everything else stays as it is, and you can change the result.
            </div>
            <div>
              <button className="btn" onClick={prefill}><Wand2 size={15} />Fill in from {rec.name}'s details</button>
            </div>
          </div>
        </Card>
        <Card title={<>Product image<Mark f="image" rec={rec} set={set} base={base} baseName={mainName} /></>}
          sub="Pick a different picture if this variant looks different (for example other antennas).">
          <div className="stack">
            {imgs.length > 0 ? <div className="thumbs">
              {imgs.map((i) => (
                <button key={i.path} className={`thumb ${rec.image === i.path ? "on" : ""}`} onClick={() => set({ image: i.path })}>
                  <img src={fileUrl(i.path)} alt="" /><span>{i.name}</span>
                </button>
              ))}
            </div> : <Alert kind="warn">No image found. Upload one below.</Alert>}
            <Drop accept=".webp,.png,.jpg,.jpeg" onFile={upload} label="Upload a picture for this variant — drop it here or click (webp, png, jpg)" />
          </div>
        </Card>
        <div><button className="btn danger" onClick={discard}><RotateCcw size={15} />Discard my edits</button></div>
      </div>
    );

  return (
    <div className="stack">
      {(src.brief_page || rec.conflicts?.length > 0) && <Card title="Website JSON vs Master Catalogue" sub={rec.conflicts?.length ? "These values differ between the two sources. Pick the one to use for each — the page can't be approved until all are chosen." : undefined}>
        {!rec.conflicts?.length ? <Alert kind="ok">No differences between the website JSON and the Master Catalogue for the compared fields.</Alert> :
          <div className="stack">
            {rec.conflicts.map((c: any, i: number) => (
              <div key={i} className={`conflict ${c.choice ? "" : "todo"}`}>
                <b>{c.field}</b>{!c.choice && <span className="note" style={{ marginLeft: 8 }}>choose one</span>}
                <div className="conflict-opts">
                  {(["json", "pdf"] as const).map((o) => (
                    <button key={o} className={`copt ${c.choice === o ? "on" : ""}`} onClick={() => choose(i, o)}>
                      <span className="lbl">{o === "json" ? <FileJson size={13} /> : <FileText size={13} />}{o === "json" ? "Website JSON" : "Master PDF"}{c.choice === o ? " · in use" : ""}</span>
                      <span>{c[o]}</span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>}
      </Card>}

      <Card title="Master Catalogue pages" sub="The brief and detailed pages this product's specifications are read from.">
        {!mc.exists ? <Alert kind="err">Master Catalogue PDF not found — set <code>paths.master_pdf</code> in config.yaml.</Alert> :
          <div className="stack">
            <div className="row" style={{ alignItems: "flex-end" }}>
              <Field label="Brief page" style={{ flex: 2, minWidth: 220 }}>
                <select className="select" value={brief ?? ""} onChange={(e) => setBrief(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">— none —</option>
                  {mc.briefs.map((b) => <option key={b.number} value={b.number}>p.{b.number} · {b.title}</option>)}
                </select>
              </Field>
              <Field label="Detailed page (0 = none)" style={{ width: 170 }}>
                <input className="input" type="number" min={0} max={mc.pages} value={detailed} onChange={(e) => setDetailed(Math.max(0, Math.min(mc.pages, Number(e.target.value) || 0)))} />
              </Field>
              <button className="btn" onClick={reimport} title="Rebuilds the record from these pages; your edits are discarded."><RotateCcw size={15} />Re-import</button>
            </div>
            {brief !== (src.brief_page ?? null) && brief && <div className="small muted">Linked detailed page for p.{brief}: p.{linked || "—"}</div>}
            {brief && <div className="row" style={{ alignItems: "flex-start" }}>
              <img className="mc-thumb" style={{ width: 200 }} src={masterPageUrl(brief)} alt="" />
              {(detailed || linked) ? <img className="mc-thumb" style={{ width: 200 }} src={masterPageUrl((detailed || linked)!)} alt="" /> : null}
            </div>}
          </div>}
      </Card>

      <Card title="Product image" sub="Shown in the hero area. White borders are trimmed automatically.">
        <div className="stack">
          {imgs.length > 0 ? <div className="thumbs">
            {imgs.map((i) => (
              <button key={i.path} className={`thumb ${rec.image === i.path ? "on" : ""}`} onClick={() => set({ image: i.path })}>
                <img src={fileUrl(i.path)} alt="" /><span>{i.name}</span>
              </button>
            ))}
          </div> : <Alert kind="warn">No image found for this product. Upload one below.</Alert>}
          <Drop accept=".webp,.png,.jpg,.jpeg" onFile={upload} label="Upload a different image — drop it here or click (webp, png, jpg)" />
        </div>
      </Card>

      <div><button className="btn danger" onClick={discard}><RotateCcw size={15} />Discard my edits and rebuild from sources</button></div>
    </div>
  );
}

// ------------------------------------------------------------------ 2. Header
export function HeaderSection({ rec, set, base, baseName }: SecProps) {
  const eb = rec.eyebrow || [];
  const setEb = (i: number, v: string) => {
    const e = [eb[0] || "", eb[1] || ""]; e[i] = v.toUpperCase();
    set({ eyebrow: e.filter(Boolean) });
  };
  const len = (rec.description || "").length;
  const m = (f: string) => <Mark f={f} rec={rec} set={set} base={base} baseName={baseName} />;
  return (
    <Card title="Header" sub="The top of the page: name, red labels, header bar and the description beside the image.">
      <div className="stack">
        <div className="grid2">
          <Field label={<>Product name{m("name")}</>}><input className="input" value={rec.name} onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label={<>Subtitle (under the name){m("subtitle")}</>}><input className="input" value={rec.subtitle} onChange={(e) => set({ subtitle: e.target.value })} /></Field>
          <Field label={<>Header bar title{m("bar_title")}</>}><input className="input" value={rec.bar_title} onChange={(e) => set({ bar_title: e.target.value })} /></Field>
          <Field label={<>Category shown in header bar{m("category_plural")}</>}><input className="input" value={rec.category_plural} onChange={(e) => set({ category_plural: e.target.value })} /></Field>
        </div>
        <div className="grid3" style={{ gridTemplateColumns: "2fr 2fr 1fr" }}>
          <Field label={<>Eyebrow (red label) 1{m("eyebrow")}</>}><input className="input" value={eb[0] || ""} onChange={(e) => setEb(0, e.target.value)} /></Field>
          <Field label="Eyebrow 2"><input className="input" value={eb[1] || ""} onChange={(e) => setEb(1, e.target.value)} /></Field>
          <Field label={<>Position{m("order")}</>} hint="Its place within its category in the full Master Catalogue. Page numbers are given when a catalogue is built; this product's own PDF/Word has none."><input className="input" type="number" min={0} max={999} value={rec.order || 0} onChange={(e) => set({ order: Number(e.target.value) || 0 })} /></Field>
        </div>
        <Field label={<>Description{m("description")}</>} hint={<span style={{ color: len > 420 ? "var(--warn)" : undefined }}>{len} characters — about 350 fits the hero area comfortably.
          {base && same(rec.description, base.description) && <b style={{ color: "var(--warn)" }}> This is {baseName}'s description: check it fits {rec.name} (for example cellular or Wi-Fi it doesn't have).</b>}</span>}>
          <textarea className="textarea" rows={6} value={rec.description} onChange={(e) => set({ description: e.target.value })} />
        </Field>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ 3. Tiles & highlights
export function TilesSection({ rec, set, meta, refreshMeta, base, baseName }: SecProps) {
  return (
    <div className="stack">
      <Card title="Spec tiles" sub="The strip under the hero — 5 recommended.">
        <TableEditor rows={rec.tiles || []} onChange={(tiles) => set({ tiles })} addLabel="Add tile"
          baseRows={base?.tiles} baseName={baseName}
          cols={[{ key: "icon", label: "Symbol", type: "icon", icons: meta.icons.tile, logos: meta.logos, width: 170 },
            { key: "value", label: "Value", placeholder: "e.g. 512 MB" }, { key: "label", label: "Label", placeholder: "e.g. DDR4 RAM" }]} />
        {(rec.tiles || []).length > 5 && <div style={{ marginTop: 10 }}><Alert kind="warn">More than 5 tiles will be cramped.</Alert></div>}
      </Card>
      <Card title="Highlights" sub="Right of the hero — up to 4.">
        <TableEditor rows={rec.badges || []} onChange={(badges) => set({ badges })} addLabel="Add highlight"
          baseRows={base?.badges} rowKey="label" baseName={baseName}
          cols={[{ key: "icon", label: "Symbol", type: "icon", icons: meta.icons.badge, logos: meta.logos, width: 170 },
            { key: "label", label: "Label", placeholder: "e.g. Fanless Design" }]} />
        {(rec.badges || []).length > 4 && <div style={{ marginTop: 10 }}><Alert kind="warn">Only 4 highlights fit the space beside the description.</Alert></div>}
      </Card>
      <LogoLibrary logos={meta.logos} onChanged={refreshMeta} />
    </div>
  );
}

// ------------------------------------------------------------------ 4/5/6. Hardware, Software, Management Function
// Software rows can be moved to Management Function (CLI, Telnet, SSH, SNMP, Web, RMON …) and back, one click a row.
const MOVE_TO: Record<string, { field: string; label: string } | undefined> = {
  software: { field: "management", label: "Management Function" },
  management: { field: "software", label: "Software" },
};
export function KvSection({ rec, set, field, title, base, baseName }: SecProps & { field: "hardware" | "software" | "management"; title: string }) {
  const to = MOVE_TO[field];
  const sub = field === "management"
    ? <>Management features (CLI, Telnet, SSH, SNMP, Web, RMON …), shown on the page as <b>Management Function</b> under Software.
        Move rows here from the <b>Software</b> step with <ArrowRightLeft size={12} style={{ verticalAlign: -1 }} />, or add them below.
        A value can have several lines. Empty: the section is left off the page.</>
    : field === "software"
      ? <>Switch a row off to leave it off the page. Use the arrows to reorder, or add rows at the bottom.
          <ArrowRightLeft size={12} style={{ verticalAlign: -1, marginLeft: 4 }} /> moves a row to <b>Management Function</b>.</>
      : "Switch a row off to leave it off the page. Use the arrows to reorder, or add rows at the bottom.";
  return (
    <Card title={title} sub={sub}>
      <TableEditor rows={rec[field] || []} onChange={(rows) => set({ [field]: rows })} cols={kvCols} addLabel="Add specification"
        baseRows={base?.[field]} rowKey="key" baseName={baseName}
        moveTo={to && { label: to.label, onMove: (row) => set((r) => ({ ...r, [to.field]: [...(r[to.field] || []), row] })) }} />
    </Card>
  );
}

// ------------------------------------------------------------------ 6. Ordering
export function OrderingSection({ rec, set, pid }: SecProps) {
  const { toast, confirm } = useUI();
  const o = rec.ordering || { headers: [], rows: [] };
  const headers: string[] = o.headers || [];
  const [hdrText, setHdrText] = useState(headers.join(", "));
  useEffect(() => setHdrText(headers.join(", ")), [headers.join("\u0001")]);
  const hasImg = !!rec.ordering_image;
  const mode = rec.ordering_mode || ((o.rows || []).length ? "table" : "image");

  const applyHeaders = () => {
    const nh = hdrText.split(",").map((h) => h.trim()).filter(Boolean);
    if (JSON.stringify(nh) === JSON.stringify(headers)) return;
    set({ ordering: { headers: nh, rows: (o.rows || []).map((r: string[]) => [...r, ...Array(nh.length).fill("")].slice(0, nh.length)) } });
  };
  const load = async (which: "json" | "pdf") => {
    const t = which === "json" ? rec._json_ordering : rec._pdf_ordering;
    if ((o.rows || []).length && !(await confirm({ title: `Replace the table with the ${which === "json" ? "website JSON" : "Master PDF"} table?`, ok: "Replace" }))) return;
    set({ ordering: JSON.parse(JSON.stringify(t || { headers: [], rows: [] })) });
  };
  const upload = async (f: File) => {
    const fd = new FormData(); fd.append("file", f);
    try { const d = await api.post(`/api/products/${pid}/ordering-image`, fd); set({ ordering_image: d.path, ordering_mode: "image" }); toast("Ordering image uploaded."); }
    catch (e: any) { toast(e.message, true); }
  };
  const cols: Col[] = headers.map((h, i) => ({ key: `c${i}`, label: h }));
  const rowsObj = (o.rows || []).map((r: string[]) => Object.fromEntries(headers.map((_, i) => [`c${i}`, r[i] ?? ""])));
  const jsonN = (rec._json_ordering?.rows || []).length, pdfN = (rec._pdf_ordering?.rows || []).length;

  return (
    <div className="stack">
      <Card title="Ordering image" sub="Optional: an image used in place of the table, e.g. for products without one.">
        <div className="stack">
          {hasImg && <div className="row" style={{ alignItems: "flex-start" }}>
            <img src={fileUrl(rec.ordering_image)} alt="" style={{ width: 220, border: "1px solid var(--line)", borderRadius: 8 }} />
            <div className="stack">
              <Field label="Show on the page"><Seg value={mode} options={[["table", "Ordering table"], ["image", "Ordering image"]]} onChange={(v) => set({ ordering_mode: v })} /></Field>
              <button className="btn danger sm" onClick={() => set((r) => { const n = { ...r }; delete n.ordering_image; delete n.ordering_mode; return n; })}><Trash2 size={14} />Remove image</button>
            </div>
          </div>}
          <Drop small accept=".png,.jpg,.jpeg,.webp" onFile={upload} label={hasImg ? "Replace the ordering image" : "Upload an ordering image (png, jpg, webp)"} />
        </div>
      </Card>
      <Card title="Ordering table" sub="Use ✓ for included and — for not included. The last column is shown as the part number.">
        <div className="stack">
          <div className="row" style={{ alignItems: "flex-end" }}>
            <Field label="Table columns (comma-separated)" style={{ flex: 1, minWidth: 260 }} hint="Press Enter or click away to apply.">
              <input className="input" value={hdrText} onChange={(e) => setHdrText(e.target.value)} onBlur={applyHeaders} onKeyDown={(e) => e.key === "Enter" && applyHeaders()} />
            </Field>
            <div className="field"><label>Load table from</label><div className="row">
              <button className="btn sm" disabled={!jsonN} onClick={() => load("json")}><FileJson size={14} />Website JSON ({jsonN})</button>
              <button className="btn sm" disabled={!pdfN} onClick={() => load("pdf")}><FileText size={14} />Master PDF ({pdfN})</button>
            </div></div>
          </div>
          {headers.length ? <TableEditor cols={cols} rows={rowsObj} addLabel="Add variant"
            onChange={(rows) => set({ ordering: { headers, rows: rows.map((r) => headers.map((_, i) => r[`c${i}`] ?? "")) } })} />
            : !hasImg && <Alert kind="info">No ordering table — the section is hidden. Type column names above, load a table, or upload an image.</Alert>}
        </div>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ 7. Physical & use cases
export function PhysicalSection({ rec, set, base, baseName }: SecProps) {
  const missing = (rec.use_cases || []).some((u: any) => !u.desc);
  return (
    <div className="stack">
      <Card title="Physical specifications"><TableEditor rows={rec.physical || []} onChange={(physical) => set({ physical })} cols={kvCols} addLabel="Add specification"
        baseRows={base?.physical} rowKey="key" baseName={baseName} /></Card>
      <Card title="Use cases" sub="Typical applications shown on the page.">
        <TableEditor rows={rec.use_cases || []} onChange={(use_cases) => set({ use_cases })} addLabel="Add use case"
          baseRows={base?.use_cases} rowKey="title" baseName={baseName}
          cols={[{ key: "title", label: "Title", width: "36%" }, { key: "desc", label: "One-line description", type: "long" }]} />
        {missing && <div className="small muted" style={{ marginTop: 10 }}>💡 Use cases without a description show as a title only. Descriptions you approve are remembered and pre-filled for other products with the same use case.</div>}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------ 8. Compliance
export function ComplianceSection({ rec, set, meta, cat, refreshMeta, base, baseName }: SecProps) {
  const { confirm } = useUI();
  const [pick, setPick] = useState("");
  const add = async () => {
    const row = await api.post("/api/compliance/preset-row", { key: pick, ip: rec.ip_rating || "" });
    set((r) => ({ ...r, compliance: [...(r.compliance || []), row] }));
    setPick("");
  };
  const reset = async () => {
    if (!(await confirm({ title: "Reset to the default marks?", body: "Replaces this product's marks with the default set from config.yaml (default_compliance, or the category's own list).", ok: "Reset" }))) return;
    set({ compliance: await api.post("/api/compliance/defaults", { cat, ip: rec.ip_rating || "" }) });
  };
  return (
    <div className="stack">
      <Card title="Compliance marks" sub="Switch a mark off to hide it on this product. Marks with an empty label show the logo alone. BIS / TEC / UL use a generic certificate symbol until you upload their official logo below.">
        <div className="stack">
          <TableEditor rows={rec.compliance || []} onChange={(compliance) => set({ compliance })} addLabel="Add mark"
            baseRows={base?.compliance} rowKey="icon" baseName={baseName}
            cols={[{ key: "show", label: "Show", type: "bool", width: 56 },
              { key: "icon", label: "Symbol", type: "icon", icons: meta.icons.compliance, logos: meta.logos, width: 190 },
              { key: "label", label: "Label" }]} />
          <div className="row">
            <select className="select" style={{ width: 240 }} value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Add a ready-made mark…</option>
              {Object.entries(meta.presets).map(([k, p]) => <option key={k} value={k}>{p.name}</option>)}
            </select>
            <button className="btn" disabled={!pick} onClick={add}><Plus size={15} />Add</button>
            <span style={{ flex: 1 }} />
            <button className="btn" onClick={reset}><RotateCcw size={15} />Reset to the default marks</button>
          </div>
        </div>
      </Card>
      <LogoLibrary logos={meta.logos} onChanged={refreshMeta} />
    </div>
  );
}

// ------------------------------------------------------------------ 9. Footer
export function FooterSection({ rec, set, meta, pid }: SecProps) {
  const shared = meta.shared_footer;
  const eff = (r: Rec) => ({ ...shared, ...(r.footer || {}) });
  const [vals, setVals] = useState<Record<string, string>>(eff(rec));
  useEffect(() => setVals(eff(rec)), [pid, JSON.stringify(shared)]);       // eslint-disable-line
  const change = (f: string, v: string) => {
    const next = { ...vals, [f]: v };
    setVals(next);
    const over: Record<string, string> = {};
    for (const k of Object.keys(meta.footer_fields)) if ((next[k] ?? "").trim() !== (shared[k] ?? "").trim()) over[k] = (next[k] ?? "").trim();
    set((r) => { const n = { ...r }; if (Object.keys(over).length) n.footer = over; else delete n.footer; return n; });
  };
  const custom = rec.footer || {};
  return (
    <Card title="Footer" sub="Pre-filled with the shared footer (edit that under Settings). Change a field to override it for this product only; changed fields are marked ✎."
      right={Object.keys(custom).length ? <button className="btn sm" onClick={() => { setVals({ ...shared }); set((r) => { const n = { ...r }; delete n.footer; return n; }); }}><RotateCcw size={14} />Use shared footer</button> : null}>
      <div className="grid2">
        {Object.entries(meta.footer_fields).map(([f, label]) => (
          <Field key={f} label={<>{label}{f in custom && <span className="custom-mark" title={`Custom for this product. Shared value: ${shared[f] || "(empty)"}`}>✎</span>}</>}
            hint={f in custom ? `Shared: ${shared[f] || "(empty)"}` : undefined}>
            <input className="input" value={vals[f] ?? ""} onChange={(e) => change(f, e.target.value)} />
          </Field>
        ))}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ 10. Page layout
export function LayoutSection({ rec, set, meta }: SecProps) {
  const pins = rec.placement || {};
  const setPin = (m: string, v: string) => {
    const n = { ...pins, [m]: v };
    if (v === "auto") delete n[m];
    set((r) => { const x = { ...r }; if (Object.keys(n).length) x.placement = n; else delete x.placement; return x; });
  };
  const d = Math.min(1, Math.max(0.8, Math.round(Number(rec.density || 1) * 100) / 100));
  return (
    <div className="stack">
      <Card title="Section placement" sub="Hardware is always top-left and Software top-right. On Auto, the other sections move between the columns so the page fits one A4 sheet before any text is made smaller. Pin a section to keep it on one side.">
        <div className="grid4">
          {meta.movable.map((m) => (
            <Field key={m} label={meta.section_names[m]}>
              <select className="select" value={pins[m] || "auto"} onChange={(e) => setPin(m, e.target.value)}>
                {["auto", "left", "right"].map((v) => <option key={v} value={v}>{v === "auto" ? "Auto" : `${v[0].toUpperCase()}${v.slice(1)}${meta.default_side[m] === v ? " (default)" : ""}`}</option>)}
              </select>
            </Field>
          ))}
        </div>
      </Card>
      <Card title="Text size" sub={`Starting size of the specification tables. If the page still overflows after re-arranging, it is reduced automatically (down to ${Math.round(meta.min_density * 100)}%).`}>
        <div className="row">
          <input type="range" min={0.8} max={1} step={0.02} value={d} style={{ flex: 1, accentColor: "var(--brand)" }} onChange={(e) => set({ density: Number(e.target.value) })} />
          <b style={{ width: 48, textAlign: "right" }}>{Math.round(d * 100)}%</b>
        </div>
      </Card>
    </div>
  );
}
