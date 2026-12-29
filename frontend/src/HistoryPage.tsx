// One datasheet's history (#/history/<id>): its story from the audit log, as a timeline. Each "Send for review"
// starts a review round holding everything until it ends (approved, sent back, withdrawn): who it went to, each
// reviewer's answer and the sections they checked, edits during review, the final approval. Newest first.
import { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2, ChevronLeft, CircleDot, Download, FilePlus2, Hammer, History, Loader2, Mail, MessageSquareWarning,
  Pencil, RotateCcw, Send, Undo2, UserCog, Users,
} from "lucide-react";
import { api, apiUrl, fmtWhen, ReviewInfo, sectionLabel, Status } from "./api";
import { Alert, Card, Pill } from "./ui";
import { nameOf } from "./components/ReviewerPicker";
import { stageText } from "./components/ReviewProgress";
import { STEP_FIELDS, stepOf } from "./editor/inherit";
import { Change, ChangeList, ChangesSinceApproval } from "./components/Changes";

type Ev = {
  id: number; at: string; last_at: string; count: number; user_email: string; user_name: string;
  action: string; action_label: string; summary: string; detail: any;
};
type Data = {
  id: string; name: string; status: Status | "deleted"; variant_of?: string | null; needs_review?: boolean;
  review?: ReviewInfo | null; approval?: { by: { name: string }; at: string } | null; events: Ev[];
};
type Block = { round?: number; start?: Ev; end?: Ev; items: { ev: Ev; mails: Ev[] }[] };

/** Where it stands now, in words. */
function nowText(d: Data): string {
  if (d.review?.state === "pending") return stageText(d.review) || "Waiting for approval";
  if (d.review?.state === "changes") return "Sent back for changes";
  if (d.needs_review) return "Needs review";
  return ({ approved: "Completed (approved and locked)", edited: "Reopened for editing", draft: "Draft, never approved",
            new: "Not started", deleted: "Deleted" } as Record<string, string>)[d.status] || d.status;
}

const ROUND_END = new Set(["product.approve", "product.changes", "product.withdraw"]);
const TONE: Record<string, string> = {
  "product.approve": "ok", "product.approve_anyway": "ok", "product.review_ok": "ok", "product.to_management": "ok",
  "product.changes": "err", "product.review_changes": "err", "product.review_reset": "warn", "mail.failed": "err",
  "product.withdraw": "muted", "product.discard": "muted", "product.delete": "err", "variant.delete": "err",
};
const ICON: Record<string, any> = {
  "product.create": FilePlus2, "variant.create": FilePlus2, "product.submit": Send, "product.review_ok": CheckCircle2,
  "product.review_changes": MessageSquareWarning, "product.changes": MessageSquareWarning, "product.edit": Pencil,
  "product.approve": Hammer, "product.approve_anyway": Hammer, "product.to_management": Users, "product.reviewers": Users,
  "product.withdraw": Undo2, "product.reopen": RotateCcw, "product.review_reset": RotateCcw, "product.lock_take": UserCog,
  "product.download": Download, "mail.sent": Mail, "mail.failed": Mail, "variant.rebuild": Hammer,
};

const who = (e: string) => nameOf(e);
const names = (l?: string[]) => (l || []).map(who).join(", ");
/** record fields or step keys -> "Header, Hardware" */
const sections = (l?: string[]) =>
  [...new Set((l || []).map((k) => sectionLabel(k in STEP_FIELDS ? k : stepOf(k))))].join(", ");
const comments = (c?: Record<string, string>, g?: string) =>
  [...(g ? [g] : []), ...Object.entries(c || {}).map(([k, v]) => `${sectionLabel(k)}: ${v}`)];

/** The lines under an event: to whom, sections checked, comments, reasons. */
function lines(ev: Ev): string[] {
  const d = ev.detail || {};
  switch (ev.action) {
    case "product.submit": {
      const kept: string[] = d.kept || [];
      const to = (d.approvers || []).filter((e: string) => !kept.includes(e));
      return [
        to.length ? `To: ${names(to)}` : "Every reviewer's approval still held: straight to management",
        ...(kept.length ? [`Approval kept (nothing they checked changed): ${names(kept)}`] : []),
        ...(d.fresh ? ["Asked everyone to review again"] : []),
        ...(d.group ? ["Sent together with other datasheets of the family"] : []),
        ...(d.note ? [`Note: ${d.note}`] : []),
      ];
    }
    case "product.review_ok": return [`Checked: ${sections(d.sections)}`, ...(d.comment ? [`Comment: ${d.comment}`] : [])];
    case "product.review_changes": return comments(d.comments, d.general);
    case "product.changes": return comments(d.comments, d.general);
    case "product.edit": return d.changes?.length ? [] : d.changed?.length ? [`Changed: ${sections(d.changed)} (details weren't recorded for edits this old)`] : [];
    case "product.reviewers": return [...(d.added?.length ? [`Added: ${names(d.added)}`] : []), ...(d.removed?.length ? [`Taken off: ${names(d.removed)}`] : [])];
    case "product.approve_anyway": return [`Without waiting for: ${names(d.waiting_for) || "nobody"}`, `Reason: ${d.reason}`];
    case "product.approve": return d.pdf ? [`Files: ${d.pdf}${d.docx ? `, ${d.docx}` : ""}`] : [ev.summary];
    case "product.to_management": return [];
    default: return ev.summary ? [ev.summary] : [];
  }
}

