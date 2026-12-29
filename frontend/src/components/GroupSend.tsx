// Send several datasheets of one family (the main product and/or its variants) for review in ONE request:
// one email to the reviewers picked, one review screen, one summary email when all are decided.
import { useEffect, useState } from "react";
import { Layers, Loader2, Send } from "lucide-react";
import { api, ProductSummary, Rec, Status } from "../api";
import { Alert, Modal, Pill, useUI } from "../ui";
import { ReviewerPicker } from "./ReviewerPicker";

const SENDABLE: Status[] = ["new", "draft", "edited", "changes"];   // not completed-and-locked, not already waiting

export function GroupSend({ pid, family, familyName, rec, beforeSend, onClose, onSent, available, picked, onPick }: {
  pid: string; family: string; familyName: string; rec: Rec;
  beforeSend: () => Promise<void>; onClose: () => void; onSent: () => void;
  available: string[]; picked: string[]; onPick: (next: string[]) => void;
}) {
  const { toast } = useUI();
  const [items, setItems] = useState<ProductSummary[] | null>(null);
  const [pick, setPick] = useState<Set<string>>(new Set([pid]));
  const [note, setNote] = useState("");
  const [fresh, setFresh] = useState(false); // sent back before: ask everyone to review again
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<{ products: ProductSummary[] }>("/api/products")
      .then((d) => setItems(d.products.filter((p) => p.id === family || p.parent === family)))
      .catch((e) => toast(e.message, true));
  }, [family]); // eslint-disable-line

  const ok = (p: ProductSummary) => SENDABLE.includes(p.status);
  const sendable = (items || []).filter(ok);
  const toggle = (id: string) => setPick((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const send = async () => {
    setBusy(true);
    try {
      await beforeSend();                              // the open datasheet's latest edits first
      await api.post(`/api/products/${pid}/submit-group`, { ids: [...pick], note, record: rec, reviewers: picked, fresh });
      toast(`${pick.size} datasheets sent for review together.`);
      onSent();
    } catch (e: any) { toast(e.message, true); setBusy(false); }
  };

  return (
    <Modal title={<span className="row" style={{ gap: 8 }}><Layers size={18} />Send {familyName} datasheets together</span>}
      onClose={onClose}
      footer={<>
        <span className="small muted spacer">The reviewers get one email and review them on one screen.</span>
        <button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn success" disabled={pick.size < 2 || !picked.length || busy} onClick={send}
          title={!picked.length ? "Pick at least one reviewer" : ""}>
          {busy ? <Loader2 size={15} className="spin" /> : <Send size={15} />}Send {pick.size} for review
        </button>
      </>}>
      {!items ? <div className="row-msg"><Loader2 className="spin" size={18} />Loading…</div> : (
        <>
          {sendable.length < 2 && <Alert kind="info">Only {sendable.length} datasheet of the {familyName} family can be sent now. Create more variant datasheets (Variants), or use Send for review.</Alert>}
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="small muted">Pick the datasheets to send ({pick.size} selected).</span>
            <div className="row" style={{ gap: 6 }}>
              <button className="btn sm" onClick={() => setPick(new Set(sendable.map((p) => p.id)))}>Select all ({sendable.length})</button>
              <button className="btn sm" onClick={() => setPick(new Set([pid]))}>Clear</button>
            </div>
          </div>
          <div className="gsend-list">
            {items.map((p) => (
              <label key={p.id} className={`gsend-row ${ok(p) ? "" : "off"}`}
                title={ok(p) ? "" : p.status === "pending" ? "Already waiting for approval" : "Completed and locked: reopen it to change it"}>
                <input type="checkbox" disabled={!ok(p)} checked={pick.has(p.id)} onChange={() => toggle(p.id)} />
                <b>{p.name}</b>
                <span className="small muted">{p.parent ? "variant" : "main product"}</span>
                <span style={{ marginLeft: "auto" }}><Pill status={p.status} /></span>
              </label>
            ))}
          </div>
          <ReviewerPicker available={available} picked={picked} onChange={onPick} />
          {(items || []).some((p) => pick.has(p.id) && p.status === "changes") && (
            <label className="check small">
              <input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} />
              Ask everyone to review again (otherwise reviewers whose checked sections didn't change keep their approval)
            </label>
          )}
          <input className="input" value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Note for the reviewers (optional): what changed and why" />
        </>
      )}
    </Modal>
  );
}
