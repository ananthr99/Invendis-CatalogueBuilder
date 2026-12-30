// Custom catalogues (Catalogues > Custom catalogues): choose approved datasheets (main products and variants), put
// them in order, set the cover text, name it and build one PDF. Every built catalogue is kept in "Saved catalogues"
// for everyone added in Settings: download it again, rebuild it with the latest approved datasheets, or start a new
// one from it. Pages are numbered by their place in the catalogue (a product's own PDF has no page number).
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Copy, Download, Eye, GripVertical, Hammer, Loader2, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { api, apiUrl, fmtWhen, Job, waitJob } from "./api";
import { JobBar } from "./SettingsPage";
import { Alert, Card, Field, useUI, When } from "./ui";

type Choice = { id: string; name: string; category: string; pages: number; full_pages: number; parent: string | null; parent_name: string;
  variant: boolean; newer: boolean; status: string };
type Person = { email: string; name: string };
type Cover = { eyebrow: string; title_top: string; title_main: string; year: string; tagline: string; index_title: string };
type Saved = { id: string; name: string; items: string[]; cover: Cover; created_by: Person; created_at: string;
  built_by: Person; built_at: string; page_count: number; product_count: number; warnings: string[]; exists: boolean;
  file_name: string; changed: number; unavailable: number; can_delete: boolean;
  full: string[] };                    // the datasheets that went in with all their pages (the others: page 1)
type Data = { catalogues: Saved[]; choices: Choice[]; defaults: Cover };

const COVER_FIELDS: [keyof Cover, string][] = [["title_top", "Title line 1"], ["title_main", "Title line 2 (large)"],
  ["year", "Year"], ["tagline", "Tagline"], ["eyebrow", "Label above the title"], ["index_title", "Index page heading"]];
const dlUrl = (c: Saved) => apiUrl(`/api/catalogues/${encodeURIComponent(c.id)}/download?v=${encodeURIComponent(c.built_at || "")}`);