function title(ev: Ev, inRound = true): string {
  switch (ev.action) {
    case "product.submit": return "Sent for review";
    case "product.review_ok": return "Reviewed and approved";
    case "product.review_changes": return "Reviewed: asked for changes";
    case "product.changes": return "Sent back to the editor for changes";
    case "product.to_management": return "Every reviewer approved: with management for the final approval";
    case "product.approve": return inRound ? "Final approval: approved & built" : "Approved & built";
    case "product.approve_anyway": return "Approved without waiting for every reviewer";
    case "product.edit": return ev.count > 1 ? `Edited (${ev.count} saves)` : "Edited";
    default: return ev.action_label;
  }
}

function group(events: Ev[], opts: { mails: boolean; downloads: boolean; edits: boolean }): Block[] {
  const blocks: Block[] = [];
  let round = 0;
  let cur: Block | null = null;
  for (const ev of events) {
    if (ev.action.startsWith("mail.")) {                         // an email: under the event it belongs to
      const last = <T,>(a?: T[]) => (a && a.length ? a[a.length - 1] : undefined);
      const host = last(cur?.items) || last(last(blocks)?.items);
      if (opts.mails && host) host.mails.push(ev);
      continue;
    }
    if (ev.action === "product.download" && !opts.downloads) continue;
    if (ev.action === "product.edit" && !opts.edits) continue;
    if (ev.action === "product.submit") {
      cur = { round: ++round, start: ev, items: [] };
      blocks.push(cur);
    }
    if (cur) {
      cur.items.push({ ev, mails: [] });
      if (ROUND_END.has(ev.action)) { cur.end = ev; cur = null; }
    } else {                                                   // between rounds: one box per stretch
      const prev = blocks.length ? blocks[blocks.length - 1] : undefined;
      if (prev && !prev.round) prev.items.push({ ev, mails: [] });
      else blocks.push({ items: [{ ev, mails: [] }] });
    }
  }
  for (const b of blocks) if (!b.round) b.items.reverse();     // a box of activity: newest first, like the page
  return blocks.reverse();                                     // newest first; inside a round, in order
}

