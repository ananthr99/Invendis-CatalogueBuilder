import { useEffect, useState } from "react";
import { ClipboardCheck, Loader2, Mail, Power, ShieldCheck, Undo2, Workflow } from "lucide-react";
import { api, fmtWhen } from "../api";
import { Alert, Card, useUI } from "../ui";

type WF = { approval_required: boolean; changed_by: { email: string; name: string } | null; changed_at: string | null; pending: number;
  datasheets: number; needs_review: number; management_on_reviews: boolean;
  mgmt_changed_by: { email: string; name: string } | null; mgmt_changed_at: string | null;
  admin_on_emails: boolean; admin_changed_by: { email: string; name: string } | null; admin_changed_at: string | null };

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

  const mgmtEmails = async () => {
    const turnOn = !wf.management_on_reviews;
    setBusy(true);
    try {
      const d = await api.put<WF>("/api/settings/workflow/review-emails", { management: turnOn });
      setWf(d);
      toast(turnOn ? "Management is copied on review emails again." : "Management now gets only the approval emails.");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  const adminEmails = async () => {
    const turnOn = !wf.admin_on_emails;
    setBusy(true);
    try {
      const d = await api.put<WF>("/api/settings/workflow/admin-emails", { admin: turnOn });
      setWf(d);
      toast(turnOn ? "The admin is now copied on every review and approval email." : "The admin is no longer copied on the workflow emails.");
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
        <div className="wf-review">
          <div className="grow">
            <b><Mail size={14} style={{ verticalAlign: -2 }} /> Copy management on review emails</b>
            <div className="small muted">
              {wf.management_on_reviews
                ? <><b>On.</b> Management is copied on every review email (sent for review, check again, changes requested, withdrawn) as well as the approval emails.</>
                : <><b>Off.</b> Management gets only the approval emails (final approval needed, approved). Review emails go to the reviewers
                    and editors; a datasheet already waiting for management's final approval still tells them if it is sent back or withdrawn.</>}
              {wf.mgmt_changed_at && <> Last changed by {wf.mgmt_changed_by?.name || wf.mgmt_changed_by?.email} · {fmtWhen(wf.mgmt_changed_at)}</>}
            </div>
          </div>
          <button className={"btn sm" + (wf.management_on_reviews ? "" : " primary")} disabled={busy} onClick={mgmtEmails}>
            <Mail size={14} />{wf.management_on_reviews ? "Stop copying management" : "Copy management"}
          </button>
        </div>
        <div className="wf-review">
          <div className="grow">
            <b><ShieldCheck size={14} style={{ verticalAlign: -2 }} /> Copy the admin on all workflow emails</b>
            <div className="small muted">
              {wf.admin_on_emails
                ? <><b>On.</b> The admin is in Cc of every review and approval email: sent for review, check again, reviewers changed,
                    changes requested, final approval needed, approved and withdrawn.</>
                : <><b>Off.</b> The admin gets only the emails their role brings (for example as a reviewer or management).</>}
              {wf.admin_changed_at && <> Last changed by {wf.admin_changed_by?.name || wf.admin_changed_by?.email} · {fmtWhen(wf.admin_changed_at)}</>}
            </div>
          </div>
          <button className={"btn sm" + (wf.admin_on_emails ? "" : " primary")} disabled={busy} onClick={adminEmails}>
            <ShieldCheck size={14} />{wf.admin_on_emails ? "Stop copying the admin" : "Copy the admin"}
          </button>
        </div>
      </div>
    </Card>
  );
}
