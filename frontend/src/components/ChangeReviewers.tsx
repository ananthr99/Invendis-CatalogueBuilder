// Change the reviewers of a datasheet that waits for review (the person who sent it, or management):
// add people (they are emailed) or take people off (they are told they needn't review it).
import { useState } from "react";
import { Loader2, Save, Users } from "lucide-react";
import { api, ReviewInfo } from "../api";
import { Modal, useUI } from "../ui";
import { PickNote, ReviewerPicker } from "./ReviewerPicker";

const STATE_TEXT = { approved: "approved", changes: "asked for changes", pending: "hasn't answered yet" } as const;

export function ChangeReviewers({ pid, name, rv, available, onClose, onDone }: {
  pid: string; name: string; rv: ReviewInfo; available: string[]; onClose: () => void; onDone: () => void;
}) {
  const { toast } = useUI();
  const current = Object.keys(rv.reviewers || {});
  const [picked, setPicked] = useState<string[]>(current);
  const [busy, setBusy] = useState(false);
  const sender = rv.by.email.toLowerCase();
  const pool = [...new Set([...current, ...available])].filter((e) => e !== sender);
  const add = picked.filter((e) => !current.includes(e));
  const remove = current.filter((e) => !picked.includes(e));
  const notes: Record<string, PickNote> = Object.fromEntries(picked.map((e) => {
    const r = rv.reviewers?.[e];
    return [e, r ? { kind: r.state === "approved" ? "kept" : "again", text: STATE_TEXT[r.state] } : { kind: "again", text: "new: will be emailed" }];
  }));

  const save = async () => {
    setBusy(true);
    try {
      const d = await api.post<{ review?: ReviewInfo }>(`/api/products/${pid}/reviewers`, { add, remove });
      toast(d.review?.stage === "management" && rv.stage === "review"
        ? "Reviewers changed. Everyone left has approved, so it now goes to management."
        : "Reviewers changed.");
      onDone();
    } catch (e: any) { toast(e.message, true); setBusy(false); }
  };

  return (
    <Modal title={<span className="row" style={{ gap: 8 }}><Users size={18} />Change the reviewers of {name}</span>}
      onClose={() => !busy && onClose()}
      footer={<>
        <span className="small muted spacer">
          {add.length || remove.length
            ? [add.length && `${add.length} added (emailed)`, remove.length && `${remove.length} taken off (told)`].filter(Boolean).join(" · ")
            : "Add people or remove them with ×."}
        </span>
        <button className="btn" disabled={busy} onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={busy || (!add.length && !remove.length) || !picked.length} onClick={save}
          title={!picked.length ? "Keep at least one reviewer (or withdraw it)" : ""}>
          {busy ? <Loader2 size={15} className="spin" /> : <Save size={15} />}Save
        </button>
      </>}>
      <div className="stack" style={{ gap: 10 }}>
        <ReviewerPicker available={pool} picked={picked} onChange={setPicked} notes={notes} />
        <div className="small muted">
          Taking someone off drops their answer. If everyone left has approved, it goes to management straight away.
          Someone added while it is with management sends it back to the reviewers first.
        </div>
      </div>
    </Modal>
  );
}