function Item({ ev, mails, inRound = true }: { ev: Ev; mails: Ev[]; inRound?: boolean }) {
  const Icon = ICON[ev.action] || CircleDot;
  // "moved to management" happens on its own after the last approval: no "by"
  const by = ev.user_email === "system" || ev.action === "product.to_management" ? "" : ev.user_name || ev.user_email;
  return (
    <div className={`hist-item ${TONE[ev.action] || ""}`}>
      <span className="hist-dot"><Icon size={13} /></span>
      <div className="grow">
        <div className="hist-head">
          <b>{title(ev, inRound)}</b>
          {by && <span> by <b>{by}</b></span>}
          <span className="small muted"> · {fmtWhen(ev.at)}{ev.count > 1 && ev.last_at !== ev.at ? ` – ${fmtWhen(ev.last_at)}` : ""}</span>
        </div>
        {lines(ev).map((l, i) => <div key={i} className="small hist-line">{l}</div>)}
        {Array.isArray(ev.detail?.changes) && ev.detail.changes.length > 0 && (
          <div className="hist-changes">
            {ev.action !== "product.edit" && <div className="small muted">What {ev.action.endsWith("approve") ? "this approval changed" : "changed"} since the previous approved version:</div>}
            <ChangeList changes={ev.detail.changes as Change[]} />
          </div>
        )}
        {mails.map((m) => (
          <div key={m.id} className={`small hist-mail ${m.action === "mail.failed" ? "fail" : ""}`}>
            <Mail size={11} style={{ verticalAlign: -1 }} /> {m.action === "mail.failed" ? "Email failed: " : "Email: "}{m.summary}
            <span className="muted"> · {fmtWhen(m.at)}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function HistoryPage({ pid, onBack, openProduct }: { pid: string; onBack: () => void; openProduct: (id: string) => void }) {
  const [data, setData] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const [mails, setMails] = useState(false);
  const [downloads, setDownloads] = useState(false);
  const [edits, setEdits] = useState(true);
  useEffect(() => {
    setData(null);
    api.get<Data>(`/api/products/${encodeURIComponent(pid)}/history`).then(setData).catch((e) => setErr(e.message));
  }, [pid]);
  const blocks = useMemo(() => (data ? group(data.events, { mails, downloads, edits }) : []), [data, mails, downloads, edits]);

  const back = <button className="back-link" onClick={onBack}><ChevronLeft size={15} />Back</button>;
  if (err) return <div className="page-scroll"><div className="page-inner">{back}<Alert kind="err">{err}</Alert></div></div>;
  if (!data) return <div className="empty-state"><Loader2 className="spin" /></div>;

  const created = data.events.find((e) => e.action === "product.create" || e.action === "variant.create");
  // approved before approvals were recorded with the files: the audit log still knows who and when
  const lastApprove = [...data.events].reverse().find((e) => e.action === "product.approve");
  const approvedBy = data.approval?.by.name || lastApprove?.user_name || lastApprove?.user_email;
  const approvedAt = data.approval?.at || lastApprove?.at;
  const rounds = data.events.filter((e) => e.action === "product.submit").length;
  const downloadsN = data.events.filter((e) => e.action === "product.download").length;
  const mailsN = data.events.filter((e) => e.action.startsWith("mail.")).length;

  return (
    <div className="page-scroll">
      <div className="page-inner hist-page">
        {back}
        <h1 className="page-title"><History size={22} style={{ verticalAlign: -3, marginRight: 8 }} />History: {data.name}</h1>
        <Card title={<span className="row" style={{ gap: 8 }}>{data.name}{data.status !== "deleted" ? <Pill status={data.status as Status} /> : <span className="small muted">(deleted)</span>}</span>}
          sub={data.variant_of ? `Variant datasheet of ${data.variant_of}` : undefined}
          right={<div className="row" style={{ gap: 6 }}>
            {data.status !== "deleted" && <button className="btn" onClick={() => openProduct(pid)}>Open the datasheet</button>}
            <a className="btn" href={apiUrl(`/api/audit/export.csv?entity_id=${encodeURIComponent(pid)}`)}><Download size={15} />Export (CSV)</a>
          </div>}>
          <div className="hist-sum">
            <div><span className="small muted">Created</span>
              <div>{created ? <>{created.user_name || created.user_email} · {fmtWhen(created.at)}</> : "Before the app kept a log (imported)"}</div></div>
            <div><span className="small muted">Last approved</span>
              <div>{approvedAt ? <>{approvedBy} · {fmtWhen(approvedAt)}</> : "Not yet"}</div></div>
            <div><span className="small muted">Now</span>
              <div>{nowText(data)}</div></div>
            <div><span className="small muted">Review rounds</span><div>{rounds}</div></div>
          </div>
        </Card>

        {data.status !== "deleted" && (
          <Card title="Changes since the last approval"
            sub="Everything that is different in the datasheet now, compared with its last approved version.">
            <ChangesSinceApproval pid={pid} table={false} />
          </Card>
        )}

        <div className="row hist-filters">
          <label className="check small"><input type="checkbox" checked={edits} onChange={(e) => setEdits(e.target.checked)} />Edits</label>
          <label className="check small"><input type="checkbox" checked={mails} onChange={(e) => setMails(e.target.checked)} />Emails ({mailsN})</label>
          <label className="check small"><input type="checkbox" checked={downloads} onChange={(e) => setDownloads(e.target.checked)} />Downloads ({downloadsN})</label>
          <span className="spacer" />
          <a className="small" href={`#/audit/${encodeURIComponent(pid)}`}>Raw audit log entries</a>
        </div>

        {!blocks.length && <div className="small muted">Nothing recorded yet.</div>}
        <div className="stack" style={{ gap: 12 }}>
          {blocks.map((b, i) => b.round ? (
            <div key={i} className={`hist-round ${b.end ? (b.end.action === "product.approve" ? "ok" : b.end.action === "product.changes" ? "err" : "muted") : "open"}`}>
              <div className="hist-round-head">
                <b>Review round {b.round}</b>
                <span className="small muted">
                  {" "}· {fmtWhen(b.start!.at)}{b.end ? ` – ${fmtWhen(b.end.at)}` : ""} ·{" "}
                  {b.end ? (b.end.action === "product.approve" ? "approved" : b.end.action === "product.changes" ? "sent back for changes" : "withdrawn") : "in progress"}
                </span>
              </div>
              {b.items.map((it) => <Item key={it.ev.id} ev={it.ev} mails={it.mails} />)}
            </div>
          ) : (
            <div key={i} className="hist-round activity">
              <div className="hist-round-head">
                <b>Activity</b>
                <span className="small muted"> · {fmtWhen(b.items[b.items.length - 1].ev.at)}{b.items.length > 1 ? ` – ${fmtWhen(b.items[0].ev.at)}` : ""}</span>
              </div>
              {b.items.map((it) => <Item key={it.ev.id} ev={it.ev} mails={it.mails} inRound={false} />)}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
