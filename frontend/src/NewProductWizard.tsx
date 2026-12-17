import { useMemo, useState } from "react";
import { BookOpen, Copy, FilePlus2, Loader2, Plus, Sparkles, Trash2 } from "lucide-react";
import { api, masterPageUrl, Meta, ProductSummary } from "./api";
import { Alert, Drop, Field, Modal, useUI } from "./ui";

type Mode = "blank" | "copy" | "master";
const STARTS: { mode: Mode; icon: any; title: string; text: string }[] = [
  { mode: "blank", icon: FilePlus2, title: "Start from scratch", text: "Type the product's key specs. The spec tiles, highlights, hardware table and compliance marks are filled in for you." },
  { mode: "copy", icon: Copy, title: "Copy an existing catalogue", text: "Duplicate a similar product's page — every section and setting — then rename it and change what differs." },
  { mode: "master", icon: BookOpen, title: "From a Master Catalogue page", text: "Pick the product's page in the Master Catalogue PDF; its specifications and ordering table are read from there." },
];
const PLACEHOLDERS: Record<string, string> = {
  cpu: "e.g. MT7981 Dual-core 1.3 GHz", ram: "e.g. 512 MB DDR4", storage: "e.g. 8 GB eMMC", cell: "e.g. Dual 4G LTE Cat 4 modem",
  cellular_gen: "4G or 5G", wifi: "e.g. Wi-Fi 6", ports: "number of Ethernet ports, e.g. 4", rs485: "e.g. 1x RS485",
  rs232: "e.g. 1x RS232", power: "e.g. 9-36 VDC", os: "e.g. OpenWrt based InvOS", housing: "e.g. Metal, DIN-rail",
  dims: "e.g. 120 × 30 × 100 mm", weight: "e.g. 450 g", op_temp: "e.g. -20 ~ 70°C", ip: "e.g. IP40",
};

