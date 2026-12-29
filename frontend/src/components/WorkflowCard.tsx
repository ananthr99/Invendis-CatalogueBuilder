import { useEffect, useState } from "react";
import { ClipboardCheck, Loader2, Power, Undo2, Workflow } from "lucide-react";
import { api, fmtWhen } from "../api";
import { Alert, Card, useUI } from "../ui";

type WF = { approval_required: boolean; changed_by: { email: string; name: string } | null; changed_at: string | null; pending: number;
  datasheets: number; needs_review: number };

/** Settings > Approval workflow (the admin only): turn "Send for approval" on or off. */
export function WorkflowCard() {
  const { toast, confirm } = useUI();
  const [wf, setWf] = useState<WF | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get<WF>("/api/settings/workflow").then(setWf).catch((e) => toast(e.message, true)); }, []);
  if (!wf) return null;
  const on = wf.approval_required;

  const flip = async () => {
    const ok = await confirm(on
      ? { title: "Turn off sending for approval?", ok: "Turn off", danger: true,
          body: <>Editors will build datasheets themselves (<b>Build PDF &amp; Word</b>) and can download them at once, with nobody
            approving them. {wf.pending > 0 && <>The {wf.pending} datasheet{wf.pending === 1 ? "" : "s"} already waiting for approval
            stay waiting: their reviewers can still approve them, or the editor withdraws and builds.</>}</> }
      : { title: "Turn on sending for approval?", ok: "Turn on",
          body: <>Editors will have to <b>send datasheets for approval</b> again; reviewers and management approve them.</> });
    if (!ok) return;
    setBusy(true);
    try {
      const d = await api.put<WF>("/api/settings/workflow", { approval_required: !on });
      setWf(d);
      toast(d.approval_required ? "Send for approval is on." : "Send for approval is off: editors build and download directly.");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  const requireAll = async (undo = false) => {
    const ok = await confirm(undo
      ? { title: "Take the review requirement off?", ok: "Take it off",
          body: <>Datasheets that still need their review and <b>haven't been sent</b> go back to approved and locked, as they were.
            Those already sent for review, or sent back, stay in the review.</> }
      : { title: "Require a review for every datasheet?", ok: "Require a review", danger: true,
          body: <>All {wf.datasheets} delivered datasheets (main products and variants) are marked <b>Needs review</b> and opened
            for editing. Editors check each one and send it for review; it is approved again only through the review.
            <br /><br />Nothing is deleted: their <b>current PDF and Word stay downloadable</b> (and in the Master Catalogue) until
            the new version is approved. No emails are sent.</> });
    if (!ok) return;
    setBusy(true);
    try {
      const d = await api.post<WF & { changed: number }>("/api/settings/workflow/require-review", undo ? { undo: true } : {});
      setWf(d);
      toast(undo ? `${d.changed} datasheet(s) are approved and locked again.` : `${d.changed} datasheet(s) now need a review.`);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <Card title={<span className="row" style={{ gap: 7 }}><Workflow size={16} />Approval workflow</span>}
      sub="Whether editors must send datasheets for approval before they can be downloaded. Only the admin sees this."
      right={<button className={"btn" + (on ? "" : " primary")} disabled={busy} onClick={flip}>
        {busy ? <Loader2 size={15} className="spin" /> : <Power size={15} />}{on ? "Turn off" : "Turn on"}</button>}>
      <div className="stack" style={{ gap: 8 }}>
        {on
          ? <Alert kind="ok"><b>On.</b> Editors send datasheets for review; reviewers and management approve them. Downloads only after approval.</Alert>
          : <Alert kind="warn"><b>Off.</b> Editors build datasheets themselves and download them at once; nobody approves them.
              Approvers and management build as before.{wf.pending > 0 && ` ${wf.pending} datasheet(s) sent earlier are still waiting for approval.`}</Alert>}
        {wf.changed_at && <div className="small muted">Last changed by {wf.changed_by?.name || wf.changed_by?.email} · {fmtWhen(wf.changed_at)}</div>}
        <div className="wf-review">
          <div className="grow">
            <b><ClipboardCheck size={14} style={{ verticalAlign: -2 }} /> Review every datasheet</b>
            <div className="small muted">
              {wf.needs_review
                ? <>{wf.needs_review} of {wf.datasheets} datasheets still need their review (their current files stay downloadable meanwhile).</>
                : <>Mark all {wf.datasheets} delivered datasheets as <b>Needs review</b>, so each one is reviewed and approved again.</>}
            </div>
          </div>
          {wf.needs_review > 0 && (
            <button className="btn sm" disabled={busy} onClick={() => requireAll(true)} title="For datasheets not yet sent for review">
              <Undo2 size={14} />Take it off
            </button>
          )}
          <button className="btn sm" disabled={busy || !on || wf.needs_review === wf.datasheets} onClick={() => requireAll(false)}
            title={!on ? "Turn sending for approval on first" : ""}>
            <ClipboardCheck size={14} />Require a review for every datasheet
          </button>
        </div>
      </div>
    </Card>
  );
}
