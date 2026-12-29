import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useRef,
  useState,
} from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Info,
  Upload,
  X,
  XCircle,
} from "lucide-react";
import { fmtWhen } from "./api";
import type { Status } from "./api";

// ------------------------------------------------------------------ toasts + confirm dialog (app-wide)
type Toast = { id: number; text: string; err?: boolean };
type ConfirmOpts = {
  title: string;
  body?: ReactNode;
  ok?: string;
  danger?: boolean;
};
const Ctx = createContext<{
  toast: (t: string, err?: boolean) => void;
  confirm: (o: ConfirmOpts) => Promise<boolean>;
}>(null!);
export const useUI = () => useContext(Ctx);

export function UIProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [dlg, setDlg] = useState<
    (ConfirmOpts & { resolve: (v: boolean) => void }) | null
  >(null);
  const n = useRef(0);
  const toast = useCallback((text: string, err = false) => {
    const id = ++n.current;
    setToasts((t) => [...t, { id, text, err }]);
    setTimeout(
      () => setToasts((t) => t.filter((x) => x.id !== id)),
      err ? 7000 : 3500,
    );
  }, []);
  const confirm = useCallback(
    (o: ConfirmOpts) =>
      new Promise<boolean>((resolve) => setDlg({ ...o, resolve })),
    [],
  );
  const close = (v: boolean) => {
    dlg?.resolve(v);
    setDlg(null);
  };
  return (
    <Ctx.Provider value={{ toast, confirm }}>
      {children}
      <div className="toasts">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.err ? "err" : ""}`}>
            {t.err ? <XCircle size={17} /> : <CheckCircle2 size={17} />}
            <span>{t.text}</span>
          </div>
        ))}
      </div>
      {dlg && (
        <Modal
          title={dlg.title}
          onClose={() => close(false)}
          size="sm"
          footer={
            <>
              <button className="btn" onClick={() => close(false)}>
                Cancel
              </button>
              <button
                className={`btn ${dlg.danger ? "danger" : "primary"}`}
                onClick={() => close(true)}
                autoFocus
              >
                {dlg.ok || "OK"}
              </button>
            </>
          }
        >
          {dlg.body && (
            <div className="muted" style={{ lineHeight: 1.5 }}>
              {dlg.body}
            </div>
          )}
        </Modal>
      )}
    </Ctx.Provider>
  );
}

export function Modal({
  title,
  children,
  footer,
  onClose,
  size,
  top,
}: {
  title: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  onClose: () => void;
  size?: "sm";
  top?: ReactNode;
}) {
  return (
    <div
      className="backdrop"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className={`modal ${size || ""}`}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="iconbtn" onClick={onClose} title="Close">
            <X size={18} />
          </button>
        </div>
        {top}
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ small pieces
export const STATUS_LABEL: Record<Status, string> = {
  pending: "Awaiting approval",
  changes: "Changes requested",
  approved: "Completed",
  edited: "Reopened",
  draft: "Draft",
  new: "Not started",
};

export function Pill({ status }: { status: Status }) {
  return (
    <span className={`pill ${status}`}>
      {STATUS_LABEL[status]}
      {status === "approved" ? " 🔒" : status === "pending" ? " ⏳" : ""}
    </span>
  );
}

export function Alert({
  kind = "info",
  children,
}: {
  kind?: "ok" | "warn" | "err" | "info";
  children: ReactNode;
}) {
  const I = { ok: CheckCircle2, warn: AlertTriangle, err: XCircle, info: Info }[
    kind
  ];
  return (
    <div className={`alert ${kind}`}>
      <I size={16} />
      <div>{children}</div>
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
  style,
}: {
  label: ReactNode;
  hint?: ReactNode;
  children: ReactNode;
  style?: React.CSSProperties;
}) {
  return (
    <div className="field" style={style}>
      <label>{label}</label>
      {children}
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function Toggle({
  on,
  onChange,
  title,
}: {
  on: boolean;
  onChange: (v: boolean) => void;
  title?: string;
}) {
  return (
    <button
      type="button"
      className={`toggle ${on ? "on" : ""}`}
      onClick={() => onChange(!on)}
      title={title}
      aria-pressed={on}
    />
  );
}

export function Seg<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: [T, string][];
  onChange: (v: T) => void;
}) {
  return (
    <div className="seg">
      {options.map(([v, l]) => (
        <button
          type="button"
          key={v}
          className={v === value ? "on" : ""}
          onClick={() => onChange(v)}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

export function Card({
  title,
  sub,
  children,
  right,
}: {
  title?: ReactNode;
  sub?: ReactNode;
  children: ReactNode;
  right?: ReactNode;
}) {
  return (
    <div className="card">
      {(title || right) && (
        <div
          className="row"
          style={{ justifyContent: "space-between", alignItems: "flex-start" }}
        >
          <div>
            {title && <h3>{title}</h3>}
            {sub && <p className="sub">{sub}</p>}
          </div>
          {right}
        </div>
      )}
      {!title && sub && <p className="sub">{sub}</p>}
      {children}
    </div>
  );
}

/** Click or drop a file. */
export function Drop({
  accept,
  label,
  onFile,
  small,
}: {
  accept: string;
  label: ReactNode;
  onFile: (f: File) => void;
  small?: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      className={`drop ${over ? "over" : ""}`}
      style={small ? { padding: 10 } : undefined}
      onClick={() => ref.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
    >
      <Upload size={small ? 16 : 20} />
      <div>{label}</div>
      <input
        ref={ref}
        type="file"
        accept={accept}
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = "";
        }}
      />
    </div>
  );
}

/** A date and time, "dd-mm-yyyy hh:mm:ss" (24-hour, India time). In narrow table cells it wraps only between the date and
 *  the time. */
export function When({ iso }: { iso?: string | null }) {
  if (!iso) return null;
  const s = fmtWhen(iso);
  const i = s.indexOf(" ");
  if (i < 0) return <>{s}</>;
  return <span className="when-dt"><span>{s.slice(0, i)}</span> <span>{s.slice(i + 1)}</span></span>;
}