/** Create a catalogue for a product that isn't on the website yet. */
export function NewProductWizard({ meta, products, onClose, onCreated }:
  { meta: Meta; products: ProductSummary[]; onClose: () => void; onCreated: (id: string) => void }) {
  const { toast } = useUI();
  const [step, setStep] = useState(0);
  const [mode, setMode] = useState<Mode>("blank");
  const [f, setF] = useState({ name: "", cat: meta.categories[0] || "Router", desc: "", order: "", copy_from: "", brief: "" });
  const [specs, setSpecs] = useState<Record<string, string>>({});
  const [extra, setExtra] = useState<{ k: string; v: string }[]>([]);
  const [useCases, setUseCases] = useState<string[]>([""]);
  const [image, setImage] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const steps = mode === "blank" ? ["Start", "Basics", "Key specs", "Image"] : ["Start", "Basics", "Image"];
  const cur = steps[step];
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  const taken = useMemo(() => new Set(products.map((p) => p.name.trim().toLowerCase())), [products]);
  const nameClash = taken.has(f.name.trim().toLowerCase());
  const brief = meta.master.briefs.find((b) => String(b.number) === f.brief);
  const canNext = cur === "Basics" ? !!f.name.trim() && (mode !== "copy" || !!f.copy_from) && (mode !== "master" || !!f.brief) : true;
  const imgPreview = useMemo(() => (image ? URL.createObjectURL(image) : ""), [image]);

  const create = async () => {
    setBusy(true);
    try {
      const payload = {
        mode, name: f.name.trim(), cat: f.cat.trim(), desc: f.desc.trim(), order: f.order ? Number(f.order) : undefined,
        copy_from: mode === "copy" ? f.copy_from : undefined, brief: mode === "master" ? Number(f.brief) : undefined,
        specs: mode === "blank" ? specs : {}, additional_specs: mode === "blank" ? extra : [],
        use_cases: mode === "blank" ? useCases.filter((u) => u.trim()) : [],
      };
      const fd = new FormData();
      fd.append("payload", JSON.stringify(payload));
      if (image) fd.append("image", image);
      const r = await api.post<{ id: string }>("/api/products", fd);
      toast(`${f.name} created — review each section, then approve & build.`);
      onCreated(r.id);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <Modal title={<span className="row" style={{ gap: 8 }}><Sparkles size={18} color="var(--brand)" />New product catalogue</span>} onClose={onClose}
      top={<div className="wsteps">{steps.map((s, i) => <div key={s} className={`wstep ${i <= step ? "done" : ""}`} title={s} />)}</div>}
      footer={<>
        <span className="small muted">Step {step + 1} of {steps.length} · {cur}</span><span className="spacer" />
        {step > 0 && <button className="btn" onClick={() => setStep(step - 1)}>Back</button>}
        {step < steps.length - 1
          ? <button className="btn primary" disabled={!canNext} onClick={() => setStep(step + 1)}>Continue</button>
          : <button className="btn success" disabled={busy || !f.name.trim()} onClick={create}>{busy ? <Loader2 size={15} className="spin" /> : <Plus size={15} />}Create catalogue</button>}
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

      {cur === "Basics" && <>
        {mode === "copy" && <Field label="Copy from" hint="The new catalogue starts as an exact copy of this product's current version.">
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
          <Field label="Product name *" hint={nameClash ? <span style={{ color: "var(--warn)" }}>A product with this name already exists.</span> : "Shown as the title of the catalogue page."}>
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
        <Field label="Page no. (optional)" hint="Position in the Master Catalogue. Leave empty to add it at the end." style={{ maxWidth: 220 }}>
          <input className="input" type="number" min={0} value={f.order} onChange={(e) => set("order", e.target.value)} />
        </Field>
      </>}

      {cur === "Key specs" && <>
        <Alert kind="info">All optional — fill in what applies. These become the hardware table, the spec tiles (CPU, RAM, ports, Wi-Fi, power…) and the highlights. You can change everything afterwards.</Alert>
        <div className="grid3">
          {Object.entries(meta.spec_fields).map(([k, label]) => (
            <Field key={k} label={label}>
              {k === "cellular_gen"
                ? <select className="select" value={specs[k] || ""} onChange={(e) => setSpecs({ ...specs, [k]: e.target.value })}><option value="">—</option><option>4G</option><option>5G</option></select>
                : <input className="input" value={specs[k] || ""} placeholder={PLACEHOLDERS[k]} onChange={(e) => setSpecs({ ...specs, [k]: e.target.value })} />}
            </Field>
          ))}
        </div>
        <Field label="More specifications" hint="Anything else for the hardware table, e.g. USB, SIM, GPS, Antenna.">
          <div className="stack" style={{ gap: 6 }}>
            {extra.map((s, i) => (
              <div className="row" key={i}>
                <input className="input" style={{ flex: 1 }} placeholder="Specification" value={s.k} onChange={(e) => setExtra(extra.map((x, j) => (j === i ? { ...x, k: e.target.value } : x)))} />
                <input className="input" style={{ flex: 2 }} placeholder="Value" value={s.v} onChange={(e) => setExtra(extra.map((x, j) => (j === i ? { ...x, v: e.target.value } : x)))} />
                <button className="iconbtn del" onClick={() => setExtra(extra.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
              </div>
            ))}
            <div><button className="btn sm" onClick={() => setExtra([...extra, { k: "", v: "" }])}><Plus size={14} />Add specification</button></div>
          </div>
        </Field>
        <Field label="Use cases" hint="Descriptions you've approved before for the same use case are filled in automatically.">
          <div className="stack" style={{ gap: 6 }}>
            {useCases.map((u, i) => (
              <div className="row" key={i}>
                <input className="input" style={{ flex: 1 }} placeholder="e.g. Smart Grid & Substation Automation" value={u} onChange={(e) => setUseCases(useCases.map((x, j) => (j === i ? e.target.value : x)))} />
                <button className="iconbtn del" onClick={() => setUseCases(useCases.filter((_, j) => j !== i))}><Trash2 size={15} /></button>
              </div>
            ))}
            <div><button className="btn sm" onClick={() => setUseCases([...useCases, ""])}><Plus size={14} />Add use case</button></div>
          </div>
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
