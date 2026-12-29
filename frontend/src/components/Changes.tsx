// What changed in a datasheet, in words: used by the Audit log and the History page.
// A change is {part: "Hardware table", what: "RAM", before, after} (before null = added, after null = removed);
// part "Moved row": a row moved between tables (before / after = the tables).
import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { api, fmtWhen } from "../api";

export type Change = { part: string; what: string; before: string | null; after: string | null };

/** One change in a sentence: "Hardware table · RAM: 128MB → 256MB", "row added: VPN = WireGuard", "moved to …". */
export function ChangeLine({ c }: { c: Change }) {
  if (c.part === "Moved row") return <><b>{c.what}</b> moved from {c.before} to <b>{c.after}</b></>;
  return (
    <>
      <span className="muted">{c.part}</span>{c.what && c.what !== c.part ? <> · <b>{c.what}</b></> : null}
      {c.before == null ? <> = <span className="chg-new">{c.after}</span></>
        : c.after == null ? <> (was <span className="chg-old">{c.before}</span>)</>
        : <>: <span className="chg-old">{c.before}</span> → <span className="chg-new">{c.after}</span></>}
    </>
  );
}

/** A list of changes, the first `max` shown, the rest behind "Show all". */
export function ChangeList({ changes, max = 6 }: { changes: Change[]; max?: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? changes : changes.slice(0, max);
  return (
    <ul className="chg-list">
      {shown.map((c, i) => <li key={i}><ChangeLine c={c} /></li>)}
      {changes.length > max && (
        <li><button className="linkbtn small" onClick={(e) => { e.stopPropagation(); setAll(!all); }}>
          {all ? "Show fewer" : `Show all ${changes.length} changes`}</button></li>
      )}
    </ul>
  );
}

/** Every change as Part · What · Before · After. */
export function ChangeTable({ changes }: { changes: Change[] }) {
  return (
    <table className="chg-tbl">
      <thead><tr><th>Part</th><th>What</th><th>Before</th><th>After</th></tr></thead>
      <tbody>{changes.map((c, i) => c.part === "Moved row"
        ? <tr key={i}><td>Moved row</td><td><b>{c.what}</b></td><td>{c.before}</td><td>{c.after}</td></tr>
        : <tr key={i}><td>{c.part}</td><td>{c.what !== c.part ? c.what : ""}</td>
            <td className="chg-old">{c.before ?? <span className="muted">(none: added)</span>}</td>
            <td className="chg-new">{c.after ?? <span className="muted">(removed)</span>}</td></tr>)}</tbody>
    </table>
  );
}

type Since = { basis: "approved" | "sources"; approved_at: string | null; changes: Change[] };

/** What the datasheet's current version changes compared with its last approved version (or, never approved, with
 *  how it started from the sources). */
export function ChangesSinceApproval({ pid, intro, table = true }: { pid: string; intro?: string; table?: boolean }) {
  const [d, setD] = useState<Since | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null); setErr("");
    api.get<Since>(`/api/products/${encodeURIComponent(pid)}/changes-since-approval`).then(setD).catch((e) => setErr(e.message));
  }, [pid]);
  if (err) return <div className="small muted">Couldn't work out the changes: {err}</div>;
  if (!d) return <div className="small muted row" style={{ gap: 6 }}><Loader2 size={13} className="spin" />Comparing…</div>;
  const against = d.basis === "approved"
    ? <>its last approved version{d.approved_at ? <> ({fmtWhen(d.approved_at)})</> : null}</>
    : <>how it started (the website / Master Catalogue sources; it has never been approved)</>;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="small muted">{intro ? <>{intro} </> : null}Now compared with {against}:</div>
      {!d.changes.length ? <div className="small">No differences: the current version is the same.</div>
        : table ? <ChangeTable changes={d.changes} /> : <ChangeList changes={d.changes} max={10} />}
    </div>
  );
}
