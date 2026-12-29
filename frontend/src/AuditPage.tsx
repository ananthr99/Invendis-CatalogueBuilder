// Audit log: who did what, and when. Read-only; every signed-in editor can open it.
import { Fragment, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, Download, Loader2, RefreshCw, Search, X } from "lucide-react";
import { api, apiUrl, fmtWhen, sectionLabel } from "./api";
import { Alert, Field } from "./ui";
import { Change, ChangeLine, ChangesSinceApproval, ChangeTable } from "./components/Changes";

interface Entry {
  id: number; at: string; last_at: string; count: number; user_email: string; user_name: string;
  action: string; action_label: string; entity: string; entity_id: string; entity_name: string;
  summary: string; detail: any; ip: string;
}
interface Result { items: Entry[]; total: number; users: { email: string; name: string }[]; actions: { key: string; label: string }[]; }

const SIZES = [25, 50, 100];

/** Page numbers to show: first, last, and two either side of the current one; -1 = a gap (…). */
function pageList(cur: number, pages: number): number[] {
  const keep = new Set([0, pages - 1, cur - 2, cur - 1, cur, cur + 1, cur + 2].filter((p) => p >= 0 && p < pages));
  const out: number[] = [];
  [...keep].sort((a, b) => a - b).forEach((p, i, arr) => { if (i && p - arr[i - 1] > 1) out.push(-1); out.push(p); });
  return out;
}
const GROUPS: [string, string][] = [
  ["product.", "All product actions"], ["auth.", "Sign-ins and sign-outs"], ["master.", "Master Catalogue"],
  ["catalogue.", "Custom catalogues"],
];

// ---- details in words (instead of the raw data)
const FIELD_NAMES: Record<string, string> = {
  management: "Management Function", physical: "Physical & use cases", use_cases: "Use cases", badges: "Highlights",
  ordering_mode: "Ordering table / image", ordering_image: "Ordering image", placement: "Section placement",
  density: "Text size", order: "Position", eyebrow: "Red labels", bar_title: "Header bar title",
  category_plural: "Header bar category", ip_rating: "IP rating", image: "Product image",
};
const KEY_NAMES: Record<string, string> = {
  pdf: "PDF", docx: "Word", density: "Text size", overflow_px: "Overflow (px)", requested_by: "Requested by",
  group: "Group request", items: "Datasheets", left_out: "Left out", to: "To", cc: "Cc", subject: "Subject",
  error: "Error", reviewers: "Reviewers", sections: "Sections", comment: "Comment", reason: "Reason", note: "Note",
  page_count: "Pages", product_count: "Products", categories: "Categories", pdf_name: "PDF", built_at: "Built",
};
const fieldName = (k: string) => FIELD_NAMES[k] || sectionLabel(k).replace(/^./, (c) => c.toUpperCase());
const keyName = (k: string) => KEY_NAMES[k] || k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const val = (v: any): string =>
  v == null || v === "" ? "—" : typeof v === "boolean" ? (v ? "yes" : "no")
  : Array.isArray(v) ? v.map(val).join(", ")
  : typeof v === "object" ? Object.entries(v).map(([k, x]) => `${keyName(k)}: ${val(x)}`).join("; ") : String(v);

/** The Details column: the summary, then what changed (the first few) or which parts changed. */
function DetailSummary({ e }: { e: Entry }) {
  const ch: Change[] = Array.isArray(e.detail?.changes) ? e.detail.changes : [];
  const parts: string[] = Array.isArray(e.detail?.changed) ? e.detail.changed : [];
  return (
    <>
      {e.summary}
      {ch.length > 0 ? (
        <ul className="chg-list">
          {ch.slice(0, 3).map((c, i) => <li key={i}><ChangeLine c={c} /></li>)}
          {ch.length > 3 && <li className="muted">+ {ch.length - 3} more change{ch.length - 3 === 1 ? "" : "s"} (click the row)</li>}
        </ul>
      ) : parts.length > 0 && <div>{parts.map((c) => <span key={c} className="chg">{fieldName(c)}</span>)}</div>}
    </>
  );
}

