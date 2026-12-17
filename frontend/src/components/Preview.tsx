import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { api, Rec } from "../api";

const W = 794, H = 1123;   // one A4 page at 96 dpi, as the template lays it out

/** Live preview of the catalogue page: the real template, re-rendered as you edit, scaled to fit. */
export function Preview({ rec }: { rec: Rec }) {
  const [html, setHtml] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0.5);
  const seq = useRef(0);

  useEffect(() => {
    const n = ++seq.current;
    const t = setTimeout(async () => {
      setBusy(true);
      try {
        const h = await api.post<string>("/api/records/preview", rec);
        if (n === seq.current) { setHtml(h); setErr(""); }
      } catch (e: any) {
        if (n === seq.current) setErr(e.message);
      } finally {
        if (n === seq.current) setBusy(false);
      }
    }, 350);
    return () => clearTimeout(t);
  }, [rec]);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => setScale(Math.min((el.clientWidth - 24) / W, (el.clientHeight - 24) / H));
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return (
    <div className="prev-box" ref={box}>
      {err && <div className="alert err" style={{ position: "absolute", left: 12, right: 12, top: 12, zIndex: 2 }}>Preview failed: {err}</div>}
      <div className="prev-page" style={{ width: W * scale, height: H * scale }}>
        <iframe title="Catalogue preview" srcDoc={html} sandbox="allow-scripts"
          style={{ width: W, height: H, transform: `scale(${scale})` }} />
      </div>
      {busy && <div className="prev-loading"><Loader2 size={13} className="spin" />Updating preview</div>}
    </div>
  );
}
