import { useEffect, useState } from "react";
import { Download, Eye, FileCheck2, Hammer, Loader2, Save } from "lucide-react";
import { api, apiUrl, fmtWhen, Job, waitJob } from "./api";
import { CustomCatalogues } from "./CustomCatalogues";
import { JobBar } from "./SettingsPage";
import { Alert, Card, Field, Seg, useUI } from "./ui";

type Scanned = { page: number; pdf: string; product: string; category: string };
type LastBuild = { pdf_name: string; built_at: string; page_count: number; product_count: number; categories: string[]; exists: boolean };
const DOWNLOAD_URL = apiUrl("/api/master-catalogue/download");
const COVER: [string, string, boolean?][] = [["eyebrow", "Eyebrow label (red text above title)"], ["title_top", "Title line 1 (large, light)"],
  ["title_main", "Title line 2 (large, bold)"], ["year", "Year"], ["tagline", "Tagline (below year)"]];
const CONTACT: [string, string, boolean?][] = [["company", "Company name"], ["address", "Address", true], ["email", "Email"],
  ["phone", "Phone"], ["website", "Website"], ["footer_tag", "Bottom bar tagline"]];

/** Catalogues: the Master Catalogue (every approved main product, no variants) and custom catalogues
 * (CustomCatalogues.tsx). #/master and #/master/custom. */
export function MasterPage({ tab = "master" }: { tab?: "master" | "custom" }) {
  return (
    <div className="page-scroll"><div className="page-inner">
      <div><h1 className="page-title">Catalogues</h1>
        <div className="muted">Merge approved datasheets into one PDF with a cover and an index. Pages are numbered by their place in the
          catalogue; a product's own PDF has no page number.</div></div>
      <div className="cat-tabs"><Seg value={tab} options={[["master", "Master Catalogue"], ["custom", "Custom catalogues"]]}
        onChange={(t) => { location.hash = t === "custom" ? "/master/custom" : "/master"; }} /></div>
      {tab === "custom" ? <CustomCatalogues /> : <MasterCatalogue />}
    </div></div>
  );
}

