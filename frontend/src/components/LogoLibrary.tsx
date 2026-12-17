import { useState } from "react";
import { ChevronDown, ChevronRight, Image as ImageIcon, Trash2 } from "lucide-react";
import { api, iconUrl } from "../api";
import { Drop, useUI } from "../ui";

/** Upload / list / delete logos shared by all products (assets/logos). They appear in symbol pickers as logo:<name>. */
export function LogoLibrary({ logos, onChanged, startOpen = false }: { logos: string[]; onChanged: () => void; startOpen?: boolean }) {
  const { toast, confirm } = useUI();
  const [open, setOpen] = useState(startOpen);
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);

  const add = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("name", name.trim());
      fd.append("file", file);
      const r = await api.post<{ logo: string }>("/api/logos", fd);
      toast(`Added ${r.logo}`);
      setName(""); setFile(null);
      onChanged();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  const del = async (l: string) => {
    if (!(await confirm({ title: `Delete ${l}?`, body: "Products using this logo fall back to a generic certificate symbol.", ok: "Delete", danger: true }))) return;
    await api.del(`/api/logos/${encodeURIComponent(l)}`);
    onChanged();
  };

  return (
    <div className="card" style={{ padding: 0 }}>
      <button className="btn ghost block" style={{ justifyContent: "flex-start", padding: "12px 16px" }} onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={16} /> : <ChevronRight size={16} />}<ImageIcon size={16} />
        <b>Logo library</b><span className="muted">({logos.length}) · upload official certification or feature logos</span>
      </button>
      {open && (
        <div className="stack" style={{ padding: "0 16px 16px" }}>
          <div className="small muted">Uploaded logos appear in every symbol picker as <b>logo:&lt;name&gt;</b>, for all products.
            PNG with a transparent background or SVG works best. Leave a mark's label empty to show the logo alone.</div>
          <div className="row" style={{ alignItems: "stretch" }}>
            <input className="input" style={{ width: 180 }} placeholder="Logo name, e.g. bis" value={name} onChange={(e) => setName(e.target.value)} />
            <div style={{ flex: 1 }}><Drop small accept=".png,.svg,.jpg,.jpeg,.webp" onFile={setFile}
              label={file ? <b>{file.name}</b> : "Drop a logo file or click to choose (png, svg, jpg, webp)"} /></div>
            <button className="btn primary" disabled={!file || busy} onClick={add}>Add to library</button>
          </div>
          {logos.length > 0 && <div className="logos">
            {logos.map((l) => (
              <div className="logo-tile" key={l}>
                <img src={iconUrl(l)} alt={l} />
                <span>{l}</span>
                <button className="iconbtn del" onClick={() => del(l)} title="Delete"><Trash2 size={14} /></button>
              </div>
            ))}
          </div>}
        </div>
      )}
    </div>
  );
}
