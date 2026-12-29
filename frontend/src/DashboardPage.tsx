// Dashboard (the landing page): every datasheet that is approved or being worked on, variants nested under their
// main product, with its status (a pill), who created, reviewed and approved it, and PDF / Word downloads (only
// while it is Approved); plus the latest Master Catalogue.
// Everyone signed in sees it, including viewers (any @invendis.com account not added in Settings).
import { Fragment, useEffect, useMemo, useState } from "react";
import { BookOpen, ChevronDown, ChevronRight, Download, FileDown, LayoutDashboard, Loader2, Search } from "lucide-react";
import { api, apiUrl, fmtWhen } from "./api";
import { Alert } from "./ui";

type Stage = { key: "approved" | "needs" | "edited" | "review" | "reviewed" | "approval" | "changes" | "new"; label: string;
  current?: boolean }; // current: still needs its review; its current files stay downloadable
type Row = {
  id: string; name: string; cat: string; status: Stage; downloadable: boolean; files_missing?: boolean;
  approved: boolean; pdf: boolean; docx: boolean;
  pdf_name: string | null; docx_name: string | null; approved_at: string | null; approved_by: string | null;
  sent_by: string | null; reviewed_by: string[]; created_by: string | null; created_at: string | null; imported: boolean;
};
type Main = Row & { variants: Row[] };
type Data = { products: Main[]; master: { exists: boolean; pdf_name?: string; built_at?: string; page_count?: number; product_count?: number } };

const dl = (id: string, kind: "pdf" | "docx") => apiUrl(`/api/dashboard/download/${encodeURIComponent(id)}/${kind}`);
const day = (iso: string | null) => (iso ? fmtWhen(iso).replace(/ \d\d:\d\d:\d\d.*$/, "") : "");

/** Why the downloads are greyed out. */
const lockedWhy = (r: Row) =>
  r.status.key === "approved" && r.files_missing
    ? "The approved PDF and Word files are missing on the server (moved or deleted). Management can rebuild them from the datasheet's page."
    : !r.approved ? "Not approved yet: downloads become available once it is approved"
    : `A new version is ${r.status.key === "edited" ? "being edited" : r.status.key === "changes" ? "being changed" : "being reviewed"}: `
      + "downloads return once it is approved";

function Cells({ r, member, open, variant }: { r: Row; member: boolean; open?: (id: string) => void; variant?: boolean }) {
  return (
    <>
      <td className="db-status" data-label="Status"><span className={`db-pill ${r.status.key}`}>{r.status.label}</span></td>
      <td className="db-created" data-label="Created by">
        {r.created_by ? <>{r.created_by}<div className="small muted">{day(r.created_at)}</div></>
          : <span className="small muted">{r.imported ? "Imported" : "—"}</span>}
      </td>
      <td className="db-reviewed" data-label="Reviewed by">{r.reviewed_by.length ? r.reviewed_by.join(", ") : <span className="small muted">{r.approved ? "—" : ""}</span>}</td>
      <td className="db-approved" data-label="Approved by">{r.approved_by || <span className="small muted">{r.approved ? "—" : "Not approved yet"}</span>}</td>
      <td className="db-date" data-label="Last approved" title={r.approved_at ? fmtWhen(r.approved_at) : ""}>{day(r.approved_at)}</td>
      <td className="db-dl" data-label="Download">
        {r.status.key === "approved" && r.files_missing && <span className="db-missing" title={lockedWhy(r)}>files missing</span>}
        {r.downloadable ? (
          <>
            {r.pdf && <a className="btn sm" href={dl(r.id, "pdf")} title={(r.status.current ? "Current version, not yet reviewed: " : "") + (r.pdf_name || "PDF")}><Download size={13} />PDF</a>}
            {r.docx && <a className="btn sm" href={dl(r.id, "docx")} title={(r.status.current ? "Current version, not yet reviewed: " : "") + (r.docx_name || "Word")}><FileDown size={13} />Word</a>}
          </>
        ) : (
          <>
            <button className="btn sm" disabled title={lockedWhy(r)}><Download size={13} />PDF</button>
            <button className="btn sm" disabled title={lockedWhy(r)}><FileDown size={13} />Word</button>
          </>
        )}
        {member && open && (
          <a className="linkbtn small db-hist" href={`#/history/${encodeURIComponent(r.id)}`} title="Who did what, when">History</a>
        )}
      </td>
    </>
  );
}

