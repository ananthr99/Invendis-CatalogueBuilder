import { useEffect, useState } from "react";
import { Loader2, Power, Workflow } from "lucide-react";
import { api, fmtWhen } from "../api";
import { Alert, Card, useUI } from "../ui";

type WF = { approval_required: boolean; changed_by: { email: string; name: string } | null; changed_at: string | null; pending: number };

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
            stay waiting: approvers can still approve them, or the editor withdraws and builds.</>}</> }
      : { title: "Turn on sending for approval?", ok: "Turn on",
          body: <>Editors will have to <b>send datasheets for approval</b> again; only approvers and management build and approve them.</> });
    if (!ok) return;
    setBusy(true);
    try {
      const d = await api.put<WF>("/api/settings/workflow", { approval_required: !on });
      setWf(d);
      toast(d.approval_required ? "Send for approval is on." : "Send for approval is off: editors build and download directly.");
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <Card title={<span className="row" style={{ gap: 7 }}><Workflow size={16} />Approval workflow</span>}
      sub="Whether editors must send datasheets for approval before they can be downloaded. Only the admin sees this."
      right={<button className={"btn" + (on ? "" : " primary")} disabled={busy} onClick={flip}>
        {busy ? <Loader2 size={15} className="spin" /> : <Power size={15} />}{on ? "Turn off" : "Turn on"}</button>}>
      <div className="stack" style={{ gap: 8 }}>
        {on
          ? <Alert kind="ok"><b>On.</b> Editors send datasheets for approval; approvers and management approve them. Downloads only after approval.</Alert>
          : <Alert kind="warn"><b>Off.</b> Editors build datasheets themselves and download them at once; nobody approves them.
              Approvers and management build as before.{wf.pending > 0 && ` ${wf.pending} datasheet(s) sent earlier are still waiting for approval.`}</Alert>}
        {wf.changed_at && <div className="small muted">Last changed by {wf.changed_by?.name || wf.changed_by?.email} · {fmtWhen(wf.changed_at)}</div>}
      </div>
    </Card>
  );
}
