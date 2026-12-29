// Two-stage review: where a request stands (each picked reviewer's answer, then management), and the
// section tick-list a reviewer fills in when approving.
import { Check, Clock, MessageSquareWarning } from "lucide-react";
import { fmtWhen, REVIEW_SECTIONS, ReviewInfo, sectionLabel } from "../api";
import { nameOf } from "./ReviewerPicker";

/** "2 of 3 reviewers approved" / "Ready for final approval" / "" for an older request. */
export function stageText(rv?: ReviewInfo | null) {
  if (!rv || rv.flow !== 2) return "";
  const all = Object.values(rv.reviewers || {});
  const ok = all.filter((r) => r.state === "approved").length;
  if (rv.state === "changes") return "Sent back for changes";
  if (rv.stage === "management") return `All ${all.length} reviewer${all.length === 1 ? "" : "s"} approved: waiting for management`;
  return `With the reviewers: ${ok} of ${all.length} approved`;
}

export function ReviewProgress({ rv }: { rv: ReviewInfo }) {
  if (rv.flow !== 2) return null;
  const entries = Object.entries(rv.reviewers || {});
  return (
    <div className="rprog">
      <div className="rprog-head small">
        <span className={"rprog-step" + (rv.stage === "review" && rv.state === "pending" ? " now" : " done")}>1 · Reviewers</span>
        <span className="rprog-arrow">→</span>
        <span className={"rprog-step" + (rv.stage === "management" && rv.state === "pending" ? " now" : "")}>2 · Management</span>
      </div>
      {entries.map(([email, r]) => (
        <div key={email} className={`rprog-row ${r.state}`}>
          <span className="rprog-icon">
            {r.state === "approved" ? <Check size={13} strokeWidth={3} /> : r.state === "changes" ? <MessageSquareWarning size={13} /> : <Clock size={13} />}
          </span>
          <div className="grow">
            <div>
              <b title={email}>{r.name || nameOf(email)}</b>{" "}
              <span className="small muted">
                {r.state === "approved" ? (r.kept ? "approved last time: kept (nothing they checked changed)" : "approved")
                  : r.state === "changes" ? "asked for changes" : "hasn't answered yet"}
                {r.at ? ` · ${fmtWhen(r.at)}` : ""}
              </span>
            </div>
            {r.state === "approved" && !!r.sections?.length && (
              <div className="small">Checked: {r.sections.map(sectionLabel).join(", ")}</div>
            )}
            {r.state === "pending" && !!r.recheck?.length && (
              <div className="small rprog-c" style={{ color: "var(--pending)" }}>
                Changed since they checked it{r.changed_by ? ` (by ${r.changed_by})` : ""}: {r.recheck.map(sectionLabel).join(", ")}
              </div>
            )}
            {r.comment && <div className="small muted rprog-c">{r.comment}</div>}
            {r.state === "changes" && (
              <div className="small muted rprog-c">
                {[r.general, ...Object.entries(r.comments || {}).map(([k, v]) => `${sectionLabel(k)}: ${v}`)].filter(Boolean).join(" · ")}
              </div>
            )}
          </div>
        </div>
      ))}
      {!!Object.keys(rv.edits || {}).length && (
        <div className="small rprog-edits">
          <b>Edited during review:</b>{" "}
          {Object.entries(rv.edits!).map(([e, x]) => `${x.name || nameOf(e)}: ${x.sections.map(sectionLabel).join(", ")}`).join(" · ")}
        </div>
      )}
    </div>
  );
}

/** The sections a reviewer checked (at least one), as toggle chips. */
export function SectionChecks({ value, onChange, variant }: { value: string[]; onChange: (v: string[]) => void; variant?: boolean }) {
  const list = REVIEW_SECTIONS.filter(([k]) => !(variant && k === "ordering"));
  const all = value.length === list.length;
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row small muted" style={{ justifyContent: "space-between" }}>
        <span>Sections you checked ({value.length}):</span>
        <button type="button" className="linkbtn small" onClick={() => onChange(all ? [] : list.map(([k]) => k))}>
          {all ? "Clear" : "All sections"}
        </button>
      </div>
      <div className="chips">
        {list.map(([k, l]) => {
          const on = value.includes(k);
          return (
            <button key={k} type="button" className={"chip" + (on ? " on" : "")} aria-pressed={on}
              onClick={() => onChange(on ? value.filter((x) => x !== k) : [...value, k])}>
              {on && <Check size={11} strokeWidth={3} style={{ verticalAlign: -1 }} />} {l}
            </button>
          );
        })}
      </div>
    </div>
  );
}
