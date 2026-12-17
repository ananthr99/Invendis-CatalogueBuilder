import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown } from "lucide-react";
import { iconUrl } from "../api";

const POP_W = 320, POP_H = 340, GAP = 4, MARGIN = 8;

/** Pick a built-in symbol or an uploaded logo (logo:<name>), shown as pictures instead of names.
 *  The list is drawn on top of the page (portal, fixed position) so tables and scrolling panels can't cut it off;
 *  it opens upwards when there isn't room below the button. */
export function IconPicker({ value, icons, logos, onChange }: { value: string; icons: string[]; logos: string[]; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ left: number; top?: number; bottom?: number; maxH: number } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);

  const place = () => {
    const r = btn.current?.getBoundingClientRect();
    if (!r) return;
    const below = innerHeight - r.bottom - GAP - MARGIN, above = r.top - GAP - MARGIN;
    const left = Math.max(MARGIN, Math.min(r.left, innerWidth - POP_W - MARGIN));
    setPos(below >= Math.min(POP_H, 220) || below >= above
      ? { left, top: r.bottom + GAP, maxH: Math.min(POP_H, below) }
      : { left, bottom: innerHeight - r.top + GAP, maxH: Math.min(POP_H, above) });
  };
  useLayoutEffect(() => { if (open) place(); }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!btn.current?.contains(t) && !pop.current?.contains(t)) setOpen(false);
    };
    const onScroll = (e: Event) => { if (!pop.current?.contains(e.target as Node)) place(); };   // follow the button
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    addEventListener("scroll", onScroll, true);
    addEventListener("resize", place);
    addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", close);
      removeEventListener("scroll", onScroll, true);
      removeEventListener("resize", place);
      removeEventListener("keydown", onKey);
    };
  }, [open]);

  const item = (n: string) => (
    <button key={n} type="button" className={n === value ? "on" : ""} onClick={() => { onChange(n); setOpen(false); }} title={n}>
      <img src={iconUrl(n)} alt="" /><span>{n.replace("logo:", "")}</span>
    </button>
  );
  return (
    <div className="ipick">
      <button type="button" ref={btn} className="ipick-btn" onClick={() => setOpen(!open)} aria-expanded={open}>
        {value ? <img src={iconUrl(value)} alt="" /> : null}
        <span style={{ flex: 1, textAlign: "left" }}>{value ? value.replace("logo:", "logo · ") : "Choose…"}</span>
        <ChevronDown size={14} />
      </button>
      {open && pos && createPortal(
        <div className="ipick-pop" ref={pop} style={{ left: pos.left, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxH, width: POP_W }}>
          <div className="sep">Symbols</div>
          {icons.map(item)}
          {logos.length > 0 && <div className="sep">Logo library</div>}
          {logos.map(item)}
        </div>,
        document.body,
      )}
    </div>
  );
}
