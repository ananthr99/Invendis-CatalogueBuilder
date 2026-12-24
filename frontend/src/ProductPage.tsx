import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CloudOff,
  Download,
  FileDown,
  Hammer,
  Hourglass,
  Loader2,
  Lock,
  MessageSquareWarning,
  Pencil,
  RotateCcw,
  Send,
  Trash2,
  Undo2,
} from "lucide-react";
import {
  api,
  apiUrl,
  baseName,
  contentKey,
  fmtWhen,
  Meta,
  Person,
  Rec,
  ReviewInfo,
  SECTIONS,
  sectionLabel,
  Status,
} from "./api";
import { Preview } from "./components/Preview";
import { Alert, Pill, useUI } from "./ui";
import { useAuth } from "./auth";
import {
  ComplianceSection,
  FooterSection,
  HeaderSection,
  KvSection,
  LayoutSection,
  OrderingSection,
  PhysicalSection,
  SecProps,
  SourcesSection,
  TilesSection,
} from "./editor/sections";

type Opened = {
  id: string;
  status: Status;
  locked: boolean;
  json_file: string;
  custom: boolean;
  cat: string;
  next_to_review: string | null;
  record?: Rec;
  can_approve: boolean;
  approvers: string[];
  review?: ReviewInfo;
  entry?: {
    name: string;
    generated_at: string;
    approval?: { by: Person; at: string; requested_by: Person | null };
    source: string;
    source_text: string;
    locked: boolean;
    pdf_exists: boolean;
    docx_exists: boolean;
    pdf_name: string | null;
    docx_name: string | null;
    has_saved_record: boolean;
  };
};
type BuildInfo = {
  density: number;
  overflow_px: number;
  pdf_name: string;
  docx_name: string;
};

