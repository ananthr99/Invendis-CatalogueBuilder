import { useEffect, useState } from "react";
import { Check, Loader2, RotateCcw, Save, ShieldCheck, Trash2, UserPlus, Users } from "lucide-react";
import { useAuth } from "../auth";
import { api } from "../api";
import { Alert, Card, useUI } from "../ui";

type Lists = { editors: string[]; management: string[]; categories: { name: string; emails: string[] }[]; admins: string[] };
const EMAIL = /^[^@\s,;:#]+@[^@\s,;:#]+\.[^@\s,;:#]+$/;
const MGMT = "Management";
const EDITOR = "Editor";
const sorted = (a: string[]) => [...a].sort();
const same = (a: Lists, b: Lists) =>
  JSON.stringify([sorted(a.editors), sorted(a.management), a.categories.map((c) => sorted(c.emails))]) ===
  JSON.stringify([sorted(b.editors), sorted(b.management), b.categories.map((c) => sorted(c.emails))]);
/** Everyone on any list: the admin first, then management, then by email. */
const peopleOf = (l: Lists) => {
  const all = new Set([...l.admins, ...l.management, ...l.categories.flatMap((c) => c.emails), ...l.editors]);
  const rank = (e: string) => (l.admins.includes(e) ? 2 : 0) + (l.management.includes(e) ? 1 : 0);
  return [...all].sort((a, b) => rank(b) - rank(a) || a.localeCompare(b));
};

/** Settings > Users and approvers (admin and management): a table with a row per person and a column per role
 *  (Admin, read-only; Editor; Management; each product category). No tick at all = can't sign in. */
export function ApproversCard() {
  const { toast } = useUI();
  const { user } = useAuth();
  const [saved, setSaved] = useState<Lists | null>(null);
  const [lists, setLists] = useState<Lists | null>(null);
  const [people, setPeople] = useState<string[]>([]); // the rows, kept stable while ticking (a row with no ticks stays until save)
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const reset = (d: Lists) => { setSaved(d); setLists(d); setPeople(peopleOf(d)); };
  useEffect(() => { api.get<Lists>("/api/settings/approvers").then(reset).catch((e) => toast(e.message, true)); }, []);
  if (!lists || !saved) return null;
  const dirty = !same(lists, saved);
  const me = user.email.toLowerCase();
  const lockedMe = !user.admin; // management can't take themselves out of Management (the admin always keeps access)

  const listOf = (col: string) =>
    col === EDITOR ? lists.editors : col === MGMT ? lists.management : lists.categories.find((c) => c.name === col)!.emails;
  const has = (col: string, email: string) => listOf(col).includes(email);
  const setCol = (col: string, f: (e: string[]) => string[]) =>
    setLists(col === EDITOR ? { ...lists, editors: f(lists.editors) } : col === MGMT ? { ...lists, management: f(lists.management) }
      : { ...lists, categories: lists.categories.map((c) => (c.name === col ? { ...c, emails: f(c.emails) } : c)) });
  const toggle = (col: string, email: string) =>
    setCol(col, (e) => (e.includes(email) ? e.filter((x) => x !== email) : [...e, email]));
  const removePerson = (email: string) => {
    setLists({ ...lists, editors: lists.editors.filter((x) => x !== email), management: lists.management.filter((x) => x !== email),
      categories: lists.categories.map((c) => ({ ...c, emails: c.emails.filter((x) => x !== email) })) });
    if (!lists.admins.includes(email)) setPeople(people.filter((p) => p !== email)); // the admin's row always stays
  };
  const addPeople = () => {
    const parts = text.split(/[\s,;]+/).map((s) => s.trim().toLowerCase()).filter(Boolean);
    const bad = parts.find((p) => !EMAIL.test(p));
    if (bad) { setErr(`"${bad}" is not an email address`); return; }
    const fresh = parts.filter((p) => !people.includes(p));
    if (!fresh.length) { setErr(parts.length > 1 ? "They are already in the table" : "Already in the table"); return; }
    setPeople([...people, ...fresh]); setText(""); setErr("");
  };
  const save = async () => {
    setBusy(true);
    try {
      const d = await api.put<Lists & { changed: number }>("/api/settings/approvers", { editors: lists.editors, management: lists.management, categories: lists.categories });
      reset(d);
      toast(d.changed ? "Saved. It applies at once (people see their new role when they refresh)." : "Nothing changed.");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  const cols = [EDITOR, MGMT, ...lists.categories.map((c) => c.name)];
  const count = (col: string) => listOf(col).length;
  const isAdmin = (p: string) => lists.admins.includes(p);
  const untickedRows = people.filter((p) => !isAdmin(p) && !cols.some((c) => has(c, p)));

  return (
    <Card title={<span className="row" style={{ gap: 7 }}><Users size={16} />Users and approvers</span>}
      sub="Who can use Datasheet Builder, and who approves what. Editor: signs in, edits datasheets and sends them for approval. Management approves any product; a category with nobody ticked is approved by management. Approvers and management can sign in without the Editor tick. Only the admin and management see this."
      right={<div className="row" style={{ gap: 6 }}>
        <button className="btn" disabled={(!dirty && untickedRows.length === 0) || busy} onClick={() => reset(saved)}><RotateCcw size={15} />Discard</button>
        <button className="btn primary" disabled={!dirty || busy} onClick={save}>{busy ? <Loader2 size={15} className="spin" /> : <Save size={15} />}Save</button>
      </div>}>
      <div className="stack" style={{ gap: 10 }}>
        <div className="small muted"><ShieldCheck size={13} style={{ verticalAlign: -2 }} /> The <b>Admin</b> column is set on the server
          (ADMIN_EMAILS), so it can't be changed here. The admin can always sign in and change this table, but edits or approves only where ticked.</div>
        <div className="aprm-wrap">
          <table className="aprm">
            <thead>
              <tr>
                <th className="aprm-person">Person</th>
                <th className="aprm-admin" title="Set on the server (ADMIN_EMAILS)">Admin</th>
                {cols.map((c) => <th key={c} className={c === MGMT ? "aprm-mgmt" : c === EDITOR ? "aprm-ed" : undefined}>{c}</th>)}
                <th className="aprm-act" aria-label="Remove" />
              </tr>
            </thead>
            <tbody>
              {people.length === 0 && <tr><td colSpan={cols.length + 3} className="muted small aprm-none">Nobody yet. Add a person below, then tick what they do.</td></tr>}
              {people.map((p) => {
                const none = untickedRows.includes(p);
                const self = lockedMe && p === me && saved.management.includes(me);
                return (
                  <tr key={p} className={none ? "aprm-unticked" : undefined}>
                    <td className="aprm-person"><div className="aprm-who">
                      <span className="aprm-email">{p}{p === me && <span className="muted small"> (you)</span>}</span>
                      {none && <span className="small muted">no ticks: can't sign in after you save</span>}
                    </div></td>
                    <td className="aprm-admin">
                      <span className={"aprm-tick aprm-ro" + (isAdmin(p) ? " on" : "")}
                        aria-label={`${p} ${isAdmin(p) ? "is" : "is not"} the admin`}
                        title="Set on the server (ADMIN_EMAILS), not here">{isAdmin(p) && <Check size={14} strokeWidth={3} />}</span>
                    </td>
                    {cols.map((c) => {
                      const on = has(c, p);
                      const lock = self && c === MGMT;
                      return (
                        <td key={c} className={c === MGMT ? "aprm-mgmt" : c === EDITOR ? "aprm-ed" : undefined}>
                          <button className={"aprm-tick" + (on ? " on" : "")} disabled={lock} aria-pressed={on}
                            aria-label={c === EDITOR ? `${p} is an editor` : `${p} approves ${c}`}
                            title={lock ? "You can't take yourself out of Management" : `${on ? "Untick" : "Tick"}: ${p} — ${c === EDITOR ? "editor" : c}`}
                            onClick={() => toggle(c, p)}>{on && <Check size={14} strokeWidth={3} />}</button>
                        </td>
                      );
                    })}
                    <td className="aprm-act">
                      <button className="aprm-del" disabled={self} title={self ? "You can't take yourself out of Management" : `Remove ${p}: no access at all`}
                        onClick={() => removePerson(p)}><Trash2 size={14} /></button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <td className="aprm-person small muted">Total</td>
                <td className="aprm-admin small muted">{lists.admins.length || "–"}</td>
                {cols.map((c) => {
                  const n = count(c);
                  return <td key={c} className={"small " + (c === MGMT ? "aprm-mgmt " : c === EDITOR ? "aprm-ed " : "") + (n ? "muted" : c === MGMT ? "aprm-warn" : "muted")}
                    title={n ? undefined : c === MGMT ? "Nobody in Management" : c === EDITOR ? "No editors" : "Nobody ticked: management approves"}>
                    {n || (c === MGMT ? "none!" : c === EDITOR ? "-" : "mgmt")}</td>;
                })}
                <td />
              </tr>
            </tfoot>
          </table>
        </div>
        <div className="aprm-add">
          <input className="input" placeholder="Add a person: name@invendis.com" value={text}
            onChange={(e) => { setText(e.target.value); setErr(""); }}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addPeople(); } }} />
          <button className="btn" disabled={!text.trim()} onClick={addPeople}><UserPlus size={15} />Add person</button>
          {err && <span className="small" style={{ color: "var(--err)" }}>{err}</span>}
        </div>
        {lists.management.length === 0 && <Alert kind="warn">Nobody is in Management: categories with no approvers can't be approved by anyone.</Alert>}
        {dirty && <Alert kind="info">You have unsaved changes.</Alert>}
      </div>
    </Card>
  );
}
