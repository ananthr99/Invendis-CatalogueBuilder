// A PDF / Word download button. A datasheet with additional pages has two versions: the button opens a small menu,
// "1 page" (the one-page datasheet) or "All N pages" (with the additional pages).
import { ReactNode, useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

export function DownloadButton({ href, fullHref, pages, icon, label, className = "btn sm", title }: {
  href: string; fullHref?: string | null; pages?: number; icon: ReactNode; label: string; className?: string; title?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    addEventListener("mousedown", close);
    addEventListener("keydown", esc);
    return () => { removeEventListener("mousedown", close); removeEventListener("keydown", esc); };
  }, [open]);
  if (!fullHref) return <a className={className} href={href} title={title}>{icon}{label}</a>;
  return (
    <span className="dl-menu" ref={box}>
      <button type="button" className={className} title={title} aria-haspopup="menu" aria-expanded={open}
        onClick={() => setOpen(!open)}>{icon}{label}<ChevronDown size={13} /></button>
      {open && (
        <span className="dl-menu-list" role="menu">
          <a role="menuitem" href={href} onClick={() => setOpen(false)}>1 page<small>the one-page datasheet</small></a>
          <a role="menuitem" href={fullHref} onClick={() => setOpen(false)}>
            All {pages ? `${pages} ` : ""}pages<small>with the additional pages</small></a>
        </span>
      )}
    </span>
  );
}
