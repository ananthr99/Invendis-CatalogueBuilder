// A main product's variants (from its website variants table, plus ones added by hand): which have a datasheet,
// create one or all, open one, or add a variant that isn't in the table.
import { useEffect, useState } from "react";
import { ChevronRight, Layers, Loader2, Plus } from "lucide-react";
import { api, Status } from "../api";
import { Alert, Modal, Pill, useUI } from "../ui";

type Variant = { part: string; attrs: Record<string, string>; id: string; created: boolean; custom: boolean; status: Status | null; outdated?: boolean };

export function VariantsPanel({ pid, name, onClose, onChanged, open }: {
  pid: string; name: string; onClose: () => void; onChanged: () => void; open: (id: string) => void;
}) {
  const { toast } = useUI();
  const [data, setData] = useState<{ headers: string[]; variants: Variant[] } | null>(null);
  const [busy, setBusy] = useState("");
  const [adding, setAdding] = useState(false);
  const [part, setPart] = useState("");
  const [attrs, setAttrs] = useState<Record<string, string>>({});

  const load = () => api.get(`/api/products/${pid}/variants`).then(setData).catch((e) => toast(e.message, true));
  useEffect(() => { load(); }, [pid]); // eslint-disable-line

  const create = async (body: any, label: string, openAfter = false) => {
    setBusy(label);
    try {
      const r = await api.post<{ created: string[] }>(`/api/products/${pid}/variants`, body);
      onChanged();
      if (openAfter && r.created[0]) { open(r.created[0]); onClose(); return; }
      toast(r.created.length ? `${r.created.length} variant datasheet${r.created.length === 1 ? "" : "s"} created.` : "Nothing new to create.");
      await load();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(""); }
  };

  const missing = data?.variants.filter((v) => !v.created).length || 0;
  return (
    <Modal title={<span className="row" style={{ gap: 8 }}><Layers size={18} />Variants of {name}</span>} onClose={onClose}
      footer={<>
        <span className="small muted spacer">A variant datasheet starts as {name}'s datasheet with the variant's own details. Change anything in it; everything you don't change follows {name}.</span>
        <button className="btn" onClick={onClose}>Close</button>
      </>}>
      {!data ? <div className="row-msg"><Loader2 className="spin" size={18} />Loading…</div> : (
        <>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="small muted">{data.variants.length} variant{data.variants.length === 1 ? "" : "s"} · {data.variants.length - missing} with a datasheet</span>
            <div className="row" style={{ gap: 8 }}>
              <button className="btn" onClick={() => setAdding((a) => !a)}><Plus size={15} />Add a variant</button>
              <button className="btn primary" disabled={!missing || !!busy} onClick={() => create({ all: true }, "all")}>
                {busy === "all" ? <Loader2 size={15} className="spin" /> : <Layers size={15} />}Create all ({missing})</button>
            </div>
          </div>

          {adding && (
            <div className="card stack" style={{ gap: 10 }}>
              <div className="small"><b>A variant that isn't in {name}'s variants table</b></div>
              <div className="vadd">
                <label className="field"><span>Part number</span><input className="input" value={part} onChange={(e) => setPart(e.target.value)} placeholder="e.g. RTS66-2" /></label>
                {data.headers.map((h) => (
                  <label key={h} className="field"><span>{h}</span>
                    <input className="input" value={attrs[h] || ""} onChange={(e) => setAttrs({ ...attrs, [h]: e.target.value })} placeholder="—" /></label>
                ))}
              </div>
              <div className="row" style={{ gap: 8 }}>
                <button className="btn primary" disabled={!part.trim() || !!busy}
                  onClick={() => create({ custom: { part, attrs } }, "custom", true)}>
                  {busy === "custom" ? <Loader2 size={15} className="spin" /> : <Plus size={15} />}Create and open</button>
                <button className="btn" onClick={() => setAdding(false)}>Cancel</button>
              </div>
            </div>
          )}

          {data.variants.length === 0 ? <Alert kind="info">{name} has no variants table on the website. Use <b>Add a variant</b> to create one.</Alert> : (
            <div className="tbl vtbl">
              <table>
                <thead><tr><th>Part number</th>{data.headers.map((h) => <th key={h}>{h}</th>)}<th>Datasheet</th><th /></tr></thead>
                <tbody>
                  {data.variants.map((v) => (
                    <tr key={v.id}>
                      <td><b>{v.part}</b>{v.custom && <span className="tag" style={{ marginLeft: 6 }}>added</span>}</td>
                      {data.headers.map((h) => <td key={h} className="muted">{v.attrs[h] || "—"}</td>)}
                      <td>{v.created && v.status ? <><Pill status={v.status} />{v.outdated && <span className="tag warn" style={{ marginLeft: 6 }} title={`${name} changed since this was approved`}>needs update</span>}</> : <span className="small muted">none yet</span>}</td>
                      <td className="ctl">
                        {v.created
                          ? <button className="btn sm" onClick={() => { open(v.id); onClose(); }}>Open<ChevronRight size={13} /></button>
                          : <button className="btn sm" disabled={!!busy} onClick={() => create({ parts: [v.part] }, v.part, true)}>
                              {busy === v.part ? <Loader2 size={13} className="spin" /> : <Plus size={13} />}Create</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}
