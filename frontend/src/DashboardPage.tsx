// Dashboard (the landing page): every datasheet that is approved or being worked on, variants nested under their
// main product, with its status (a pill), who created, reviewed and approved it, and PDF / Word downloads (only
// while it is Approved); plus the catalogues: the latest Master Catalogue and every custom catalogue built on the
// Catalogues page, to download.
// Everyone signed in sees it, including viewers (any @invendis.com account not added in Settings).
import { Fragment, useEffect, useMemo, useState } from "react";
import { BookOpen, ChevronDown, ChevronRight, Download, FileDown, LayoutDashboard, Library, Loader2, Search } from "lucide-react";
import { api, apiUrl, fmtWhen } from "./api";
import { Alert, When } from "./ui";
import { DownloadButton } from "./components/DownloadButton";

type Stage = { key: "approved" | "needs" | "edited" | "review" | "reviewed" | "approval" | "changes" | "new"; label: string;
  current?: boolean }; // current: still needs its review; its current files stay downloadable
type Row = {
  id: string; name: string; cat: string; status: Stage; downloadable: boolean; files_missing?: boolean;
  approved: boolean; pdf: boolean; docx: boolean;
  pdf_name: string | null; docx_name: string | null; approved_at: string | null; approved_by: string | null;
  full: { pages: number; pdf_name: string | null; docx_name: string | null } | null;   // the all-pages version
  sent_by: string | null; reviewed_by: string[]; created_by: string | null; created_at: string | null; created_how: "created" | "reopened" | null; imported: boolean;
};
type Main = Row & { variants: Row[] };
type Custom = { id: string; name: string; created_by: string | null; created_at: string; built_at: string;
  product_count: number; page_count: number; file_name: string; exists: boolean };
type Data = { products: Main[]; catalogues: Custom[];
  master: { exists: boolean; pdf_name?: string; built_at?: string; page_count?: number; product_count?: number; built_by?: string | null } };
const SHOW_CATALOGUES = 5;      // newest first; "Show all" for the rest

const dl = (id: string, kind: "pdf" | "docx" | "full-pdf" | "full-docx") =>
  apiUrl(`/api/dashboard/download/${encodeURIComponent(id)}/${kind}`);

/** Why the downloads are greyed out. */
const lockedWhy = (r: Row) =>
  r.status.key === "approved" && r.files_missing
    ? "The approved PDF and Word files are missing on the server (moved or deleted). Management can rebuild them from the datasheet's page."
    : !r.approved ? "Not approved yet: downloads become available once it is approved"
    : r.status.key === "edited" ? "A new version is being edited: downloads return once it is approved"
    : `${r.status.label}: no downloads while it is in a review. They are available once it is approved`;

