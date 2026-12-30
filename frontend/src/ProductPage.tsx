import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Layers,
  RefreshCw,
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
  UserCog,
} from "lucide-react";
import {
  api,
  apiUrl,
  baseName,
  contentKey,
  fmtWhen,
  Job,
  Meta,
  Person,
  Rec,
  ReviewInfo,
  SECTIONS,
  sectionLabel,
  Status,
  waitJob,
} from "./api";
import { Preview } from "./components/Preview";
import { DownloadButton } from "./components/DownloadButton";
import { VariantsPanel } from "./components/VariantsPanel";
import { GroupSend } from "./components/GroupSend";
import { nameOf, ReviewerPicker, type PickNote } from "./components/ReviewerPicker";
import { ReviewProgress, stageText } from "./components/ReviewProgress";
import { ChangeReviewers } from "./components/ChangeReviewers";
import { Alert, Modal, Pill, useUI } from "./ui";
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
import { PagesSection } from "./editor/PagesSection";

import { changedFields, FIELD_LABEL, resetFields, stepOf } from "./editor/inherit";

type Holder = { email: string; name: string; since: string };
type Opened = {
  id: string;
  status: Status;
  locked: boolean;
  json_file: string;
  custom: boolean;
  cat: string;
  next_to_review: string | null;
  record?: Rec;
  can_approve: boolean;    // Approve & build (final approval, or management's own edits)
  can_review?: boolean;    // a picked reviewer who hasn't answered yet
  can_send_back?: boolean; // may request changes
  can_edit?: boolean;      // may change it now (while it waits for review: its reviewers and management)
  can_change_reviewers?: boolean; // the sender or management: add / take off reviewers while it waits
  needs_review?: boolean;  // Settings: every datasheet needs a review; current files stay downloadable until sent for review
  editing_by?: Holder | null; // someone else is editing it right now
  approval_required?: boolean; // false: Settings > Approval workflow is off, editors build directly
  reviewers_available: string[]; // Settings > Users and approvers > Reviewer, without me: for Send for review
  review?: ReviewInfo;
  variants?: number; // a main product: how many variants its website table lists
  base?: Rec;        // a variant: its main product's record (to compare against)
  outdated?: boolean; // an approved variant whose main product changed since
  outdated_variants?: { id: string; name: string }[]; // a main product: its approved variants that need updating
  variant?: {        // a variant datasheet
    parent: string; parent_name: string; part: string; attrs: Record<string, string>; custom: boolean;
    changed: { sections: string[]; rows: Record<string, string[]> };
  };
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
    full: Full | null;          // the all-pages version (a datasheet with additional pages)
    has_saved_record: boolean;
  };
};
type Full = { pages: number; pdf_name: string | null; docx_name: string | null };
type BuildInfo = {
  density: number;
  overflow_px: number;
  pdf_name: string;
  docx_name: string;
  pages?: number;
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
  const [picked, setPicked] = useState<string[]>([]); // Send for review: the reviewers chosen
  const [showVariants, setShowVariants] = useState(false);
  const [showGroup, setShowGroup] = useState(false);
  const [showSend, setShowSend] = useState(false); // the Send for review dialog
  const [fresh, setFresh] = useState(false);        // sending again: ask everyone to review again
  const [notes, setNotes] = useState<Record<string, PickNote>>({}); // sending again: kept / reviews again
  const [rebuilding, setRebuilding] = useState(false);
  const [rjob, setRjob] = useState<Job | null>(null);
  const { user } = useAuth();
  // sending for review is off and this person isn't management: they build it themselves, nothing to approve
  const selfBuild = (d?: { approval_required?: boolean }) => d?.approval_required === false && user.role !== "management";
  const lastSaved = useRef("");
  const recRef = useRef<Rec | null>(null);
  recRef.current = rec;
  // one person edits at a time (backend api/edit_locks.py): we hold it after our first saved change
  const holding = useRef(false);
  const [otherBy, setOtherBy] = useState<Holder | null>(null); // someone else is editing it
  const [editing, setEditing] = useState(false);              // editing a datasheet that waits for review
  const [showReviewers, setShowReviewers] = useState(false);  // the Change reviewers dialog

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
      setOtherBy(d.editing_by || null);
      // the reviewers picked so far, or (sent back with changes) the ones it went to last time
      const avail = d.reviewers_available || [];
      setPicked((p) => (p.length ? p : d.review?.approvers || []).filter((e) => avail.includes(e)));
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
        const res = await api.put<{ saved: boolean }>(`/api/products/${r.id}/draft`, r);
        lastSaved.current = key;
        if (res?.saved) holding.current = true;
        setSave((s) => (s === "saving" ? "saved" : s));
        onStatus();
      } catch (e: any) {
        setSave("error");
        toast(`Couldn't save: ${e.message}`, true);
        // someone else started editing it: switch to their view
        api.get<{ editing_by: Holder | null }>(`/api/products/${r.id}/lock`)
          .then((d) => { if (d.editing_by) { holding.current = false; setOtherBy(d.editing_by); } })
          .catch(() => {});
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

  // ---- one editor at a time: keep our hold alive, watch for others, let go when leaving
  useEffect(() => {
    setEditing(false);
    const release = () => {
      if (!holding.current) return;
      holding.current = false;
      try { navigator.sendBeacon(apiUrl(`/api/products/${pid}/unlock`)); } catch { /* best effort */ }
    };
    let wasOther = false;
    const tick = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        if (holding.current) {
          const d = await api.post<{ ok: boolean; editing_by: Holder | null }>(`/api/products/${pid}/lock`, {});
          if (!d.ok) { holding.current = false; setOtherBy(d.editing_by); wasOther = true; }
        } else {
          const d = await api.get<{ editing_by: Holder | null }>(`/api/products/${pid}/lock`);
          setOtherBy(d.editing_by);
          if (d.editing_by) wasOther = true;
          else if (wasOther) { wasOther = false; await load(); } // they're done: show their latest version
        }
      } catch { /* offline or no longer editable: ignore */ }
    };
    const t = setInterval(tick, 20000);
    addEventListener("pagehide", release);
    return () => { clearInterval(t); removeEventListener("pagehide", release); release(); };
  }, [pid]); // eslint-disable-line

  // Send for review after "changes": ask the server whose approval still holds (nothing they checked changed)
  const resending = showSend && data?.status === "changes" && data?.review?.flow === 2;
  useEffect(() => {
    if (!resending || !rec) { setNotes({}); return; }
    const t = setTimeout(() => {
      api.post<{ reviewers: Record<string, { keep: boolean; changed: string[]; before?: string }>; compared: boolean }>(
        `/api/products/${pid}/resend-preview`, { record: rec, reviewers: picked })
        .then((d) => setNotes(Object.fromEntries(Object.entries(d.reviewers).map(([e, c]) => [e,
          fresh ? { kind: "again" as const, text: "reviews again" }
          : c.keep ? { kind: "kept" as const, text: "approval kept: nothing they checked changed" }
          : c.changed.length ? { kind: "again" as const, text: `reviews again: ${c.changed.map(sectionLabel).join(", ")} changed` }
          : c.before === "changes" ? { kind: "again" as const, text: "checks your changes" }
          : { kind: "again" as const, text: "reviews" }]))))
        .catch(() => setNotes({}));
    }, 250);
    return () => clearTimeout(t);
  }, [resending, picked, fresh]); // eslint-disable-line

  if (!data)
    return (
      <div className="empty-state">
        <Loader2 className="spin" />
      </div>
    );

  const name = data.locked ? data.entry?.name || names[pid] || pid : rec?.name;
  const vinfo = data.variant;
  // main product changed after variants were approved: rebuild them on its current version
  const rebuildOne = async () => {
    setRebuilding(true);
    try {
      await api.post(`/api/products/${pid}/rebuild`);
      toast(`${name} rebuilt on ${vinfo?.parent_name}'s current version.`);
      onStatus();
      await load();
    } catch (e: any) { toast(e.message, true); } finally { setRebuilding(false); }
  };
  const rebuildAll = async () => {
    const n = data.outdated_variants?.length || 0;
    if (!(await confirm({ title: `Approve & rebuild ${n} variant datasheets?`, body: `They are built again on ${name}'s current approved version (their own changes stay), approved by you and locked: ${(data.outdated_variants || []).map((v) => v.name).join(", ")}.`, ok: `Rebuild ${n}` }))) return;
    try {
      const j = await waitJob(await api.post<Job>(`/api/products/${pid}/rebuild-variants`), setRjob);
      const r = j.result || {};
      if (r.failed?.length) toast(`Rebuilt ${r.rebuilt.length}; not rebuilt: ${r.failed.map((f: any) => `${f.name} (${f.error})`).join("; ")}`, true);
      else toast(`${r.rebuilt.length} variant datasheets rebuilt.`);
    } catch (e: any) { toast(e.message, true); }
    setRjob(null);
    onStatus();
    await load();
  };
  const header = (
    <div className="phead">
      <div className="grow">
        <h1>
          {name}
          <Pill status={data.status} />
        </h1>
        {vinfo && (
          <div className="variant-of">
            <Layers size={13} />
            Variant of{" "}
            <a href={`#/p/${vinfo.parent}`} onClick={(e) => { e.preventDefault(); goTo(vinfo.parent); }}>{vinfo.parent_name}</a>
            {Object.entries(vinfo.attrs).map(([k, v]) => (
              <span key={k} className="vattr" title={k}>{k}: <b>{v || "—"}</b></span>
            ))}
            {vinfo.custom && <span className="vattr">added by hand</span>}
          </div>
        )}
        <LastChange pid={pid} refresh={`${data.status}|${save}`} />
        {vinfo && data.outdated && (
          <div className="update-box">
            <RefreshCw size={15} />
            <span>
              <b>{vinfo.parent_name} changed</b> since this datasheet was approved. Its PDF and Word still show the
              earlier version.
            </span>
            {data.can_approve ? (
              <button className="btn sm" disabled={rebuilding} onClick={rebuildOne}>
                {rebuilding ? <Loader2 size={13} className="spin" /> : <Hammer size={13} />}Approve &amp; rebuild
              </button>
            ) : (
              <span className="small">Management can rebuild it, or reopen it and send it for review.</span>
            )}
          </div>
        )}
        {!vinfo && (data.outdated_variants?.length || 0) > 0 && (
          <div className="update-box">
            <RefreshCw size={15} />
            <span>
              <b>{data.outdated_variants!.length} variant datasheet{data.outdated_variants!.length === 1 ? "" : "s"} need
              updating</b> after {name}'s latest change: {data.outdated_variants!.map((v) => v.name).join(", ")}.
            </span>
            {data.can_approve ? (
              <button className="btn sm" disabled={!!rjob} onClick={rebuildAll}>
                {rjob ? <Loader2 size={13} className="spin" /> : <Hammer size={13} />}
                Approve &amp; rebuild all {data.outdated_variants!.length}
              </button>
            ) : (
              <span className="small">An approver for {data.cat} or management can rebuild them.</span>
            )}
            {rjob && <span className="small" style={{ flexBasis: "100%" }}>{rjob.message}</span>}
          </div>
        )}
      </div>
      {!vinfo && (data.variants || 0) > 0 && (
        <button className="btn sm" onClick={() => setShowVariants(true)}
          title={`Variant datasheets for ${name}`}>
          <Layers size={14} />Variants · {data.variants}
        </button>
      )}
      {!data.locked && (data.status !== "pending" || editing) && !otherBy && <SaveState s={save} />}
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
  const variantsPanel = showVariants && (
    <VariantsPanel pid={pid} name={name || pid} onClose={() => setShowVariants(false)} onChanged={onStatus}
      open={(id) => goTo(id)} />
  );

  // ------------------------------------------------------------------ completed & locked: what was delivered
  if (data.locked) {
    const e = data.entry!;
    const info = build?.pid === pid ? build.info : null;
    return (
      <div className="locked">
        <div className="editor-col">
          {header}
          {variantsPanel}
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
                    {e.full && <> · with the additional pages ({e.full.pages} pages): <span className="kbd">{e.full.pdf_name}</span></>}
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
                    <DownloadButton className="btn primary" icon={<Download size={15} />} label="Download PDF"
                      href={apiUrl(`/api/products/${pid}/download/pdf`)} pages={e.full?.pages}
                      fullHref={e.full?.pdf_name ? apiUrl(`/api/products/${pid}/download/full-pdf`) : null} />
                  )}
                  {e.docx_exists && (
                    <DownloadButton className="btn" icon={<FileDown size={15} />} label="Download Word"
                      href={apiUrl(`/api/products/${pid}/download/docx`)} pages={e.full?.pages}
                      fullHref={e.full?.docx_name ? apiUrl(`/api/products/${pid}/download/full-docx`) : null} />
                  )}
                </div>
              </div>
            </div>
            <div className="small muted">
              This product is locked, so it won't be rebuilt or changed by
              accident. Reopen it only if the datasheet needs changes; you'll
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
                alt="Delivered datasheet"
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
  const STEPS = SECTIONS;
  const idx = STEPS.findIndex(([k]) => k === section);
  const p: SecProps = {
    rec,
    set,
    meta,
    pid,
    cat: data.cat,
    refreshMeta,
    replaceRecord,
    base: vinfo ? data.base || null : null,
    baseName: vinfo?.parent_name,
  };
  // a variant: what it changes compared with its main product, live as you edit
  const vchanged = vinfo && data.base ? changedFields(rec, data.base) : [];
  const stepChanged = (k: string) => vchanged.some((f) => stepOf(f) === k);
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
        title: vinfo ? `Remove the ${rec.name} datasheet?` : `Delete ${rec.name}?`,
        body: vinfo
          ? `Removes this variant datasheet and its edits. ${vinfo.parent_name} is not affected, and files already built are kept. You can create it again from ${vinfo.parent_name}'s Variants.`
          : "Removes this product, its draft and its completed entry from the app. Files already built in the output folder are kept.",
        ok: vinfo ? "Remove datasheet" : "Delete product",
        danger: true,
      }))
    )
      return;
    await api.del(`/api/products/${pid}`);
    toast(vinfo ? `${rec.name} datasheet removed.` : `${rec.name} deleted.`);
    onDeleted();
  };
  const submit = async () => {
    setBuilding(true);
    try {
      await flush(rec); // save the latest edits first
      await api.post(`/api/products/${pid}/submit`, { record: rec, note, reviewers: picked, fresh });
      const asked = picked.filter((e) => fresh || notes[e]?.kind !== "kept");
      toast(asked.length
        ? `${rec.name} sent for review to ${asked.map(nameOf).join(", ")}.`
        : `${rec.name}: every reviewer's approval still holds, so it went straight to management.`);
      setNote("");
      setPicked([]);
      setFresh(false);
      setShowSend(false);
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
        body: "The reviewers can no longer approve it, and it can be edited again. Send it for review again when it's ready.",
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

  // ------------------------------------------------------------------ someone else is editing: view only
  if (otherBy && !data.locked) {
    const canTake = user.role === "management" || !!user.admin;
    return (
      <div className="workspace">
        <div className="editor-col">
          {header}
          {variantsPanel}
          <div className="stack" style={{ marginTop: 12 }}>
            <div className="card editing-by">
              <div className="row" style={{ gap: 10, alignItems: "flex-start" }}>
                <UserCog size={20} color="var(--pending)" />
                <div className="grow">
                  <h3 style={{ margin: 0 }}>Being edited by {otherBy.name}</h3>
                  <div className="small muted" style={{ marginTop: 3 }}>
                    Since {fmtWhen(otherBy.since)}. You see the latest saved version; editing opens again when
                    they're done (this page checks every 20 seconds).
                  </div>
                </div>
              </div>
              {canTake && (
                <div style={{ marginTop: 10 }}>
                  <button className="btn sm" onClick={async () => {
                    if (!(await confirm({ title: `Take over from ${otherBy.name}?`, body: `${otherBy.name} can't save any more changes until they reopen it. Anything they haven't saved yet is lost.`, ok: "Take over", danger: true }))) return;
                    try {
                      const d = await api.post<{ ok: boolean }>(`/api/products/${pid}/lock`, { take: true });
                      if (d.ok) { holding.current = true; setOtherBy(null); await load(); }
                    } catch (e: any) { toast(e.message, true); }
                  }}>Take over editing</button>
                </div>
              )}
            </div>
            {data.status === "pending" && data.review && <div className="card"><ReviewProgress rv={data.review} /></div>}
          </div>
        </div>
        <div className="preview-col">
          <Preview rec={rec} />
        </div>
      </div>
    );
  }

  // ------------------------------------------------------------------ waiting for approval: read-only
  if (data.status === "pending" && data.review && !editing) {
    const rv = data.review;
    const mine = rv.by.email.toLowerCase() === (user.email || "").toLowerCase();
    return (
      <div className="workspace">
        <div className="editor-col">
          {header}
          {variantsPanel}
          <div className="stack" style={{ marginTop: 12 }}>
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <h3 style={{ margin: 0 }}>{stageText(rv) || "Waiting for approval"}</h3>
                  <div className="small muted" style={{ marginTop: 3 }}>
                    Sent by <b>{rv.by.name}</b> · {fmtWhen(rv.at)}
                  </div>
                </div>
                <Hourglass size={20} color="var(--pending)" />
              </div>
              {rv.note && <div className="review-note">{rv.note}</div>}
              {rv.flow === 2 ? (
                <ReviewProgress rv={rv} />
              ) : (
                <div className="small muted" style={{ marginTop: 10 }}>
                  Reviewers: {rv.approvers.length ? rv.approvers.map(nameOf).join(", ") : "nobody"}
                </div>
              )}
            </div>
            {data.can_edit && (
              <div className="row" style={{ gap: 8 }}>
                <button className="btn" onClick={() => setEditing(true)}
                  title="Change it yourself. A reviewer who already approved a section you change is asked to check it again.">
                  <Pencil size={15} />Edit this datasheet
                </button>
                <span className="small muted">Your changes are recorded under your name.</span>
              </div>
            )}
            {data.can_approve || data.can_review || data.can_send_back ? (
              <div className="row">
                <a className="btn primary" href={`#/review/${pid}`}>
                  {data.can_review ? "Review: approve or request changes"
                    : data.can_approve ? "Final approval: approve or request changes"
                    : "Open the review (send it back)"}
                  <ChevronRight size={15} />
                </a>
              </div>
            ) : (
              <div className="small muted">
                Editing is locked while it is being reviewed. The PDF and Word
                files are produced when management gives the final approval.
              </div>
            )}
            {data.entry && (data.entry.pdf_exists || data.entry.docx_exists) && (
              <div className="small muted">
                PDF and Word downloads are paused while it is in a review; they are available again once it is approved.
              </div>
            )}
            {rv.group && (
              <Alert kind="info">
                Sent together with other {vinfo ? vinfo.parent_name : rec.name} datasheets.{" "}
                <a href={`#/review-group/${rv.group}`}>
                  {data.can_approve ? "Review the whole group" : "See the whole group"}
                </a>
              </Alert>
            )}
            {showReviewers && (
              <ChangeReviewers pid={pid} name={rec?.name || pid} rv={rv} available={data.reviewers_available || []}
                onClose={() => setShowReviewers(false)} onDone={async () => { setShowReviewers(false); onStatus(); await load(); }} />
            )}
            {(mine || user.role === "management") && (
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                {data.can_change_reviewers && (
                  <button className="btn" onClick={() => setShowReviewers(true)}>
                    <UserCog size={15} />Change reviewers
                  </button>
                )}
                <button className="btn" onClick={withdraw}>
                  <Undo2 size={15} />
                  {rv.group ? "Withdraw this one" : "Withdraw from approval"}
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
        {variantsPanel}
        {vinfo ? (
          <div className="srcline">
            <span>
              Inherits from <b>{vinfo.parent_name}</b>
              {vchanged.length
                ? <> · changed here: {STEPS.filter(([k]) => stepChanged(k)).map(([, l]) => l).join(", ")}</>
                : " · nothing changed yet"}
            </span>
            <span>
              Image {rec.image ? <>✅ {baseName(rec.image)}</> : "❌ missing"}
            </span>
            <button className="btn sm danger" style={{ marginLeft: "auto" }} onClick={del}>
              <Trash2 size={13} />
              Remove variant datasheet
            </button>
          </div>
        ) : (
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
        )}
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
              Make the changes, then send it for review again.
            </div>
          </div>
        )}
        <div className="steps">
          {STEPS.map(([k, l], i) => (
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
              {stepChanged(k) && (
                <span className="step-mark" title={`Changed for ${rec.name} (differs from ${vinfo?.parent_name})`}>✎</span>
              )}
            </button>
          ))}
        </div>
        {vinfo && data.base && section !== "ordering" && (() => {
          const fs = vchanged.filter((f) => stepOf(f) === section);
          return (
            <div className={`inh-bar ${fs.length ? "changed" : ""}`}>
              {fs.length ? (
                <>
                  <span>
                    <b>Changed for {rec.name}:</b> {fs.map((f) => FIELD_LABEL[f] || f).join(", ")}
                  </span>
                  <button className="btn sm" onClick={() => set((r) => resetFields(r, data.base!, fs))}
                    title={`Put this step back to ${vinfo.parent_name}'s version`}>
                    <Undo2 size={13} />
                    Use {vinfo.parent_name}'s {sectionLabel(section)}
                  </button>
                </>
              ) : (
                <span>
                  This step follows <b>{vinfo.parent_name}</b>. Anything you change here applies to {rec.name} only.
                </span>
              )}
            </div>
          );
        })()}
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
        {section === "management" && (
          <KvSection {...p} field="management" title="Management Function" />
        )}
        {section === "ordering" && !vinfo && <OrderingSection {...p} />}
        {section === "ordering" && vinfo && (
          // a variant datasheet has no ordering information: the step is shown, its table stays empty
          <div className="card">
            <h3>Ordering information</h3>
            <p className="sub">
              Empty on purpose: a variant datasheet is a single part number, which is already its title
              ({rec.name}), so its page has no ordering section. {vinfo.parent_name}'s datasheet lists all its
              variants in its ordering table.
            </p>
            <div className="tbl">
              <table>
                <thead>
                  <tr>{(data.base?.ordering?.headers || ["Part Number"]).map((h: string) => <th key={h}>{h}</th>)}</tr>
                </thead>
                <tbody>
                  <tr>
                    <td colSpan={(data.base?.ordering?.headers || [""]).length} className="empty">
                      No rows: nothing is printed on this datasheet.
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}
        {section === "physical" && <PhysicalSection {...p} />}
        {section === "compliance" && <ComplianceSection {...p} />}
        {section === "footer" && <FooterSection {...p} />}
        {section === "layout" && <LayoutSection {...p} />}
        {section === "pages" && <PagesSection {...p} />}
        <div className="step-nav">
          {idx > 0 ? (
            <button
              className="btn"
              onClick={() => setSection(STEPS[idx - 1][0])}
            >
              <ChevronLeft size={15} />
              {STEPS[idx - 1][1]}
            </button>
          ) : (
            <span />
          )}
          {idx < STEPS.length - 1 && (
            <button
              className="btn"
              onClick={() => setSection(STEPS[idx + 1][0])}
            >
              {STEPS[idx + 1][1]}
              <ChevronRight size={15} />
            </button>
          )}
        </div>
      </div>

      <div className="preview-col">
        <div className="prev-top">
          {data.status === "pending" ? (
            <div className="stack" style={{ gap: 8 }}>
              <span className="small muted">
                <Pencil size={12} style={{ verticalAlign: -1 }} /> Editing while it's being reviewed. Changes save as
                you go and are recorded under your name; a reviewer who already approved a section you change is
                asked to check it again.
              </span>
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                <button className="btn" onClick={async () => {
                  await flush(rec);
                  if (holding.current) { holding.current = false; await api.post(`/api/products/${pid}/unlock`).catch(() => {}); }
                  setEditing(false);
                  await load();
                }}>
                  <CheckCircle2 size={15} />Done editing
                </button>
                {(data.can_review || data.can_approve) && (
                  <button className="btn primary" onClick={async () => {
                    await flush(rec);
                    if (holding.current) { holding.current = false; await api.post(`/api/products/${pid}/unlock`).catch(() => {}); }
                    location.hash = `/review/${pid}`;
                  }}>
                    Done: back to the review<ChevronRight size={15} />
                  </button>
                )}
              </div>
            </div>
          ) : (<>
          {reopened && (() => {
            const e = data.entry!;
            const last = "Last approved version" + (e.approval ? ` (${e.approval.by.name}, ${fmtWhen(e.approval.at)})` : "");
            return (
              <div className="stack" style={{ gap: 6 }}>
                {data.needs_review ? (
                  <span className="small needs-review-note">
                    <b>Needs review.</b> Check it, then send it for review; it is approved again only through the review.
                    Its current files stay downloadable until it is sent for review; while it is in the review they aren't.
                  </span>
                ) : (
                  <span className="small muted">
                    ✏️ Reopened —{" "}
                    {selfBuild(data)
                      ? "build it again"
                      : data.can_approve
                      ? "approve again"
                      : "send it for review again"}{" "}
                    to replace the approved files, or keep them as they are.
                  </span>
                )}
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  {!data.needs_review && <button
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
                  </button>}
                  {e.pdf_exists && (
                    <DownloadButton title={`${last}: PDF`} icon={<Download size={13} />} label="PDF"
                      href={apiUrl(`/api/products/${pid}/download/pdf`)} pages={e.full?.pages}
                      fullHref={e.full?.pdf_name ? apiUrl(`/api/products/${pid}/download/full-pdf`) : null} />
                  )}
                  {e.docx_exists && (
                    <DownloadButton title={`${last}: Word`} icon={<FileDown size={13} />} label="Word"
                      href={apiUrl(`/api/products/${pid}/download/docx`)} pages={e.full?.pages}
                      fullHref={e.full?.docx_name ? apiUrl(`/api/products/${pid}/download/full-docx`) : null} />
                  )}                </div>
              </div>
            );
          })()}
          {data.can_approve ? (
            <div className="row" style={{ justifyContent: "space-between" }}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={ok}
                  onChange={(e) => setOk(e.target.checked)}
                />
                {selfBuild(data)
                  ? "I have checked this datasheet"
                  : reopened
                  ? "I have reviewed the changes and approve them"
                  : "I have reviewed this datasheet and approve it"}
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
                {building ? "Building PDF & Word…" : selfBuild(data) ? "Build PDF & Word" : "Approve & build"}
              </button>
            </div>
          ) : (
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
              {(vinfo || (data.variants || 0) > 0) ? (
                <button className="linkbtn small" onClick={() => setShowGroup(true)}
                  title="Send this datasheet together with other variants of the same family: one email, one review">
                  <Layers size={12} style={{ verticalAlign: -1 }} /> Send several {vinfo ? vinfo.parent_name : rec.name} datasheets together…
                </button>
              ) : <span />}
              <button
                className="btn success"
                disabled={!!unresolved.length}
                onClick={() => setShowSend(true)}
                title={unresolved.length ? "Resolve the source differences first" : "Pick the reviewers and send"}
              >
                <Send size={15} />
                {asked ? "Send for review again…" : "Send for review…"}
              </button>
            </div>
          )}
          {showSend && (
            <Modal
              title={<span className="row" style={{ gap: 8 }}><Send size={18} />Send {rec.name} for review</span>}
              onClose={() => !building && setShowSend(false)}
              footer={<>
                <span className="small muted spacer">Management is copied on the emails and gives the final approval.</span>
                <button className="btn" disabled={building} onClick={() => setShowSend(false)}>Cancel</button>
                <button
                  className="btn success"
                  disabled={building || !picked.length}
                  onClick={submit}
                  title={!picked.length ? "Pick at least one reviewer" : ""}
                >
                  {building ? <Loader2 size={15} className="spin" /> : <Send size={15} />}
                  {building ? "Sending…" : asked ? "Send for review again" : "Send for review"}
                </button>
              </>}
            >
              <div className="stack" style={{ gap: 12 }}>
                <ReviewerPicker available={data.reviewers_available || []} picked={picked} onChange={setPicked}
                  notes={notes} />
                {resending && (
                  <label className="check small">
                    <input type="checkbox" checked={fresh} onChange={(e) => setFresh(e.target.checked)} />
                    Ask everyone to review again (otherwise reviewers whose checked sections didn't change keep their approval)
                  </label>
                )}
                <input
                  className="input"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder={
                    asked
                      ? "Note for the reviewers (optional): what you changed"
                      : "Note for the reviewers (optional): what changed and why"
                  }
                />
              </div>
            </Modal>
          )}
          {showGroup && (
            <GroupSend pid={pid} family={vinfo ? vinfo.parent : pid} familyName={vinfo ? vinfo.parent_name : rec.name}
              rec={rec} beforeSend={() => flush(rec)} onClose={() => setShowGroup(false)}
              available={data.reviewers_available || []} picked={picked} onPick={setPicked}
              onSent={async () => { setShowGroup(false); onStatus(); await load(); }} />
          )}
          {!data.entry && (
            <div className="small muted">
              <Lock size={12} style={{ verticalAlign: -1 }} /> PDF and Word
              downloads become available once it's {selfBuild(data) ? "built" : "approved"}.
            </div>
          )}
          </>)}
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
      <a href={`#/history/${encodeURIComponent(pid)}`}>History</a>
    </div>
  );
}
