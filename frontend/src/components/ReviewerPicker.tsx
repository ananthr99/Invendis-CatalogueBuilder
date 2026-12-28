// Send for review: the editor types part of a name or email and picks one or more reviewers from the matches
// (people ticked as Reviewer in Settings > Users and approvers). Picked reviewers show as pills with an x.
// All of them must approve; management is copied on the emails.
import { useRef, useState } from "react";
import { UserCheck, X } from "lucide-react";

/** "praveen.kumar@invendis.com" -> "Praveen Kumar" */
export const nameOf = (email: string) =>
  email.split("@")[0].split(/[._-]+/).filter(Boolean).map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");

const MAX_SHOWN = 8;

export type PickNote = { text: string; kind: "kept" | "again" };

export function ReviewerPicker({ available, picked, onChange, notes }: {
  available: string[]; picked: string[]; onChange: (next: string[]) => void;
  notes?: Record<string, PickNote>; // sending again: whose approval is kept, who reviews again
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0); // highlighted match
  const input = useRef<HTMLInputElement>(null);

  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const matches = q.trim()
    ? available.filter((e) => !picked.includes(e))
        .filter((e) => words.every((w) => e.includes(w) || nameOf(e).toLowerCase().includes(w)))
    : [];
  const shown = matches.slice(0, MAX_SHOWN);
  const add = (e: string) => { onChange([...picked, e]); setQ(""); setHi(0); input.current?.focus(); };
  const remove = (e: string) => { onChange(picked.filter((x) => x !== e)); input.current?.focus(); };

  const onKey = (ev: React.KeyboardEvent<HTMLInputElement>) => {
    if (ev.key === "ArrowDown" && shown.length) { ev.preventDefault(); setOpen(true); setHi((h) => (h + 1) % shown.length); }
    else if (ev.key === "ArrowUp" && shown.length) { ev.preventDefault(); setHi((h) => (h - 1 + shown.length) % shown.length); }
    else if (ev.key === "Enter") { ev.preventDefault(); if (shown[hi]) add(shown[hi]); }
    else if (ev.key === "Escape") { setOpen(false); }
    else if (ev.key === "Backspace" && !q && picked.length) { onChange(picked.slice(0, -1)); }
  };

  if (!available.length)
    return (
      <div className="small" style={{ color: "var(--err)" }}>
        Nobody is ticked as a Reviewer yet. Ask the admin or management to add reviewers in Settings → Users and approvers.
      </div>
    );

  return (
    <div className="rvp">
      <div className="small muted">
        <UserCheck size={13} style={{ verticalAlign: -2 }} /> Reviewers: all of them must approve
        {picked.length ? ` · ${picked.length} picked` : ""}
      </div>
      <div className="rvp-box">
        <input ref={input} className="input" value={q} role="combobox" aria-expanded={open && !!shown.length}
          aria-autocomplete="list" aria-label="Add a reviewer"
          placeholder={picked.length ? "Add another reviewer: type a name or email…" : "Type a name or email to add a reviewer…"}
          onChange={(e) => { setQ(e.target.value); setOpen(true); setHi(0); }}
          onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={onKey} />
        {open && q.trim() && (
          <div className="rvp-menu" role="listbox">
            {shown.length ? shown.map((e, i) => (
              <div key={e} role="option" aria-selected={i === hi} className={"rvp-opt" + (i === hi ? " hi" : "")}
                onMouseDown={(ev) => { ev.preventDefault(); add(e); }} onMouseEnter={() => setHi(i)}>
                <b>{nameOf(e)}</b><span className="small muted">{e}</span>
              </div>
            )) : (
              <div className="rvp-opt none small muted">
                {available.some((e) => !picked.includes(e)) ? "No reviewer matches" : "Everyone is already picked"}
              </div>
            )}
            {matches.length > MAX_SHOWN && <div className="rvp-opt none small muted">{matches.length - MAX_SHOWN} more: keep typing</div>}
          </div>
        )}
      </div>
      {picked.length > 0 && (
        <div className="rvp-pills">
          {picked.map((e) => (
            <span key={e} className={"rvp-pill" + (notes?.[e]?.kind === "kept" ? " kept" : "")} title={nameOf(e)}>
              {e}
              {notes?.[e] && <span className="rvp-note">· {notes[e].text}</span>}
              <button type="button" aria-label={`Remove ${e}`} title="Remove" onClick={() => remove(e)}>
                <X size={12} strokeWidth={2.5} />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