export function ProductPage({
  pid,
  meta,
  names,
  nav,
  onStatus,
  goTo,
  refreshMeta,
  onDeleted,
}: {
  pid: string;
  meta: Meta;
  names: Record<string, string>;
  nav: { prev?: string; next?: string };
  onStatus: () => void;
  goTo: (id: string) => void;
  refreshMeta: () => void;
  onDeleted: () => void;
}) {
  const { toast, confirm } = useUI();
  const [data, setData] = useState<Opened | null>(null);
  const [rec, setRec] = useState<Rec | null>(null);
  const [section, setSection] = useState("sources");
  const [save, setSave] = useState<"saved" | "pending" | "saving" | "error">(
    "saved",
  );
  const [build, setBuild] = useState<{ pid: string; info: BuildInfo } | null>(
    null,
  );
  const [ok, setOk] = useState(false);
  const [building, setBuilding] = useState(false);
  const [note, setNote] = useState("");
  const { user } = useAuth();
  const lastSaved = useRef("");
  const recRef = useRef<Rec | null>(null);
  recRef.current = rec;

  const firstLoad = useRef(true);
  const load = useCallback(
    async (keepBuild = false) => {
      const d = await api.get<Opened>(`/api/products/${pid}`);
      if (firstLoad.current) {
        // a product started from scratch has no sources to check: open on its content
        firstLoad.current = false;
        const src = d.record?.sources || {};
        if (
          d.custom &&
          !src.brief_page &&
          !String(src.match || "").startsWith("copy of")
        )
          setSection("header");
      }
      setData(d);
      setRec(d.record || null);
      lastSaved.current = contentKey(d.record || null);
      setSave("saved");
      setOk(false);
      if (!keepBuild) setBuild(null);
    },
    [pid],
  );

  useEffect(() => {
    setData(null);
    setRec(null);
    load().catch((e) => toast(e.message, true));
  }, [load]); // eslint-disable-line

  // ---- autosave: a draft is stored whenever what the page shows changes
  const flush = useCallback(
    async (r: Rec | null) => {
      if (!r || contentKey(r) === lastSaved.current) return;
      const key = contentKey(r);
      setSave("saving");
      try {
        await api.put(`/api/products/${r.id}/draft`, r);
        lastSaved.current = key;
        setSave((s) => (s === "saving" ? "saved" : s));
        onStatus();
      } catch (e: any) {
        setSave("error");
        toast(`Couldn't save: ${e.message}`, true);
      }
    },
    [onStatus, toast],
  );
  useEffect(() => {
    if (!rec || contentKey(rec) === lastSaved.current) return;
    setSave("pending");
    const t = setTimeout(() => flush(rec), 800);
    return () => clearTimeout(t);
  }, [rec, flush]);
  useEffect(
    () => () => {
      void flush(recRef.current);
    },
    [pid, flush],
  ); // leaving the product: save now

  const set = useCallback(
    (p: Partial<Rec> | ((r: Rec) => Rec)) =>
      setRec((r) =>
        r ? (typeof p === "function" ? p(r) : { ...r, ...p }) : r,
      ),
    [],
  );
  const replaceRecord = useCallback(
    (r: Rec, saved = false) => {
      if (saved) lastSaved.current = contentKey(r); // e.g. re-import: as loaded, not yet a draft
      setRec(r);
      if (saved) {
        setSave("saved");
        onStatus();
      }
    },
    [onStatus],
  );

  if (!data)
    return (
      <div className="empty-state">
        <Loader2 className="spin" />
      </div>
    );

  const name = data.locked ? data.entry?.name || names[pid] || pid : rec?.name;
  const header = (
    <div className="phead">
      <div className="grow">
        <h1>
          {name}
          <Pill status={data.status} />
        </h1>
        <LastChange pid={pid} refresh={`${data.status}|${save}`} />
      </div>
      {!data.locked && data.status !== "pending" && <SaveState s={save} />}
      <button
        className="iconbtn"
        disabled={!nav.prev}
        onClick={() => nav.prev && goTo(nav.prev)}
        title={nav.prev ? `Previous: ${names[nav.prev]}` : ""}
      >
        <ChevronLeft size={20} />
      </button>
      <button
        className="iconbtn"
        disabled={!nav.next}
        onClick={() => nav.next && goTo(nav.next)}
        title={nav.next ? `Next: ${names[nav.next]}` : ""}
      >
        <ChevronRight size={20} />
      </button>
    </div>
  );

  // ------------------------------------------------------------------ completed & locked: what was delivered
  if (data.locked) {
    const e = data.entry!;
    const info = build?.pid === pid ? build.info : null;
    return (
      <div className="locked">
        <div className="editor-col">
          {header}
          <div className="stack" style={{ marginTop: 12 }}>
            {info &&
              (info.overflow_px > 0 ? (
                <Alert kind="warn">
                  Built, but the page overflows by {info.overflow_px}px — reopen
                  it to untick rows, shorten text or un-pin sections.
                </Alert>
              ) : (
                <Alert kind="ok">
                  Approved &amp; built
                  {info.density < 1
                    ? ` · text ${Math.round(info.density * 100)}%`
                    : ""}
                  .
                </Alert>
              ))}
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between" }}>
                {e.approval ? (
                  <div className="approved-by">
                    <h3 style={{ margin: 0 }}>
                      Approved by {e.approval.by.name}
                    </h3>
                    <div className="approved-when">
                      on {fmtWhen(e.approval.at)}
                    </div>
                    <div className="small muted">
                      {e.approval.requested_by &&
                      e.approval.requested_by.email !== e.approval.by.email
                        ? <>Sent for approval by {e.approval.requested_by.name} · </>
                        : null}
                      {e.generated_at &&
                      fmtWhen(e.generated_at) !== fmtWhen(e.approval.at)
                        ? <>Files last built {fmtWhen(e.generated_at)}</>
                        : "Approved and built in this app"}
                    </div>
                  </div>
                ) : (
                  <div>
                    <h3 style={{ margin: 0 }}>
                      Completed {fmtWhen(e.generated_at)}
                    </h3>
                    <div className="small muted" style={{ marginTop: 3 }}>
                      {e.source_text}
                    </div>
                  </div>
                )}
                <Lock size={20} color="var(--ok)" />
              </div>
              <div style={{ marginTop: 12 }} className="stack">
                {e.pdf_exists ? (
                  <div className="small muted">
                    PDF <span className="kbd">{e.pdf_name}</span> · Word{" "}
                    {e.docx_exists ? (
                      <span className="kbd">{e.docx_name}</span>
                    ) : (
                      "not found"
                    )}
                  </div>
                ) : (
                  e.source !== "manual" && (
                    <Alert kind="warn">
                      The PDF is no longer at its saved location. Scan the
                      output folder again (Settings), or reopen to rebuild.
                    </Alert>
                  )
                )}
                <div className="row">
                  {e.pdf_exists && (
                    <a
                      className="btn primary"
                      href={apiUrl(`/api/products/${pid}/download/pdf`)}
                    >
                      <Download size={15} />
                      Download PDF
                    </a>
                  )}
                  {e.docx_exists && (
                    <a
                      className="btn"
                      href={apiUrl(`/api/products/${pid}/download/docx`)}
                    >
                      <FileDown size={15} />
                      Download Word
                    </a>
                  )}
                </div>
              </div>
            </div>
            <div className="small muted">
              This product is locked, so it won't be rebuilt or changed by
              accident. Reopen it only if the catalogue needs changes; you'll
              then approve it again to produce new files.
            </div>
            <div className="row">
              <button
                className="btn"
                onClick={async () => {
                  await api.post(`/api/products/${pid}/reopen`);
                  onStatus();
                  await load();
                }}
              >
                <Pencil size={15} />
                Reopen for editing
              </button>
              {data.next_to_review && (
                <button
                  className="btn primary"
                  onClick={() => goTo(data.next_to_review!)}
                >
                  Next to do: {names[data.next_to_review]}
                  <ChevronRight size={15} />
                </button>
              )}
            </div>
            {e.source === "detected" && !e.has_saved_record && (
              <Alert kind="info">
                Built with the earlier version: its edits weren't saved, so
                reopening starts again from the Master Catalogue and JSON.
              </Alert>
            )}
          </div>
        </div>
        <div className="preview-col">
          <div className="prev-box" style={{ alignItems: "center" }}>
            {e.pdf_exists ? (
              <img
                className="delivered-img"
                src={apiUrl(
                  `/api/products/${pid}/delivered.png?t=${encodeURIComponent(e.generated_at)}`,
                )}
                alt="Delivered catalogue"
              />
            ) : (
              <div className="empty-state">No PDF to preview.</div>
            )}
          </div>
        </div>
      </div>
    );
  }

  // ------------------------------------------------------------------ editor + live preview
  if (!rec) return null;
  const unresolved = (rec.conflicts || []).filter((c: any) => !c.choice);
  const nCustom = Object.keys(rec.footer || {}).length;
  const nPins = Object.values(rec.placement || {}).filter(
    (v) => v === "left" || v === "right",
  ).length;
  const badge: Record<string, string> = {
    sources: unresolved.length ? `${unresolved.length}` : "",
    footer: nCustom ? `✎${nCustom}` : "",
    layout: nPins ? `📌${nPins}` : "",
  };
  const missingUc = (rec.use_cases || []).filter((u: any) => !u.desc).length;
  const src = rec.sources || {};
  const idx = SECTIONS.findIndex(([k]) => k === section);
  const p: SecProps = {
    rec,
    set,
    meta,
    pid,
    cat: data.cat,
    refreshMeta,
    replaceRecord,
  };
  const reopened = data.status === "edited" && !!data.entry;
  // sent back by an approver: their comments, shown above the editor and as badges on the steps
  const asked =
    data.status === "changes" ? data.review?.review || null : null;

  const approve = async () => {
    setBuilding(true);
    try {
      const d = await api.post<{ info: BuildInfo }>(
        `/api/products/${pid}/approve`,
        rec,
      );
      lastSaved.current = contentKey(rec);
      setBuild({ pid, info: d.info });
      toast(`${rec.name}: PDF and Word built.`);
      onStatus();
      await load(true);
    } catch (e: any) {
      toast(e.message, true);
    } finally {
      setBuilding(false);
    }
  };
  const del = async () => {
    if (
      !(await confirm({
        title: `Delete ${rec.name}?`,
        body: "Removes this product, its draft and its completed entry from the app. Files already built in the output folder are kept.",
        ok: "Delete product",
        danger: true,
      }))
    )
      return;
    await api.del(`/api/products/${pid}`);
    toast(`${rec.name} deleted.`);
    onDeleted();
  };
  const submit = async () => {
    setBuilding(true);
    try {
      await flush(rec); // save the latest edits first
      await api.post(`/api/products/${pid}/submit`, { record: rec, note });
      toast(`${rec.name} sent for approval.`);
      setNote("");
      onStatus();
      await load();
    } catch (e: any) {
      toast(e.message, true);
    } finally {
      setBuilding(false);
    }
  };
  const withdraw = async () => {
    if (
      !(await confirm({
        title: "Withdraw from approval?",
        body: "The approvers can no longer approve it, and it can be edited again. Send it for approval again when it's ready.",
        ok: "Withdraw",
      }))
    )
      return;
    try {
      await api.post(`/api/products/${pid}/withdraw`);
      toast("Withdrawn: it can be edited again.");
      onStatus();
      await load();
    } catch (e: any) {
      toast(e.message, true);
    }
  };

  // ------------------------------------------------------------------ waiting for approval: read-only
  if (data.status === "pending" && data.review) {
    const rv = data.review;
    const mine = rv.by.email.toLowerCase() === (user.email || "").toLowerCase();
    return (
      <div className="workspace">
        <div className="editor-col">
          {header}
          <div className="stack" style={{ marginTop: 12 }}>
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <h3 style={{ margin: 0 }}>Waiting for approval</h3>
                  <div className="small muted" style={{ marginTop: 3 }}>
                    Sent by <b>{rv.by.name}</b> · {fmtWhen(rv.at)}
                  </div>
                </div>
                <Hourglass size={20} color="var(--pending)" />
              </div>
              {rv.note && <div className="review-note">{rv.note}</div>}
              <div className="small muted" style={{ marginTop: 10 }}>
                Approvers{rv.category ? ` for ${rv.category}` : ""}:{" "}
                {rv.approvers.length
                  ? rv.approvers.join(", ")
                  : "nobody is listed in approvers.txt"}
              </div>
            </div>
            {data.can_approve ? (
              <div className="row">
                <a className="btn primary" href={`#/review/${pid}`}>
                  Review: approve or request changes
                  <ChevronRight size={15} />
                </a>
              </div>
            ) : (
              <div className="small muted">
                Editing is locked while it waits for approval. The PDF and Word
                files are produced when it is approved.
              </div>
            )}
            {data.entry && (data.entry.pdf_exists || data.entry.docx_exists) && (
              <div className="row" style={{ gap: 6 }}>
                <span className="small muted">
                  Last approved version
                  {data.entry.approval
                    ? ` (${data.entry.approval.by.name}, ${fmtWhen(data.entry.approval.at)})`
                    : ""}
                  , until this one is approved:
                </span>
                {data.entry.pdf_exists && (
                  <a
                    className="btn sm"
                    href={apiUrl(`/api/products/${pid}/download/pdf`)}
                  >
                    <Download size={13} />
                    PDF
                  </a>
                )}
                {data.entry.docx_exists && (
                  <a
                    className="btn sm"
                    href={apiUrl(`/api/products/${pid}/download/docx`)}
                  >
                    <FileDown size={13} />
                    Word
                  </a>
                )}
              </div>
            )}
            {(mine || user.role === "management") && (
              <div className="row">
                <button className="btn" onClick={withdraw}>
                  <Undo2 size={15} />
                  Withdraw from approval
                </button>
              </div>
            )}
          </div>
        </div>
        <div className="preview-col">
          <Preview rec={rec} />
        </div>
      </div>
    );
  }

  return (
    <div className="workspace">
      <div className="editor-col">
        {header}
        <div className="srcline">
          <span>
            {data.custom ? (
              <>
                <b style={{ color: "var(--info)" }}>New product</b> · created in
                this app
              </>
            ) : (
              <>
                Website JSON <span className="kbd">{data.json_file}</span>
              </>
            )}
          </span>
          <span>
            Master PDF brief p.{src.brief_page || "—"} → detailed p.
            {src.detailed_page || "—"} ({src.match || "saved"})
          </span>
          <span>
            Image {rec.image ? <>✅ {baseName(rec.image)}</> : "❌ missing"}
          </span>
          {data.custom && (
            <button
              className="btn sm danger"
              style={{ marginLeft: "auto" }}
              onClick={del}
            >
              <Trash2 size={13} />
              Delete product
            </button>
          )}
        </div>
        {asked && (
          <div className="changes-box">
            <div className="changes-head">
              <MessageSquareWarning size={17} />
              <span>
                <b>Changes requested</b> by {asked.by.name} ·{" "}
                {fmtWhen(asked.at)}
              </span>
            </div>
            {asked.general && (
              <div className="changes-general">{asked.general}</div>
            )}
            {Object.entries(asked.comments).map(([k, text]) => (
              <button
                key={k}
                className="changes-item"
                onClick={() => setSection(k)}
                title={`Go to ${sectionLabel(k)}`}
              >
                <b>{sectionLabel(k)}</b>
                <span>{text}</span>
              </button>
            ))}
            <div className="small" style={{ opacity: 0.85 }}>
              Make the changes, then send it for approval again.
            </div>
          </div>
        )}
        <div className="steps">
          {SECTIONS.map(([k, l], i) => (
            <button
              key={k}
              className={`step ${section === k ? "on" : ""}`}
              onClick={() => setSection(k)}
              title={asked?.comments[k] ? `Comment: ${asked.comments[k]}` : ""}
            >
              <span className="n">{i + 1}</span>
              {l}
              {badge[k] && <span className="badge">{badge[k]}</span>}
              {asked?.comments[k] && <span className="badge req">!</span>}
            </button>
          ))}
        </div>
        {section === "sources" && <SourcesSection {...p} />}
        {section === "header" && <HeaderSection {...p} />}
        {section === "tiles" && <TilesSection {...p} />}
        {section === "hardware" && (
          <KvSection {...p} field="hardware" title="Hardware specifications" />
        )}
        {section === "software" && (
          <KvSection
            {...p}
            field="software"
            title="Software & networking specifications"
          />
        )}
        {section === "ordering" && <OrderingSection {...p} />}
        {section === "physical" && <PhysicalSection {...p} />}
        {section === "compliance" && <ComplianceSection {...p} />}
        {section === "footer" && <FooterSection {...p} />}
        {section === "layout" && <LayoutSection {...p} />}
        <div className="step-nav">
          {idx > 0 ? (
            <button
              className="btn"
              onClick={() => setSection(SECTIONS[idx - 1][0])}
            >
              <ChevronLeft size={15} />
              {SECTIONS[idx - 1][1]}
            </button>
          ) : (
            <span />
          )}
          {idx < SECTIONS.length - 1 && (
            <button
              className="btn"
              onClick={() => setSection(SECTIONS[idx + 1][0])}
            >
              {SECTIONS[idx + 1][1]}
              <ChevronRight size={15} />
            </button>
          )}
        </div>
      </div>

      <div className="preview-col">
        <div className="prev-top">
          {reopened && (
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="small muted">
                ✏️ Reopened —{" "}
                {data.can_approve
                  ? "approve again"
                  : "send it for approval again"}{" "}
                to replace the approved files, or keep them as they are.
              </span>
              <button
                className="btn sm"
                title="Locks the product again without building anything. Your edits stay saved as a draft."
                onClick={async () => {
                  await flush(rec);
                  await api.post(`/api/products/${pid}/keep-delivered`);
                  onStatus();
                  await load();
                }}
              >
                <Undo2 size={14} />
                Keep delivered version
              </button>
            </div>
          )}
          {reopened && (data.entry!.pdf_exists || data.entry!.docx_exists) && (
            <div className="row" style={{ gap: 6 }}>
              <span className="small muted">
                Last approved version
                {data.entry!.approval
                  ? ` (${data.entry!.approval.by.name}, ${fmtWhen(data.entry!.approval.at)})`
                  : ""}
                :
              </span>
              {data.entry!.pdf_exists && (
                <a
                  className="btn sm"
                  href={apiUrl(`/api/products/${pid}/download/pdf`)}
                >
                  <Download size={13} />
                  PDF
                </a>
              )}
              {data.entry!.docx_exists && (
                <a
                  className="btn sm"
                  href={apiUrl(`/api/products/${pid}/download/docx`)}
                >
                  <FileDown size={13} />
                  Word
                </a>
              )}
            </div>
          )}
          {data.can_approve ? (
            <div className="row" style={{ justifyContent: "space-between" }}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={ok}
                  onChange={(e) => setOk(e.target.checked)}
                />
                {reopened
                  ? "I have reviewed the changes and approve them"
                  : "I have reviewed this catalogue and approve it"}
              </label>
              <button
                className="btn success"
                disabled={!!unresolved.length || !ok || building}
                onClick={approve}
                title={
                  unresolved.length
                    ? "Resolve the source differences first"
                    : ""
                }
              >
                {building ? (
                  <Loader2 size={15} className="spin" />
                ) : (
                  <Hammer size={15} />
                )}
                {building ? "Building PDF & Word…" : "Approve & build"}
              </button>
            </div>
          ) : (
            <div className="stack" style={{ gap: 6 }}>
              <input
                className="input"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder={
                  asked
                    ? "Note for the approver (optional): what you changed"
                    : "Note for the approver (optional): what changed and why"
                }
              />
              <div className="row" style={{ justifyContent: "space-between" }}>
                <span className="small muted">
                  Approvers:{" "}
                  {data.approvers.length
                    ? data.approvers.join(", ")
                    : "nobody listed in approvers.txt"}
                </span>
                <button
                  className="btn success"
                  disabled={!!unresolved.length || building}
                  onClick={submit}
                  title={
                    unresolved.length
                      ? "Resolve the source differences first"
                      : ""
                  }
                >
                  {building ? (
                    <Loader2 size={15} className="spin" />
                  ) : (
                    <Send size={15} />
                  )}
                  {building
                    ? "Sending…"
                    : asked
                      ? "Send for approval again"
                      : "Send for approval"}
                </button>
              </div>
            </div>
          )}
          {!data.entry && (
            <div className="small muted">
              <Lock size={12} style={{ verticalAlign: -1 }} /> PDF and Word
              downloads become available once it's approved.
            </div>
          )}
          {(unresolved.length > 0 || !rec.image || missingUc > 0) && (
            <div className="notes">
              {unresolved.length > 0 && (
                <button
                  className="note"
                  style={{ border: 0, cursor: "pointer" }}
                  onClick={() => setSection("sources")}
                >
                  <AlertTriangle size={12} />
                  {unresolved.length} source difference(s) to resolve in Sources
                </button>
              )}
              {!rec.image && (
                <span className="note">
                  <AlertTriangle size={12} />
                  no product image
                </span>
              )}
              {missingUc > 0 && (
                <span className="note info">
                  {missingUc} use case(s) without description
                </span>
              )}
            </div>
          )}
        </div>
        <Preview rec={rec} />
      </div>
    </div>
  );
}

