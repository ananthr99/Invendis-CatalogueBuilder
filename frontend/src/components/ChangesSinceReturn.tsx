// Sent again after "changes": what changed since it went back to the editor, section by section, next to what
// was asked, so a reviewer checks just that instead of the whole datasheet (backend core/record_diff.py).
import { useEffect, useState } from "react";
import { AlertTriangle, ArrowRight, GitCompare } from "lucide-react";
import { api, fmtWhen, sectionLabel } from "../api";

type Change = { what: string; before: string | null; after: string | null };
type Data = {
  available: boolean; returned_at?: string; asked_by?: { name: string }; general?: string[];
  sections?: { section: string; asked: string[]; fields: { field: string; label: string; changes: Change[] }[] }[];
  asked_unchanged?: string[];
};

export function ChangesSinceReturn({ pid }: { pid: string }) {
  const [d, setD] = useState<Data | null>(null);
  useEffect(() => {
    setD(null);
    api.get<Data>(`/api/products/${encodeURIComponent(pid)}/changes`).then(setD).catch(() => setD({ available: false }));
  }, [pid]);
  if (!d?.available) return null;
  const secs = d.sections || [];
  const unchanged = d.asked_unchanged || [];
  return (
    <div className="card chg">
      <div className="row" style={{ gap: 8, alignItems: "flex-start" }}>
        <GitCompare size={18} color="var(--info)" />
        <div className="grow">
          <h3 style={{ margin: 0 }}>What changed since it was sent back</h3>
          <div className="small muted" style={{ marginTop: 3 }}>
            Sent back{d.asked_by?.name ? ` by ${d.asked_by.name}` : ""}{d.returned_at ? ` on ${fmtWhen(d.returned_at)}` : ""}.
            Check these changes against what was asked; the rest of the datasheet is as it was.
          </div>
        </div>
      </div>
      {!!unchanged.length && (
        <div className="chg-warn small">
          <AlertTriangle size={13} style={{ verticalAlign: -2 }} /> Asked, but nothing changed in: <b>{unchanged.map(sectionLabel).join(", ")}</b>
        </div>
      )}
      {!!d.general?.length && (
        <div className="chg-asked small"><b>Asked (general):</b> {d.general.map((g, i) => <div key={i}>{g}</div>)}</div>
      )}
      {!secs.length && <div className="small muted" style={{ marginTop: 8 }}>Nothing changed since it was sent back.</div>}
      {secs.map((s) => (
        <div key={s.section} className="chg-sec">
          <div className="chg-sec-head">
            <b>{sectionLabel(s.section)}</b>
            {!s.asked.length ? <span className="chg-tag extra">also changed (not asked)</span>
              : !s.fields.length ? <span className="chg-tag warn">asked, not changed</span>
              : <span className="chg-tag ok">asked and changed</span>}
          </div>
          {!!s.asked.length && (
            <div className="chg-asked small"><b>Asked:</b> {s.asked.map((a, i) => <div key={i}>{a}</div>)}</div>
          )}
          {s.fields.map((f) => f.changes.map((c, i) => (
            <div key={f.field + i} className="chg-row small">
              <span className="chg-what">{f.changes.length > 1 || c.what !== f.label ? `${f.label} · ${c.what}` : f.label}</span>
              <span className="chg-vals">
                {c.before !== null ? <span className="chg-before">{c.before}</span> : <span className="muted">(none)</span>}
                <ArrowRight size={12} className="chg-arrow" />
                {c.after !== null ? <span className="chg-after">{c.after}</span> : <span className="muted">(removed)</span>}
              </span>
            </div>
          )))}
        </div>
      ))}
    </div>
  );
}