/** The opened row: every change as Before → After, and any other details as labelled lines. */
function DetailFull({ e }: { e: Entry }) {
  const d = e.detail;
  if (!d || typeof d !== "object") return <span className="small muted">{d ? String(d) : "No further details."}</span>;
  const ch: Change[] = Array.isArray(d.changes) ? d.changes : [];
  const rest = Object.entries(d).filter(([k, v]) => k !== "changes" && !(k === "changed" && ch.length) && v != null && v !== "");
  return (
    <div className="stack" style={{ gap: 10 }}>
      {ch.length > 0 && <ChangeTable changes={ch} />}
      {!ch.length && e.action === "product.edit" && e.entity === "product" && e.entity_id && (
        <ChangesSinceApproval pid={e.entity_id}
          intro="This edit was saved before the log recorded each change, so only the sections it touched are known." />
      )}
      {rest.length > 0 && (
        <dl className="kv-list">
          {rest.map(([k, v]) => <Fragment key={k}><dt>{k === "changed" ? "Parts changed" : keyName(k)}</dt>
            <dd>{k === "changed" && Array.isArray(v) ? v.map(fieldName).join(", ") : val(v)}</dd></Fragment>)}
        </dl>
      )}
      {!ch.length && !rest.length && e.action !== "product.edit" && <span className="small muted">No further details.</span>}
    </div>
  );
}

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
  const [size, setSize] = useState(() => { try { const n = Number(localStorage.getItem("cb-audit-size")); return SIZES.includes(n) ? n : 50; } catch { return 50; } });
  useEffect(() => { try { localStorage.setItem("cb-audit-size", String(size)); } catch { /* private window */ } }, [size]);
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
    const p = new URLSearchParams(params); p.set("limit", String(size)); p.set("offset", String(page * size));
    api.get<Result>(`/api/audit?${p}`)
      .then((d) => { if (live) { setData(d); setErr(""); } })
      .catch((e) => live && setErr(e.message))
      .finally(() => live && setLoading(false));
    return () => { live = false; };
  }, [params, page, size, tick]);

  const filtered = Boolean(qLive || user || action || from || to || product);
  const clear = () => { setQ(""); setQLive(""); setUser(""); setAction(""); setFrom(""); setTo(""); onProduct(null); };
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / size));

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
            : data.items.length === 0 ? <div className="empty-state" style={{ height: 160 }}>{filtered ? "Nothing matches these filters." : "Nothing recorded yet. Actions appear here as people use Datasheet Builder."}</div>
            : (
              <table className="audit-tbl">
                <thead><tr><th className="sl">Sl.No</th><th>When</th><th className="who">Who</th><th>Action</th><th>Product</th><th className="details">Details</th></tr></thead>
                <tbody>
                  {data.items.map((e, n) => (
                    <Fragment key={e.id}>
                      <tr className="arow" onClick={() => setOpen(open === e.id ? null : e.id)} title="Click for full details">
                        <td className="sl" data-label="Sl.No">{page * size + n + 1}</td>
                        <td className="when" data-label="When">{fmtWhen(e.last_at)}
                          {e.count > 1 && <small>{e.count} saves since {fmtWhen(e.at)}</small>}</td>
                        <td className="who" data-label="Who">{e.user_name}<small>{e.user_email}</small></td>
                        <td className="act-cell" data-label="Action"><span className={`act ${e.action.replace(".", "-")}`}>{e.action_label}</span></td>
                        <td className="prod-cell" data-label="Product">{e.entity_id && (e.entity === "product" || e.entity === "mail") && names[e.entity_id]
                          ? <>
                              <a href={`#/p/${encodeURIComponent(e.entity_id)}`} onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); openProduct(e.entity_id); }}>{e.entity_name || names[e.entity_id]}</a>
                              {!product && <div><button className="linkbtn small only-this" onClick={(ev) => { ev.stopPropagation(); onProduct(e.entity_id); }} title="Show only this product's history">only this product</button></div>}
                            </>
                          : e.entity === "product" && e.entity_name ? e.entity_name
                          : <span className="muted">—</span>}
                        </td>
                        <td className="details" data-label="Details"><DetailSummary e={e} /></td>
                      </tr>
                      {open === e.id && (
                        <tr className="detail"><td colSpan={6}>
                          <div className="small muted" style={{ marginBottom: 6 }}>
                            First: {fmtWhen(e.at)} · Last: {fmtWhen(e.last_at)} · Action key <span className="kbd">{e.action}</span>{e.entity_id && <> · Item id <span className="kbd">{e.entity_id}</span></>}{e.ip && <> · IP {e.ip}</>}
                          </div>
                          <DetailFull e={e} />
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
            <div className="row" style={{ gap: 8 }}>
              <span className="small muted">Showing <b>{page * size + 1}–{Math.min(total, (page + 1) * size)}</b> of <b>{total}</b> · newest first</span>
              <label className="small muted row" style={{ gap: 6 }}>Rows per page
                <select className="select pg-size" value={size} onChange={(e) => { setSize(Number(e.target.value)); setPage(0); }}>
                  {SIZES.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </label>
            </div>
            {pages > 1 && (
              <div className="pg" role="navigation" aria-label="Audit log pages">
                <button className="pg-btn" disabled={page === 0} onClick={() => setPage(0)} title="First page"><ChevronsLeft size={15} /></button>
                <button className="pg-btn" disabled={page === 0} onClick={() => setPage(page - 1)} title="Previous page"><ChevronLeft size={15} /></button>
                {pageList(page, pages).map((p, k) => p < 0
                  ? <span key={`gap${k}`} className="pg-gap">…</span>
                  : <button key={p} className={`pg-btn ${p === page ? "on" : ""}`} onClick={() => setPage(p)} aria-current={p === page ? "page" : undefined}>{p + 1}</button>)}
                <button className="pg-btn" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)} title="Next page"><ChevronRight size={15} /></button>
                <button className="pg-btn" disabled={page + 1 >= pages} onClick={() => setPage(pages - 1)} title="Last page"><ChevronsRight size={15} /></button>
                <span className="small muted" style={{ marginLeft: 6 }}>Go to</span>
                <input className="input pg-go" type="number" min={1} max={pages} placeholder={String(page + 1)}
                  onKeyDown={(e) => { if (e.key === "Enter") { const v = Number((e.target as HTMLInputElement).value); if (v >= 1 && v <= pages) { setPage(v - 1); (e.target as HTMLInputElement).value = ""; } } }}
                  title={`Type a page number (1–${pages}) and press Enter`} />
              </div>
            )}
          </div>
        )}      </div>
    </div>
  );
}
