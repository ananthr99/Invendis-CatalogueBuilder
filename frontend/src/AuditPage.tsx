// Audit log: who did what, and when. Read-only; every signed-in editor can open it.
import { Fragment, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Loader2, RefreshCw, Search, X } from "lucide-react";
import { api, apiUrl, fmtWhen } from "./api";
import { Alert, Field } from "./ui";

interface Entry {
  id: number; at: string; last_at: string; count: number; user_email: string; user_name: string;
  action: string; action_label: string; entity: string; entity_id: string; entity_name: string;
  summary: string; detail: any; ip: string;
}
interface Result { items: Entry[]; total: number; users: { email: string; name: string }[]; actions: { key: string; label: string }[]; }

const PAGE = 50;
const GROUPS: [string, string][] = [
  ["product.", "All product actions"], ["auth.", "Sign-ins and sign-outs"], ["master.", "Master Catalogue"],
];

/** Local calendar day -> UTC ISO bound for the API. */
const dayStart = (d: string) => (d ? new Date(`${d}T00:00:00`).toISOString() : "");
const dayEnd = (d: string) => (d ? new Date(`${d}T23:59:59`).toISOString() : "");

export function AuditPage({ product, names, onProduct, openProduct }: {
  product: string | null; names: Record<string, string>;
  onProduct: (id: string | null) => void; openProduct: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const [qLive, setQLive] = useState("");
  const [user, setUser] = useState("");
  const [action, setAction] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<Result | null>(null);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => { const t = setTimeout(() => setQLive(q), 300); return () => clearTimeout(t); }, [q]);
  useEffect(() => setPage(0), [qLive, user, action, from, to, product]);

  const params = useMemo(() => {
    const p = new URLSearchParams();
    if (qLive.trim()) p.set("q", qLive.trim());
    if (user) p.set("user", user);
    if (action) p.set("action", action);
    if (product) p.set("entity_id", product);
    if (from) p.set("since", dayStart(from));
    if (to) p.set("until", dayEnd(to));
    return p;
  }, [qLive, user, action, product, from, to]);

  useEffect(() => {
    let live = true;
    setLoading(true);
    const p = new URLSearchParams(params); p.set("limit", String(PAGE)); p.set("offset", String(page * PAGE));
    api.get<Result>(`/api/audit?${p}`)
      .then((d) => { if (live) { setData(d); setErr(""); } })
      .catch((e) => live && setErr(e.message))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [params, page, tick]);

  const filtered = Boolean(qLive || user || action || from || to || product);
  const clear = () => { setQ(""); setQLive(""); setUser(""); setAction(""); setFrom(""); setTo(""); onProduct(null); };
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));

  return (
    <div className="page-scroll">
      <div className="page-inner">
        <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-end", flexWrap: "wrap", gap: 12 }}>
          <div>
            <h1 className="page-title">Audit log</h1>
            <p className="small muted" style={{ margin: "10px 0 0" }}>Who did what, and when: sign-ins, edits, approvals, builds, uploads, deletions and settings changes. Entries can't be edited or deleted.</p>
          </div>
          <div className="row">
            <button className="btn" onClick={() => setTick((t) => t + 1)} disabled={loading}><RefreshCw size={15} className={loading ? "spin" : ""} />Refresh</button>
            <a className="btn" href={apiUrl(`/api/audit/export.csv?${params}`)}><Download size={15} />Export to Excel (CSV)</a>
          </div>
        </div>

        <div className="card">
          <div className="audit-filters">
            <Field label="Search">
              <div className="search"><Search size={15} /><input placeholder="Person, product, file name…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
            </Field>
            <Field label="Person">
              <select className="select" value={user} onChange={(e) => setUser(e.target.value)}>
                <option value="">Everyone</option>
                {data?.users.map((u) => <option key={u.email} value={u.email}>{u.name && u.name !== u.email ? `${u.name} (${u.email})` : u.email}</option>)}
              </select>
            </Field>
            <Field label="Action">
              <select className="select" value={action} onChange={(e) => setAction(e.target.value)}>
                <option value="">All actions</option>
                <optgroup label="Groups">{GROUPS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</optgroup>
                <optgroup label="Single action">{data?.actions.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}</optgroup>
              </select>
            </Field>
            <Field label="From"><input className="input" type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} /></Field>
            <Field label="To"><input className="input" type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} /></Field>
          </div>
          {(filtered) && (
            <div className="row" style={{ marginTop: 10, gap: 8, flexWrap: "wrap" }}>
              {product && <span className="chip on" style={{ cursor: "default" }}>Product: {names[product] || product}
                <button className="iconbtn" style={{ color: "#fff", padding: 0, marginLeft: 4 }} onClick={() => onProduct(null)} title="Show all products"><X size={13} /></button></span>}
              <button className="btn ghost sm" onClick={clear}>Clear filters</button>
            </div>
          )}
        </div>

        {err && <Alert kind="err">{err}</Alert>}

        <div className="card" style={{ padding: 0, overflowX: "auto" }}>
          {!data ? <div className="empty-state" style={{ height: 160 }}><Loader2 className="spin" /></div>
            : data.items.length === 0 ? <div className="empty-state" style={{ height: 160 }}>{filtered ? "Nothing matches these filters." : "Nothing recorded yet. Actions appear here as people use Catalogue Builder."}</div>
            : (
              <table className="audit-tbl">
                <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Item</th><th>Details</th><th className="ip">IP address</th></tr></thead>
                <tbody>
                  {data.items.map((e) => (
                    <Fragment key={e.id}>
                      <tr className="arow" onClick={() => setOpen(open === e.id ? null : e.id)} title="Click for full details">
                        <td className="when">{fmtWhen(e.last_at)}
                          {e.count > 1 && <small>{e.count} saves since {fmtWhen(e.at)}</small>}</td>
                        <td className="who">{e.user_name}<small>{e.user_email}</small></td>
                        <td><span className={`act ${e.action.replace(".", "-")}`}>{e.action_label}</span></td>
                        <td>{e.entity === "product" && e.entity_id
                          ? <a href={`#/p/${encodeURIComponent(e.entity_id)}`} onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); openProduct(e.entity_id); }}>{e.entity_name || e.entity_id}</a>
                          : e.entity_name}
                          {e.entity === "product" && e.entity_id && !product && <div><button className="linkbtn small" onClick={(ev) => { ev.stopPropagation(); onProduct(e.entity_id); }}>only this product</button></div>}
                        </td>
                        <td>{e.summary}
                          {Array.isArray(e.detail?.changed) && e.detail.changed.length > 0 && <div>{e.detail.changed.map((c: string) => <span key={c} className="chg">{c}</span>)}</div>}
                        </td>
                        <td className="ip small muted">{e.ip}</td>
                      </tr>
                      {open === e.id && (
                        <tr className="detail"><td colSpan={6}>
                          <div className="small muted" style={{ marginBottom: 6 }}>
                            First: {fmtWhen(e.at)} · Last: {fmtWhen(e.last_at)} · Action key <span className="kbd">{e.action}</span>{e.entity_id && <> · Item id <span className="kbd">{e.entity_id}</span></>}{e.ip && <> · IP {e.ip}</>}
                          </div>
                          {e.detail ? <pre>{JSON.stringify(e.detail, null, 2)}</pre> : <span className="small muted">No further details.</span>}
                        </td></tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            )}
        </div>

        {total > 0 && (
          <div className="pager">
            <span className="small muted">{page * PAGE + 1}–{Math.min(total, (page + 1) * PAGE)} of {total} entries · times shown in your local time</span>
            <div className="row">
              <button className="btn sm" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft size={15} />Newer</button>
              <span className="small muted">Page {page + 1} of {pages}</span>
              <button className="btn sm" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Older<ChevronRight size={15} /></button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
