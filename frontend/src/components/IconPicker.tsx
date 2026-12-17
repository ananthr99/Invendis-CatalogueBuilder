import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { iconUrl } from "../api";

/** Pick a built-in symbol or an uploaded logo (logo:<name>), shown as pictures instead of names. */
export function IconPicker({ value, icons, logos, onChange }: { value: string; icons: string[]; logos: string[]; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [open]);
  const item = (n: string) => (
    <button key={n} type="button" className={n === value ? "on" : ""} onClick={() => { onChange(n); setOpen(false); }} title={n}>
      <img src={iconUrl(n)} alt="" /><span>{n.replace("logo:", "")}</span>
    </button>
  );
  return (
    <div className="ipick" ref={ref}>
      <button type="button" className="ipick-btn" onClick={() => setOpen(!open)}>
        {value ? <img src={iconUrl(value)} alt="" /> : null}
        <span style={{ flex: 1, textAlign: "left" }}>{value ? value.replace("logo:", "logo · ") : "Choose…"}</span>
        <ChevronDown size={14} />
      </button>
      {open && (
        <div className="ipick-pop">
          <div className="sep">Symbols</div>
          {icons.map(item)}
          {logos.length > 0 && <div className="sep">Logo library</div>}
          {logos.map(item)}
        </div>
      )}
    </div>
  );
}