function SaveState({ s }: { s: "saved" | "pending" | "saving" | "error" }) {
  if (s === "error")
    return (
      <span className="savestate" style={{ color: "var(--err)" }}>
        <CloudOff size={14} />
        Not saved
      </span>
    );
  if (s === "saved")
    return (
      <span className="savestate">
        <CheckCircle2 size={14} color="var(--ok)" />
        Draft saved
      </span>
    );
  return (
    <span className="savestate">
      <RotateCcw size={13} className="spin" />
      Saving…
    </span>
  );
}

/** "Approved & built by Ananth R · 17 Dec, 12:34 · History" under the product name (from the audit log). */
function LastChange({ pid, refresh }: { pid: string; refresh: string }) {
  const [e, setE] = useState<any>(null);
  useEffect(() => {
    let live = true;
    api
      .get(
        `/api/audit?entity_id=${encodeURIComponent(pid)}&exclude=product.download&limit=1`,
      )
      .then((d) => live && setE(d.items[0] || null))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [pid, refresh]);
  return (
    <div className="small muted" style={{ marginTop: 4 }}>
      {e ? (
        <>
          {e.action_label} by{" "}
          <b style={{ fontWeight: 600, color: "var(--charcoal)" }}>
            {e.user_name}
          </b>{" "}
          · {fmtWhen(e.last_at)} ·{" "}
        </>
      ) : (
        "No recorded changes yet · "
      )}
      <a href={`#/audit/${encodeURIComponent(pid)}`}>History</a>
    </div>
  );
}