export function CustomCatalogues() {
  const { toast, confirm } = useUI();
  const [data, setData] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [name, setName] = useState("");
  const [cover, setCover] = useState<Cover | null>(null);
  // datasheets with additional pages that go in with all their pages (chosen per datasheet; the others: page 1 only)
  const [full, setFull] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [prev, setPrev] = useState<{ cover: string; index: string; index_pages: number } | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [result, setResult] = useState<any>(null);
  const [busyId, setBusyId] = useState("");             // a saved catalogue being rebuilt
  const [drag, setDrag] = useState<number | null>(null);
  const builder = useRef<HTMLDivElement>(null);

  const load = () => api.get<Data>("/api/catalogues").then((d) => { setData(d); setCover((c) => c || d.defaults); })
    .catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);

  const byId = useMemo(() => Object.fromEntries((data?.choices || []).map((c) => [c.id, c])), [data]);
  const cats = useMemo(() => [...new Set((data?.choices || []).map((c) => c.category))].sort(), [data]);
  const shown = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return (data?.choices || []).filter((c) => (!cat || c.category === cat)
      && words.every((w) => `${c.name} ${c.parent_name} ${c.category}`.toLowerCase().includes(w)));
  }, [data, q, cat]);
  const inList = useMemo(() => new Set(picked), [picked]);
  // pages: cover 1, index from 2 (more index pages for long catalogues: the preview tells), datasheets after it
  const firstPage = 2 + (prev?.index_pages || 1);
  const pagesOf = (id: string) => { const c = byId[id]; return c ? (full.has(id) && c.full_pages ? c.full_pages : c.pages || 1) : 1; };
  const pageOf = useMemo(() => {
    const out: Record<string, number> = {};
    let pg = firstPage;
    for (const id of picked) { out[id] = pg; pg += pagesOf(id); }
    return out;
  }, [picked, byId, firstPage, full]);
  const extraIds = picked.filter((id) => (byId[id]?.full_pages || 0) > 1);    // the ones with a choice to make
  const fullList = () => picked.filter((id) => full.has(id));

  if (err) return <Alert kind="err">{err}</Alert>;
  if (!data || !cover) return <div className="row-msg"><Loader2 className="spin" size={18} />Loading…</div>;

  const changed = () => { setPrev(null); setResult(null); };
  const toggle = (id: string) => { setPicked(inList.has(id) ? picked.filter((x) => x !== id) : [...picked, id]); changed(); };
  const addShown = () => { setPicked([...picked, ...shown.map((c) => c.id).filter((id) => !inList.has(id))]); changed(); };
  const move = (from: number, to: number) => {
    if (to < 0 || to >= picked.length || from === to) return;
    const next = [...picked];
    const [x] = next.splice(from, 1);
    next.splice(to, 0, x);
    setPicked(next); changed();
  };
  const setC = (k: keyof Cover, v: string) => { setCover({ ...cover, [k]: v }); setPrev(null); };
  const setAll = (id: string, on: boolean) => {
    const next = new Set(full); if (on) next.add(id); else next.delete(id);
    setFull(next); changed();
  };
  const setEvery = (on: boolean) => { setFull(on ? new Set(extraIds) : new Set()); changed(); };

  const preview = async () => {
    setPreviewing(true);
    try { setPrev(await api.post("/api/catalogues/preview", { cover, items: picked, full: fullList() })); }
    catch (e: any) { toast(e.message, true); } finally { setPreviewing(false); }
  };
  const build = async () => {
    setResult(null);
    try {
      const j = await waitJob(await api.post<Job>("/api/catalogues/build", { name: name.trim(), cover, items: picked, full: fullList() }), setJob);
      setResult(j.result);
      toast(`"${j.result.name}" is built and saved.`);
      load();
    } catch (e: any) { toast(`Build failed: ${e.message}`, true); }
  };
  const startFrom = (c: Saved) => {
    const ok = c.items.filter((id) => byId[id]);
    setPicked(ok); setName(`${c.name} (copy)`); setFull(new Set((c.full || []).filter((id) => byId[id]))); setCover({ ...data.defaults, ...Object.fromEntries(Object.entries(c.cover || {}).filter(([, v]) => v)) } as Cover);
    setPrev(null); setResult(null); setJob(null);
    if (ok.length < c.items.length) toast(`${c.items.length - ok.length} of its datasheets aren't approved any more and were left out.`, true);
    builder.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const rebuild = async (c: Saved) => {
    if (!(await confirm({ title: `Rebuild "${c.name}"?`, ok: "Rebuild",
      body: <>It is built again with the <b>latest approved version</b> of each of its datasheets, and replaces the current PDF.
        Its name, cover and order stay the same.</> }))) return;
    setBusyId(c.id);
    try {
      const j = await waitJob(await api.post<Job>(`/api/catalogues/${encodeURIComponent(c.id)}/rebuild`), () => {});
      toast(`"${c.name}" rebuilt: ${j.result.product_count} datasheets, ${j.result.page_count} pages.`);
      if (j.result.warnings?.length) toast(j.result.warnings.join(" · "), true);
      load();
    } catch (e: any) { toast(`Rebuild failed: ${e.message}`, true); } finally { setBusyId(""); }
  };
  const del = async (c: Saved) => {
    if (!(await confirm({ title: `Delete "${c.name}"?`, ok: "Delete", danger: true,
      body: "Its PDF is removed from the server for everyone. This can't be undone." }))) return;
    try { await api.del(`/api/catalogues/${encodeURIComponent(c.id)}`); toast("Deleted."); load(); }
    catch (e: any) { toast(e.message, true); }
  };

  const canBuild = !!name.trim() && picked.length > 0 && job?.status !== "running";

  return (
    <>
      <Card title="Saved catalogues" sub="Every custom catalogue built here, newest first. Download one again, rebuild it with the latest approved datasheets, or start a new one from it.">
        {data.catalogues.length ? (
          <div className="db-wrap">
            <table className="db cc-saved">
              <thead><tr><th>Name</th><th>Created by</th><th>Created</th><th>Contents</th><th></th></tr></thead>
              <tbody>
                {data.catalogues.map((c) => (
                  <tr key={c.id}>
                    <td className="db-name">
                      <b>{c.name}</b>
                      {c.changed > 0 && <div className="cc-note" title="Rebuild to use the latest approved versions">
                        {c.changed} datasheet{c.changed === 1 ? " was" : "s were"} approved again since it was built</div>}
                      {c.unavailable > 0 && <div className="cc-note err">{c.unavailable} datasheet{c.unavailable === 1 ? " isn't" : "s aren't"} approved any more</div>}
                      {c.built_at !== c.created_at && <div className="small muted">Rebuilt {fmtWhen(c.built_at)} by {c.built_by?.name}</div>}
                    </td>
                    <td data-label="Created by">{c.created_by?.name}</td>
                    <td data-label="Created" className="db-date"><When iso={c.created_at} /></td>
                    <td data-label="Contents" className="db-date">{c.product_count} datasheets · {c.page_count} pages
                      {(c.full || []).length > 0 && <div className="small muted">{c.full.length} with all their pages</div>}</td>
                    <td className="db-dl cc-actions">
                      {c.exists ? <a className="btn sm primary" href={dlUrl(c)} title={c.file_name}><Download size={13} />PDF</a>
                        : <span className="db-missing">PDF missing: rebuild it</span>}
                      <button className="btn sm" onClick={() => startFrom(c)} title="A new catalogue with the same datasheets, order and cover, to change and build"><Copy size={13} />Start from this</button>
                      <button className="btn sm" disabled={!!busyId} onClick={() => rebuild(c)} title="Build it again with the latest approved datasheets">
                        {busyId === c.id ? <Loader2 size={13} className="spin" /> : <RefreshCw size={13} />}Rebuild</button>
                      {c.can_delete && <button className="btn sm ghost danger" onClick={() => del(c)} title="Delete (you created it, or you are an admin)"><Trash2 size={13} /></button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="small muted">No custom catalogues yet. Build the first one below.</div>}
      </Card>

      <div ref={builder} />
      <Card title="Build a custom catalogue" sub={<>Tick the approved datasheets to include, put them in order, then name it and build. Pages are
        numbered by their place in the catalogue; the index groups them by category.</>}>
        <div className="cc-pick">
          <div className="cc-pane">
            <div className="cc-pane-head"><b>Approved datasheets</b><span className="small muted">{data.choices.length}</span></div>
            <div className="row cc-tools">
              <div className="db-search"><Search size={15} />
                <input className="input" placeholder="Search products and variants…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
              <select className="input db-cat" value={cat} onChange={(e) => setCat(e.target.value)}>
                <option value="">All categories</option>{cats.map((c) => <option key={c}>{c}</option>)}
              </select>
              <button className="btn sm" onClick={addShown} disabled={!shown.some((c) => !inList.has(c.id))}><Plus size={13} />Add all shown</button>
            </div>
            <div className="cc-list">
              {!shown.length && <div className="small muted cc-empty">No approved datasheets match.</div>}
              {shown.map((c) => (
                <label key={c.id} className={`cc-choice${c.variant ? " var" : ""}${inList.has(c.id) ? " on" : ""}`}>
                  <input type="checkbox" checked={inList.has(c.id)} onChange={() => toggle(c.id)} />
                  <span className="grow">
                    {c.variant && <span className="db-indent">└</span>}{c.name}
                    <span className="small muted"> · {c.variant ? `variant of ${c.parent_name}` : c.category}</span>
                    {c.full_pages > 1 && <span className="small muted" title="Its datasheet has additional pages"> · {c.full_pages} pages</span>}
                    {c.newer && <span className="small cc-newer" title={`${c.status}: the last approved version goes in the catalogue`}> · last approved version</span>}
                  </span>
                </label>
              ))}
            </div>
          </div>

          <div className="cc-pane">
            <div className="cc-pane-head"><b>In this catalogue</b><span className="small muted">{picked.length}</span>
              {picked.length > 0 && <button className="linkbtn small" onClick={() => { setPicked([]); changed(); }}>Clear</button>}</div>
            <div className="small muted cc-hint">Drag to reorder, or use the arrows. Page 1 is the cover, then the index.
              {extraIds.length > 0 && <> Datasheets with additional pages: choose <b>1 page</b> or <b>All</b> for each, or set{" "}
                <button className="linkbtn small" onClick={() => setEvery(false)}>all to 1 page</button> /{" "}
                <button className="linkbtn small" onClick={() => setEvery(true)}>all to all pages</button>.</>}</div>
            <ol className="cc-order">
              {!picked.length && <li className="small muted cc-empty">Nothing chosen yet: tick datasheets on the left.</li>}
              {picked.map((id, i) => {
                const c = byId[id];
                return (
                  <li key={id} draggable className={drag === i ? "dragging" : ""}
                    onDragStart={(e) => { setDrag(i); e.dataTransfer.effectAllowed = "move"; }}
                    onDragOver={(e) => { e.preventDefault(); if (drag !== null && drag !== i) { move(drag, i); setDrag(i); } }}
                    onDragEnd={() => setDrag(null)}>
                    <GripVertical size={15} className="cc-grip" />
                    <span className="cc-pg">p.{String(pageOf[id]).padStart(2, "0")}</span>
                    <span className="grow cc-name">{c ? c.name : id}<span className="small muted"> · {c?.variant ? `variant of ${c.parent_name}` : c?.category}</span></span>
                    {(c?.full_pages || 0) > 1 && (
                      <span className="cc-pages" title="This datasheet has additional pages (drawings, views…): put in page 1 only, or all its pages">
                        <button className={!full.has(id) ? "on" : ""} onClick={() => setAll(id, false)}>1 page</button>
                        <button className={full.has(id) ? "on" : ""} onClick={() => setAll(id, true)}>All {c!.full_pages}</button>
                      </span>
                    )}
                    <button className="iconbtn" title="Move up" disabled={i === 0} onClick={() => move(i, i - 1)}><ArrowUp size={14} /></button>
                    <button className="iconbtn" title="Move down" disabled={i === picked.length - 1} onClick={() => move(i, i + 1)}><ArrowDown size={14} /></button>
                    <button className="iconbtn" title="Remove" onClick={() => toggle(id)}><X size={14} /></button>
                  </li>
                );
              })}
            </ol>
          </div>
        </div>

        <div className="cc-cover">
          <Field label="Catalogue name" hint="Shown in Saved catalogues; the download is called this too (.pdf).">
            <input className="input" value={name} maxLength={150} placeholder="e.g. Routers for ACME, March 2027" onChange={(e) => setName(e.target.value)} /></Field>
          <div className="grid3">
            {COVER_FIELDS.map(([k, label]) => (
              <Field key={k} label={label}><input className="input" value={cover[k] ?? ""} onChange={(e) => setC(k, e.target.value)} /></Field>
            ))}
          </div>
          <div className="small muted">The address and contact details on the cover come from the Master Catalogue tab.</div>
        </div>

        <div className="row cc-go">
          <button className="btn" disabled={previewing} onClick={preview}>{previewing ? <Loader2 size={15} className="spin" /> : <Eye size={15} />}Preview cover & index</button>
          <button className="btn success" disabled={!canBuild} onClick={build}
            title={!picked.length ? "Choose at least one datasheet" : !name.trim() ? "Give the catalogue a name" : ""}><Hammer size={15} />Build catalogue</button>
          {job && <JobBar job={job} />}
        </div>
        {result && <Alert kind="ok">
          <b>{result.name}</b>: {result.product_count} datasheets · {result.page_count} pages. Saved above.
          {result.warnings?.length > 0 && <div className="small">{result.warnings.join(" · ")}</div>}
          <div style={{ marginTop: 8 }}><a className="btn primary sm" href={apiUrl(`/api/catalogues/${encodeURIComponent(result.id)}/download`)}><Download size={14} />Download {result.file_name}</a></div>
        </Alert>}
        {prev && <div className="preview-imgs">
          <div><b className="small">Cover page</b><img src={`data:image/png;base64,${prev.cover}`} alt="Cover" /></div>
          <div><b className="small">Index page{prev.index_pages > 1 ? ` (1 of ${prev.index_pages})` : ""}</b><img src={`data:image/png;base64,${prev.index}`} alt="Index" /></div>
        </div>}
      </Card>
    </>
  );
}
