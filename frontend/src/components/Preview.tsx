import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Loader2, Maximize2, Minus, Plus, Scan, X } from "lucide-react";
import { api, Rec } from "../api";

const W = 794, H = 1123;   // one A4 page at 96 dpi, as the template lays it out
const GAP = 24;            // between pages, in "All pages" (the template's .page + .page margin)
const STEPS = [1, 1.5, 2, 2.5, 3, 4];   // zoom, as a multiple of "fit the page in the box"

/** Live preview of the datasheet page: the real template, re-rendered as you edit, scaled to fit.
 *  Zoom in (−/Fit/+, or Ctrl + mouse wheel) and scroll around to read the small print; ⛶ shows it full screen.
 *  A datasheet with additional pages: "1 page" / "All pages" switches between its two versions. */
export function Preview({ rec }: { rec: Rec }) {
  const hasExtra = (rec.extra_sections || []).some((s: any) => s?.items?.length);
  const [all, setAll] = useState(false);
  const allPages = hasExtra && all;
  const [html, setHtml] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [full, setFull] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    const n = ++seq.current;
    const t = setTimeout(async () => {
      setBusy(true);
      try {
        const h = await api.post<string>(`/api/records/preview${allPages ? "?full=true" : ""}`, rec);
        if (n === seq.current) { setHtml(h); setErr(""); }
      } catch (e: any) {
        if (n === seq.current) setErr(e.message);
      } finally {
        if (n === seq.current) setBusy(false);
      }
    }, 350);
    return () => clearTimeout(t);
  }, [rec, allPages]);
  const pages = 1 + (html.split('<div class="page xpage">').length - 1);
  const pick = hasExtra ? { all, setAll, pages } : undefined;

  return (
    <>
      <Page html={html} err={err} busy={busy} pick={pick} onFull={() => setFull(true)} />
      {full && (
        <div className="prev-full" onMouseDown={(e) => e.target === e.currentTarget && setFull(false)}>
          <div className="prev-full-box">
            <button className="iconbtn prev-full-close" onClick={() => setFull(false)} title="Close (Esc)"><X size={20} /></button>
            <Page html={html} err={err} busy={busy} pick={pick} start={1.5} onClose={() => setFull(false)} />
          </div>
        </div>
      )}
    </>
  );
}

type Pick = { all: boolean; setAll: (v: boolean) => void; pages: number };

function Page({ html, err, busy, pick, onFull, onClose, start = 1 }: {
  html: string; err: string; busy: boolean; pick?: Pick; onFull?: () => void; onClose?: () => void; start?: number;
}) {
  const n = pick?.all ? pick.pages : 1;
  const HT = n * H + (n - 1) * GAP;      // the iframe's height: every page, one under the other
  const box = useRef<HTMLDivElement>(null);
  const [fit, setFit] = useState(0.5);
  const [zoom, setZoom] = useState(start);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    // one page: fit it whole; several: fit the width (scroll down through the pages)
    const measure = () => setFit(n > 1 ? Math.min((el.clientWidth - 24) / W, 1)
      : Math.min((el.clientWidth - 24) / W, (el.clientHeight - 24) / H));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [n]);
  useEffect(() => {
    if (!onClose) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [onClose]);

  const step = (d: number) => setZoom((z) => {
    const i = STEPS.findIndex((s) => s >= z - 0.001);
    return STEPS[Math.max(0, Math.min(STEPS.length - 1, (i < 0 ? STEPS.length - 1 : i) + d))];
  });
  const scale = fit * zoom;
  const zoomed = zoom > 1;

  return (
    <div className="prev-box" ref={box}
      onWheel={(e) => { if (e.ctrlKey) { e.preventDefault(); step(e.deltaY < 0 ? 1 : -1); } }}>
      {err && <div className="alert err" style={{ position: "absolute", left: 12, right: 12, top: 12, zIndex: 2 }}>Preview failed: {err}</div>}
      <div className={`prev-scroll ${zoomed || n > 1 ? "zoomed" : ""}`}>
        <div className={`prev-page ${n > 1 ? "allpages" : ""}`} style={{ width: W * scale, height: HT * scale }}>
          <iframe title="Datasheet preview" srcDoc={html} sandbox="allow-scripts"
            style={{ width: W, height: HT, transform: `scale(${scale})` }} />
        </div>
      </div>
      {pick && (
        <div className="prev-pages" onMouseDown={(e) => e.stopPropagation()}>
          <button className={!pick.all ? "on" : ""} onClick={() => pick.setAll(false)} title="Page 1 only: the single-page version">1 page</button>
          <button className={pick.all ? "on" : ""} onClick={() => pick.setAll(true)} title="Page 1 and the additional pages">
            All pages{pick.all && pick.pages > 1 ? ` (${pick.pages})` : ""}</button>
        </div>
      )}
      <div className="prev-zoom" onMouseDown={(e) => e.stopPropagation()}>
        <button className="iconbtn" disabled={zoom <= STEPS[0]} onClick={() => step(-1)} title="Zoom out"><Minus size={15} /></button>
        <button className="prev-zoom-pct" onClick={() => setZoom(1)} title="Fit the whole page">
          {zoomed ? `${Math.round(zoom * 100)}%` : <><Scan size={13} />Fit</>}
        </button>
        <button className="iconbtn" disabled={zoom >= STEPS[STEPS.length - 1]} onClick={() => step(1)} title="Zoom in (or Ctrl + mouse wheel)"><Plus size={15} /></button>
        {onFull && <button className="iconbtn" onClick={onFull} title="Full screen"><Maximize2 size={15} /></button>}
      </div>
      {busy && <div className="prev-loading"><Loader2 size={13} className="spin" />Updating preview</div>}
    </div>
  );
}