/** Master Catalogue: design the cover & index pages, preview them, then merge every approved main product's datasheet into one PDF. */
function MasterCatalogue() {
  const { toast } = useUI();
  const [s, setS] = useState<Record<string, any> | null>(null);
  const [inv, setInv] = useState(""); const [sil, setSil] = useState(""); const [outDir, setOutDir] = useState("");
  const [scanned, setScanned] = useState<Scanned[]>([]);
  const [skipped, setSkipped] = useState<string[]>([]);   // folders left out: not an approved datasheet
  const [prev, setPrev] = useState<{ cover: string; index: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState(false);
  const [fname, setFname] = useState("master_catalogue.pdf");
  const [job, setJob] = useState<Job | null>(null);
  const [result, setResult] = useState<any>(null);
  const [last, setLast] = useState<LastBuild | null>(null);

  useEffect(() => {
    api.get("/api/master-catalogue").then((d) => { setS(d.settings); setInv(d.defaults.inv_logo); setSil(d.defaults.sil_logo); setOutDir(d.defaults.output_dir); setLast(d.last_build); });
  }, []);
  const [scanning, setScanning] = useState(false);
  const [rescan, setRescan] = useState(0);        // after saving: the order and page numbers follow the settings
  useEffect(() => {
    if (!outDir) return;
    let live = true;
    const t = setTimeout(() => {
      setScanning(true);
      api.get(`/api/master-catalogue/scan?output_dir=${encodeURIComponent(outDir)}`)
        .then((d) => { if (live) { setScanned(d.products); setSkipped(d.skipped || []); } }).finally(() => live && setScanning(false));
    }, 400);
    return () => { live = false; clearTimeout(t); };
  }, [outDir, rescan]);
  if (!s) return <div className="empty-state"><Loader2 className="spin" /></div>;

  const set = (k: string, v: any) => setS({ ...s, [k]: v });
  const nameOv: Record<string, string> = s.name_overrides || {};
  const catOv: Record<string, string> = s.cat_overrides || {};
  const knownCats = [...new Set([...String(s.cat_order || "").split(",").map((c) => c.trim()).filter(Boolean), ...scanned.map((r) => catOv[r.product] || r.category)])];
  const setName = (p: string, v: string) => { const n = { ...nameOv }; if (v !== p) n[p] = v; else delete n[p]; set("name_overrides", n); };
  const setCat = (r: Scanned, v: string) => { const n = { ...catOv }; if (v !== r.category) n[r.product] = v; else delete n[r.product]; set("cat_overrides", n); };

  const save = async () => { await api.put("/api/master-catalogue/settings", s); toast("Settings saved."); setRescan((n) => n + 1); };
  const preview = async () => {
    setBusy(true);
    try { setPrev(await api.post("/api/master-catalogue/preview", { settings: s, inv_logo: inv, sil_logo: sil, output_dir: outDir })); }
    catch (e: any) { toast(e.message, true); setPrev(null); } finally { setBusy(false); }
  };
  const build = async () => {
    setResult(null);
    try {
      const j = await waitJob(await api.post<Job>("/api/master-catalogue/build", { settings: s, inv_logo: inv, sil_logo: sil, output_dir: outDir, filename: fname }), setJob);
      setResult(j.result);
      setLast({ ...j.result, exists: true });
    } catch (e: any) { toast(`Build failed: ${e.message}`, true); }
  };
  const field = ([k, label, area]: [string, string, boolean?]) => (
    <Field key={k} label={label}>{area ? <textarea className="textarea" style={{ minHeight: 64 }} value={s[k] ?? ""} onChange={(e) => set(k, e.target.value)} />
      : <input className="input" value={s[k] ?? ""} onChange={(e) => set(k, e.target.value)} />}</Field>
  );

  return (
    <>
      <div className="muted">Every <b>approved</b> main product's datasheet (variants are left out), by category in the order set below, then by
        each product's <b>Position</b>. Design the cover and index pages, preview them, then build.</div>

      {last && <Card title="Latest Master Catalogue">
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
          <div className="row" style={{ gap: 10 }}>
            <FileCheck2 size={22} color={last.exists ? "var(--ok)" : "var(--muted)"} />
            <div><b>{last.pdf_name}</b>
              <div className="small muted">Built {fmtWhen(last.built_at)} · {last.page_count} pages · {last.product_count} products</div></div>
          </div>
          {last.exists ? <a className="btn primary" href={`${DOWNLOAD_URL}?v=${encodeURIComponent(last.built_at || "")}`}><Download size={15} />Download PDF</a>
            : <span className="small muted">The PDF is no longer on the server — build it again below.</span>}
        </div>
      </Card>}

      <Card title="Logos & output">
        <div className="grid3">
          <Field label="Invendis logo path"><input className="input" value={inv} onChange={(e) => setInv(e.target.value)} /></Field>
          <Field label="SILBO logo path"><input className="input" value={sil} onChange={(e) => setSil(e.target.value)} /></Field>
          <Field label="Output folder" hint={scanning ? "Reading the approved datasheets…" : `${scanned.length} approved main-product datasheets · the PDF is saved beside this folder`}><input className="input" value={outDir} onChange={(e) => setOutDir(e.target.value)} /></Field>
        </div>
      </Card>

      <Card title="Cover page">
        <div className="grid2"><div className="stack">{COVER.map(field)}</div><div className="stack">{CONTACT.map(field)}</div></div>
      </Card>

      <Card title="Pages of each product" sub="For products whose datasheet has additional pages (drawings, views…). Save the settings, then build.">
        <div className="row" style={{ gap: 12, flexWrap: "wrap" }}>
          <Seg value={s.pages_mode === "all" ? "all" : "first"} onChange={(v) => set("pages_mode", v)}
            options={[["first", "First page only"], ["all", "All pages"]]} />
          <span className="small muted">{s.pages_mode === "all"
            ? "Products with additional pages go in with all their pages; the page numbers and the index count them."
            : "Every product goes in with its one-page datasheet, as before."}</span>
        </div>
      </Card>

      <Card title="Index page">
        <div className="stack">
          <div className="grid2" style={{ gridTemplateColumns: "1fr 2fr" }}>
            {field(["index_title", "Index page heading"])}
            <Field label="Category display order (comma-separated)" hint="Sections appear in this order. Products not matching any listed category go at the end.">
              <input className="input" value={s.cat_order ?? ""} onChange={(e) => set("cat_order", e.target.value)} /></Field>
          </div>
          <div><b>Product → category & name</b><div className="small muted">Edit the display name or category for any row. Changes apply only to the index page, not the datasheet PDFs.</div></div>
          {scanned.length ? <div className="tbl"><table>
            <thead><tr><th style={{ width: 60 }} title="The page it will be on (after saving the settings)">Page</th><th>Product (from PDF)</th><th>Display name</th><th style={{ width: 200 }}>Category</th></tr></thead>
            <tbody>{scanned.map((r) => (
              <tr key={r.pdf}><td style={{ paddingLeft: 10 }}>{r.page}</td><td style={{ paddingLeft: 10 }}>{r.product}</td>
                <td><input type="text" value={nameOv[r.product] ?? r.product} onChange={(e) => setName(r.product, e.target.value)} /></td>
                <td><select className="select" style={{ padding: "5px 8px" }} value={catOv[r.product] ?? r.category} onChange={(e) => setCat(r, e.target.value)}>
                  {knownCats.map((c) => <option key={c}>{c}</option>)}</select></td></tr>
            ))}</tbody></table></div>
            : scanning ? <div className="small muted row" style={{ gap: 6 }}><Loader2 size={14} className="spin" />Reading the approved datasheets…</div>
            : <div className="small muted">(No approved datasheets yet: approve products first.)</div>}
          {skipped.length > 0 && <Alert kind="info">Left out because they aren't approved (never approved, renamed or deleted products, or files copied in by hand): {skipped.join(", ")}</Alert>}
        </div>
      </Card>

      <div className="row">
        <button className="btn primary" disabled={busy} onClick={preview}>{busy ? <Loader2 size={15} className="spin" /> : <Eye size={15} />}Preview cover & index</button>
        <button className="btn" onClick={save}><Save size={15} />Save settings</button>
      </div>

      {prev && <Card title="Preview">
        <div className="preview-imgs">
          <div><b className="small">Cover page</b><img src={`data:image/png;base64,${prev.cover}`} alt="Cover" /></div>
          <div><b className="small">Index page</b><img src={`data:image/png;base64,${prev.index}`} alt="Index" /></div>
        </div>
      </Card>}

      {prev && <Card title="Approve & merge">
        <div className="stack">
          <label className="check"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />I have reviewed the cover and index pages and approve them</label>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <Field label="Output filename" style={{ width: 300 }}><input className="input" value={fname} onChange={(e) => setFname(e.target.value)} /></Field>
            <button className="btn success" disabled={!ok || job?.status === "running"} onClick={build}><Hammer size={15} />Build Master Catalogue</button>
            {job && <JobBar job={job} />}
          </div>
          {result && <Alert kind="ok">
            <b>{result.page_count} pages · {result.product_count} products</b><div className="small">Categories: {result.categories.join(", ")}</div>
            <div style={{ marginTop: 8 }}><a className="btn primary sm" href={`${DOWNLOAD_URL}?v=${encodeURIComponent(result.built_at || "")}`}><Download size={14} />Download {result.pdf_name}</a></div>
          </Alert>}
        </div>
      </Card>}
    </>
  );
}
