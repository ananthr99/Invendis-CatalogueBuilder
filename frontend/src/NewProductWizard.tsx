import { useMemo, useState } from "react";
import { BookOpen, Copy, FilePlus2, Loader2, Plus, Sparkles } from "lucide-react";
import { api, masterPageUrl, Meta, ProductSummary } from "./api";
import { Alert, Drop, Field, Modal, useUI } from "./ui";

type Mode = "blank" | "copy" | "master";
const STARTS: { mode: Mode; icon: any; title: string; text: string }[] = [
  { mode: "blank", icon: FilePlus2, title: "Start from scratch", text: "Just the name, category and photo. Then fill in each section in the editor, with the datasheet preview beside it." },
  { mode: "copy", icon: Copy, title: "Copy an existing datasheet", text: "Duplicate a similar product's page — every section and setting — then rename it and change what differs." },
  { mode: "master", icon: BookOpen, title: "From a Master Catalogue page", text: "Pick the product's page in the Master Catalogue PDF; its specifications and ordering table are read from there." },
];

/** Create a datasheet for a product that isn't on the website yet. */
export function NewProductWizard({ meta, products, onClose, onCreated }:
  { meta: Meta; products: ProductSummary[]; onClose: () => void; onCreated: (id: string) => void }) {
  const { toast } = useUI();
  const [step, setStep] = useState(0);
  const [mode, setMode] = useState<Mode>("blank");
  const [f, setF] = useState({ name: "", cat: meta.categories[0] || "Router", desc: "", order: "", copy_from: "", brief: "" });
  const [image, setImage] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  // from scratch: one short screen (name, category, photo); everything else is written in the editor with the preview
  const steps = mode === "blank" ? ["Start", "Product"] : ["Start", "Basics", "Image"];
  const cur = steps[step];
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const taken = useMemo(() => new Set(products.map((p) => p.name.trim().toLowerCase())), [products]);
  const nameClash = taken.has(f.name.trim().toLowerCase());
  const brief = meta.master.briefs.find((b) => String(b.number) === f.brief);
  const canNext = cur === "Basics" || cur === "Product" ? !!f.name.trim() && (mode !== "copy" || !!f.copy_from) && (mode !== "master" || !!f.brief) : true;
  const imgPreview = useMemo(() => (image ? URL.createObjectURL(image) : ""), [image]);

  const create = async () => {
    setBusy(true);
    try {
      const payload = {
        mode, name: f.name.trim(), cat: f.cat.trim(), desc: mode === "blank" ? "" : f.desc.trim(), order: f.order ? Number(f.order) : undefined,
        copy_from: mode === "copy" ? f.copy_from : undefined, brief: mode === "master" ? Number(f.brief) : undefined,
        specs: {}, additional_specs: [], use_cases: [],
      };
      const fd = new FormData();
      fd.append("payload", JSON.stringify(payload));
      if (image) fd.append("image", image);
      const r = await api.post<{ id: string }>("/api/products", fd);
      toast(mode === "blank" ? `${f.name} created. Fill in each section on the left; the preview updates as you type.`
        : `${f.name} created — review each section, then approve & build.`);
      onCreated(r.id);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <Modal title={<span className="row" style={{ gap: 8 }}><Sparkles size={18} color="var(--brand)" />New product datasheet</span>} onClose={onClose}
      top={<div className="wsteps">{steps.map((s, i) => <div key={s} className={`wstep ${i <= step ? "done" : ""}`} title={s} />)}</div>}
      footer={<>
        <span className="small muted">Step {step + 1} of {steps.length} · {cur}</span><span className="spacer" />
        {step > 0 && <button className="btn" onClick={() => setStep(step - 1)}>Back</button>}
        {step < steps.length - 1
          ? <button className="btn primary" disabled={!canNext} onClick={() => setStep(step + 1)}>Continue</button>
          : <button className="btn success" disabled={busy || !f.name.trim()} onClick={create}>{busy ? <Loader2 size={15} className="spin" /> : <Plus size={15} />}{mode === "blank" ? "Create & open editor" : "Create datasheet"}</button>}
      </>}>

      {cur === "Start" && <>
        <div className="muted">How would you like to start? Whichever you choose, you'll review and fine-tune every section in the editor before approving.</div>
        <div className="starts">
          {STARTS.map((s) => (
            <button key={s.mode} className={`start ${mode === s.mode ? "on" : ""}`} onClick={() => setMode(s.mode)} disabled={s.mode === "master" && !meta.master.exists}>
              <div className="ic"><s.icon size={20} /></div><b>{s.title}</b><span>{s.text}</span>
            </button>
          ))}
        </div>
      </>}

      {cur === "Product" && <>
        <div className="muted">Name the product and add its photo. You'll write the description, specifications, use cases and the rest in the editor, with the datasheet preview beside it.</div>
        <div className="grid2">
          <Field label="Product name *" hint={nameClash ? <span style={{ color: "var(--warn)" }}>A product with this name already exists.</span> : "Shown as the title of the datasheet page."}>
            <input className="input" autoFocus value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. RX-500 Industrial Router" />
          </Field>
          <Field label="Category" hint="Pick one or type a new one. Sets the header label and the default compliance marks.">
            <input className="input" list="cats" value={f.cat} onChange={(e) => set("cat", e.target.value)} />
            <datalist id="cats">{meta.categories.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
        </div>
        <Field label="Product image" hint="Optional: webp, png or jpg. You can add or change it later in the editor (Sources).">
          <div className="row" style={{ alignItems: "stretch" }}>
            <div style={{ flex: 1 }}><Drop accept=".webp,.png,.jpg,.jpeg" onFile={setImage} label={image ? <b>{image.name}</b> : "Drop a product image here or click to choose"} /></div>
            {image && <div className="stack" style={{ justifyItems: "center" }}>
              <img src={imgPreview} alt="" style={{ height: 130, maxWidth: 200, objectFit: "contain", border: "1px solid var(--line)", borderRadius: 8 }} />
              <button className="btn sm danger" onClick={() => setImage(null)}>Remove</button>
            </div>}
          </div>
        </Field>
      </>}

      {cur === "Basics" && <>
        {mode === "copy" && <Field label="Copy from" hint="The new datasheet starts as an exact copy of this product's current version.">
          <select className="select" value={f.copy_from} onChange={(e) => { set("copy_from", e.target.value); const p = products.find((x) => x.id === e.target.value); if (p) set("cat", p.cat); }}>
            <option value="">Choose a product…</option>
            {products.map((p) => <option key={p.id} value={p.id}>{p.name} · {p.cat}</option>)}
          </select>
        </Field>}
        {mode === "master" && <div className="grid2" style={{ gridTemplateColumns: "1fr 220px", alignItems: "start" }}>
          <Field label="Master Catalogue page" hint={brief ? `Detailed page: p.${brief.detailed || "— none"}` : "The product's brief page."}>
            <select className="select" value={f.brief} onChange={(e) => { set("brief", e.target.value); const b = meta.master.briefs.find((x) => String(x.number) === e.target.value); if (b && !f.name) set("name", b.title); }}>
              <option value="">Choose a page…</option>
              {meta.master.briefs.map((b) => <option key={b.number} value={b.number}>p.{b.number} · {b.title}</option>)}
            </select>
          </Field>
          {brief && <img className="mc-thumb" src={masterPageUrl(brief.number)} alt="" />}
        </div>}
        <div className="grid2">
          <Field label="Product name *" hint={nameClash ? <span style={{ color: "var(--warn)" }}>A product with this name already exists.</span> : "Shown as the title of the datasheet page."}>
            <input className="input" autoFocus value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. RX-500 Industrial Router" />
          </Field>
          <Field label="Category" hint="Sets the header label, which tiles are generated and the default compliance marks.">
            <input className="input" list="cats" value={f.cat} onChange={(e) => set("cat", e.target.value)} />
            <datalist id="cats">{meta.categories.map((c) => <option key={c} value={c} />)}</datalist>
          </Field>
        </div>
        <Field label={mode === "copy" ? "Description (leave empty to keep the copied one)" : "Description"} hint={`${f.desc.length} characters — about 350 fits the hero area comfortably.`}>
          <textarea className="textarea" rows={4} value={f.desc} onChange={(e) => set("desc", e.target.value)} placeholder="One or two sentences on what the product is and who it's for." />
        </Field>
        <Field label="Position (optional)" hint="Its place within its category in the Master Catalogue. Leave empty to add it at the end." style={{ maxWidth: 260 }}>
          <input className="input" type="number" min={0} value={f.order} onChange={(e) => set("order", e.target.value)} />
        </Field>
      </>}

      {cur === "Image" && <>
        <div className="muted">Add a product photo for the hero area (optional — you can add or change it later in <b>Sources</b>).{mode === "copy" && " Leave empty to keep the copied product's image."}</div>
        <div className="row" style={{ alignItems: "stretch" }}>
          <div style={{ flex: 1 }}><Drop accept=".webp,.png,.jpg,.jpeg" onFile={setImage} label={image ? <b>{image.name}</b> : "Drop a product image here or click to choose (webp, png, jpg)"} /></div>
          {image && <div className="stack" style={{ justifyItems: "center" }}>
            <img src={imgPreview} alt="" style={{ height: 130, maxWidth: 200, objectFit: "contain", border: "1px solid var(--line)", borderRadius: 8 }} />
            <button className="btn sm danger" onClick={() => setImage(null)}>Remove</button>
          </div>}
        </div>
        <Alert kind="ok">Ready. <b>{f.name}</b> will open in the editor as a draft — check each section, then approve & build the PDF and Word files.</Alert>
      </>}
    </Modal>
  );
}