export function DashboardPage({ member, openProduct }: { member: boolean; openProduct?: (id: string) => void }) {
  const [data, setData] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  useEffect(() => { api.get<Data>("/api/dashboard").then(setData).catch((e) => setErr(e.message)); }, []);

  const cats = useMemo(() => [...new Set((data?.products || []).map((p) => p.cat).filter(Boolean))].sort(), [data]);
  const rows = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const hit = (r: Row) => words.every((w) => `${r.name} ${r.cat} ${r.approved_by || ""} ${r.reviewed_by.join(" ")} ${r.created_by || ""}`.toLowerCase().includes(w));
    return (data?.products || [])
      .filter((p) => !cat || p.cat === cat)
      .map((p) => ({ p, vs: p.variants.filter(hit), self: hit(p) }))
      .filter((x) => x.self || x.vs.length);
  }, [data, q, cat]);
  const nDatasheets = (data?.products || []).reduce((n, p) => n + (p.approved ? 1 : 0) + p.variants.length, 0);

  return (
    <div className="page-scroll">
      <div className="page-inner db-page">
        <h1 className="page-title"><LayoutDashboard size={22} style={{ verticalAlign: -3, marginRight: 8 }} />Datasheets</h1>
        <div className="small muted" style={{ marginTop: -6, marginBottom: 14 }}>
          Every product datasheet and its status, and the Master Catalogue. PDF and Word can be downloaded while a
          datasheet is <b>Approved</b>; while a new version is being edited or reviewed they are greyed out.
        </div>
        {err && <Alert kind="err">{err}</Alert>}
        {!data ? <div className="row-msg"><Loader2 className="spin" size={18} />Loading…</div> : (
          <>
            <div className="card db-master">
              <BookOpen size={22} color="var(--brand)" />
              <div className="grow">
                <b>Master Catalogue</b>
                <div className="small muted">
                  {data.master.exists
                    ? <>{data.master.product_count} products · {data.master.page_count} pages · built {data.master.built_at ? fmtWhen(data.master.built_at) : ""}</>
                    : "Not built yet."}
                </div>
              </div>
              {data.master.exists && <a className="btn primary" href={apiUrl("/api/dashboard/master")}><Download size={15} />Download PDF</a>}
            </div>

            <div className="row db-tools">
              <div className="db-search">
                <Search size={15} />
                <input className="input" placeholder="Search products, categories, people…" value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <select className="input db-cat" value={cat} onChange={(e) => setCat(e.target.value)}>
                <option value="">All categories</option>
                {cats.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
              <span className="small muted">{nDatasheets} datasheets</span>
            </div>

            <div className="db-wrap">
              <table className="db">
                <thead>
                  <tr>
                    <th className="db-name">Product</th><th>Category</th><th>Status</th><th>Created by</th><th>Reviewed by</th>
                    <th>Approved by</th><th>Last approved</th><th>Download</th>
                  </tr>
                </thead>
                <tbody>
                  {!rows.length && <tr><td colSpan={8} className="small muted db-none">No datasheets match.</td></tr>}
                  {rows.map(({ p, vs }) => {
                    const expanded = open[p.id] ?? !!q.trim();
                    return (
                      <Fragment key={p.id}>
                        <tr className="db-main">
                          <td className="db-name">
                            {p.variants.length ? (
                              <button className="db-fold" onClick={() => setOpen({ ...open, [p.id]: !expanded })}
                                title={expanded ? "Hide the variants" : "Show the variants"}>
                                {expanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                              </button>
                            ) : <span className="db-fold-space" />}
                            {member && openProduct
                              ? <a href={`#/p/${encodeURIComponent(p.id)}`} onClick={(e) => { e.preventDefault(); openProduct(p.id); }}><b>{p.name}</b></a>
                              : <b>{p.name}</b>}
                            {p.variants.length > 0 && <span className="small muted"> · {p.variants.length} variant{p.variants.length === 1 ? "" : "s"}</span>}
                          </td>
                          <td className="small db-cat-cell" data-label="Category">{p.cat}</td>
                          <Cells r={p} member={member} open={openProduct} />
                        </tr>
                        {expanded && vs.map((v) => (
                          <tr key={v.id} className="db-var">
                            <td className="db-name"><span className="db-indent">└</span>
                              {member && openProduct
                                ? <a href={`#/p/${encodeURIComponent(v.id)}`} onClick={(e) => { e.preventDefault(); openProduct(v.id); }}>{v.name}</a>
                                : v.name}
                            </td>
                            <td className="small muted db-cat-cell" data-label="Category">variant</td>
                            <Cells r={v} member={member} open={openProduct} variant />
                          </tr>
                        ))}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