function Cells({ r, member, open, variant }: { r: Row; member: boolean; open?: (id: string) => void; variant?: boolean }) {
  return (
    <>
      <td className="db-status" data-label="Status"><span className={`db-pill ${r.status.key}`}>{r.status.label}</span></td>
      <td className="db-created" data-label="Created/Reopened by">
        {r.created_by ? <>{r.created_by}<div className="small muted">{r.created_how === "reopened" ? "Reopened " : "Created "}<When iso={r.created_at} /></div></>
          : <span className="small muted">{r.imported ? "Imported" : "—"}</span>}
      </td>
      <td className="db-reviewed" data-label="Reviewed by">{r.reviewed_by.length ? r.reviewed_by.join(", ") : <span className="small muted">{r.approved ? "—" : ""}</span>}</td>
      <td className="db-approved" data-label="Approved by">{r.approved_by || <span className="small muted">{r.approved ? "—" : "Not approved yet"}</span>}</td>
      <td className="db-date" data-label="Last approved"><When iso={r.approved_at} /></td>
      <td className="db-dl" data-label="Download">
        {r.status.key === "approved" && r.files_missing && <span className="db-missing" title={lockedWhy(r)}>files missing</span>}
        {r.downloadable ? (
          <>
            {r.pdf && <DownloadButton href={dl(r.id, "pdf")} fullHref={r.full?.pdf_name ? dl(r.id, "full-pdf") : null} pages={r.full?.pages}
              icon={<Download size={13} />} label="PDF" title={(r.status.current ? "Current version, not yet reviewed: " : "") + (r.pdf_name || "PDF")} />}
            {r.docx && <DownloadButton href={dl(r.id, "docx")} fullHref={r.full?.docx_name ? dl(r.id, "full-docx") : null} pages={r.full?.pages}
              icon={<FileDown size={13} />} label="Word" title={(r.status.current ? "Current version, not yet reviewed: " : "") + (r.docx_name || "Word")} />}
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
  const [allCats, setAllCats] = useState(false);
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
        <h1 className="page-title"><LayoutDashboard size={22} style={{ verticalAlign: -3, marginRight: 8 }} />Dashboard</h1>
        <div className="small muted" style={{ marginTop: -6, marginBottom: 14 }}>
          The catalogues, and every product datasheet with its status. A datasheet's PDF and Word can be downloaded while
          it is <b>Approved</b>; while a new version is being edited or reviewed they are greyed out.
        </div>
        {err && <Alert kind="err">{err}</Alert>}
        {!data ? <div className="row-msg"><Loader2 className="spin" size={18} />Loading…</div> : (
          <>
            <h2 className="db-h2">Catalogues</h2>
            <div className="db-wrap db-cats">
              <table className="db">
                <thead><tr><th className="db-name">Catalogue</th><th>Created by</th><th>Date</th><th>Contents</th><th>Download</th></tr></thead>
                <tbody>
                  <tr className="db-main">
                    <td className="db-name"><BookOpen size={15} className="db-cat-icon" /><b>Master Catalogue</b>
                      <div className="small muted">Every approved product</div></td>
                    <td data-label="Built by">{data.master.exists ? data.master.built_by || "—" : ""}</td>
                    <td data-label="Built" className="db-date">{data.master.exists ? <When iso={data.master.built_at} /> : ""}</td>
                    <td data-label="Contents">{data.master.exists ? `${data.master.product_count} products · ${data.master.page_count} pages` : <span className="small muted">Not built yet</span>}</td>
                    <td className="db-dl" data-label="Download">
                      {data.master.exists ? <a className="btn sm" href={`${apiUrl("/api/dashboard/master")}?v=${encodeURIComponent(data.master.built_at || "")}`} title={data.master.pdf_name}><Download size={13} />PDF</a>
                        : <button className="btn sm" disabled><Download size={13} />PDF</button>}
                    </td>
                  </tr>
                  {(allCats ? data.catalogues : data.catalogues.slice(0, SHOW_CATALOGUES)).map((c) => (
                    <tr key={c.id} className="db-main">
                      <td className="db-name"><Library size={15} className="db-cat-icon" /><b>{c.name}</b>
                        <div className="small muted">Custom catalogue{c.built_at && c.built_at !== c.created_at ? ` · rebuilt ${fmtWhen(c.built_at)}` : ""}</div></td>
                      <td data-label="Created by">{c.created_by || "—"}</td>
                      <td data-label="Created" className="db-date"><When iso={c.created_at} /></td>
                      <td data-label="Contents">{c.product_count} datasheets · {c.page_count} pages</td>
                      <td className="db-dl" data-label="Download">
                        {c.exists ? <a className="btn sm" href={`${apiUrl(`/api/dashboard/catalogue/${encodeURIComponent(c.id)}`)}?v=${encodeURIComponent(c.built_at || "")}`} title={c.file_name}><Download size={13} />PDF</a>
                          : <span className="db-missing">PDF missing</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {data.catalogues.length > SHOW_CATALOGUES && (
                <div className="db-more"><button className="linkbtn small" onClick={() => setAllCats(!allCats)}>
                  {allCats ? "Show fewer" : `Show all ${data.catalogues.length + 1} catalogues`}</button></div>
              )}
              {!data.catalogues.length && member && (
                <div className="db-more small muted">Custom catalogues built on the <a href="#/master/custom">Catalogues</a> page appear here.</div>
              )}
            </div>

            <h2 className="db-h2">Datasheets</h2>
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
                    <th className="db-name">Product</th><th>Category</th><th>Status</th><th>Created/Reopened by</th><th>Reviewed by</th>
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
