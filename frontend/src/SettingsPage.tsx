import { useEffect, useState } from "react";
import { CheckCircle2, FolderOpen, Hammer, Loader2, Lock, Mail, Pencil, Save, ScanSearch, Send, XCircle } from "lucide-react";
import { useAuth } from "./auth";
import { api, fmtWhen, Job, Meta, waitJob } from "./api";
import { ApproversCard } from "./components/ApproversCard";
import { WorkflowCard } from "./components/WorkflowCard";
import { LogoLibrary } from "./components/LogoLibrary";
import { Alert, Card, Field, useUI } from "./ui";

/** Workspace tools that sat in the Streamlit sidebar: folders, completed register, batch rebuild, shared footer, logos. */
export function SettingsPage({ meta, refreshMeta, onStatus }: { meta: Meta; refreshMeta: () => void; onStatus: () => void }) {
  const { toast } = useUI();
  const { user } = useAuth();
  const [reg, setReg] = useState<{ completed: any[]; not_completed: { id: string; name: string }[] } | null>(null);
  const [mark, setMark] = useState<string[]>([]);
  const [earlier, setEarlier] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [footer, setFooter] = useState<Record<string, string>>(meta.shared_footer);
  const [footerSaved, setFooterSaved] = useState(false);

  const loadReg = () => api.get("/api/completed").then(setReg);
  useEffect(() => { loadReg(); }, []);
  useEffect(() => setFooter(meta.shared_footer), [meta.shared_footer]);

  const scan = async () => {
    const d = await api.post("/api/completed/scan");
    toast(d.found.length ? `${d.found.length} more found.` : "Nothing new found.");
    loadReg(); onStatus();
  };
  const markDone = async () => {
    await api.post("/api/completed/mark", { ids: mark });
    toast(`${mark.length} marked as completed.`);
    setMark([]); loadReg(); onStatus();
  };
  const rebuild = async (inclEarlier: boolean) => {
    try {
      const j = await waitJob(await api.post<Job>("/api/jobs/rebuild", { include_earlier: inclEarlier }), setJob);
      const r = j.result || {};
      toast(`Rebuilt ${r.products ?? r.rebuilt} datasheets and ${r.variants ?? 0} variant datasheets.`
        + (r.skipped?.length ? ` Not rebuilt (main product changed, an approver rebuilds them): ${r.skipped.join(", ")}.` : ""),
        !!r.skipped?.length);
      setFooterSaved(false); loadReg();
    } catch (e: any) { toast(e.message, true); }
  };
  const saveFooter = async () => {
    await api.put("/api/footer/shared", footer);
    setFooterSaved(true); refreshMeta();
    toast("Shared footer saved.");
  };
  const running = job?.status === "running";
  const tag: Record<string, string> = { app: "built here", detected: "earlier version", manual: "marked by hand" };

  return (
    <div className="page-scroll"><div className="page-inner">
      <h1 className="page-title">Settings & tools</h1>

      <Card title={<span className="row" style={{ gap: 7 }}><FolderOpen size={16} />Sources & folders</span>} sub="Set in backend/config.yaml → paths.">
        <div className="stack small" style={{ gap: 6 }}>
          <div>{meta.master.exists ? <CheckCircle2 size={14} color="var(--ok)" /> : <XCircle size={14} color="var(--err)" />} Master PDF: <span className="kbd">{meta.master.name}</span>{meta.master.exists && <span className="muted"> · {meta.master.pages} pages, {meta.master.briefs.length} products</span>}</div>
          <div>Product JSONs: <span className="kbd">{meta.paths.json_dir}</span> <span className="muted">(new products go in its <b>custom</b> folder)</span></div>
          <div>Images: <span className="kbd">{meta.paths.images_dir}</span></div>
          <div>Output: <span className="kbd">{meta.paths.output_dir}</span></div>
        </div>
      </Card>

      <Card title={`Completed products (${reg?.completed.length ?? "…"})`} sub="Products whose datasheet is done. They are locked and never rebuilt unless you reopen them. Datasheets already in the output folder are added automatically."
        right={<button className="btn" onClick={scan}><ScanSearch size={15} />Scan output folder again</button>}>
        <div className="stack">
          <div className="list-compact">
            {reg?.completed.map((e) => (
              <div key={e.id}>{e.locked !== false ? <Lock size={13} color="var(--ok)" /> : <Pencil size={13} color="var(--info)" />}
                <b style={{ flex: 1 }}>{e.name || e.id}</b><span className="muted">{fmtWhen(e.generated_at || "").slice(0, 10)}</span><span className="muted" style={{ width: 110 }}>{tag[e.source] || ""}</span></div>
            ))}
          </div>
          {reg && reg.not_completed.length > 0 && <Field label="Mark as completed (datasheet made elsewhere)">
            <div className="multi">
              {reg.not_completed.map((p) => (
                <button key={p.id} className={`chip ${mark.includes(p.id) ? "on" : ""}`} onClick={() => setMark(mark.includes(p.id) ? mark.filter((x) => x !== p.id) : [...mark, p.id])}>{p.name}</button>
              ))}
            </div>
            <div><button className="btn" disabled={!mark.length} onClick={markDone}>Mark {mark.length || ""} selected as completed</button></div>
          </Field>}
        </div>
      </Card>

      <Card title="Batch rebuild" sub="Re-render completed products and approved variant datasheets from their saved content (e.g. after a template or footer change). Variants whose main product changed since are left for an approver to rebuild.">
        <div className="stack">
          <label className="check"><input type="checkbox" checked={earlier} onChange={(e) => setEarlier(e.target.checked)} />
            Also rebuild products built with the earlier version <span className="muted small">(off by default, so datasheets you already delivered are left untouched)</span></label>
          <div className="row">
            <button className="btn primary" disabled={running} onClick={() => rebuild(earlier)}>{running ? <Loader2 size={15} className="spin" /> : <Hammer size={15} />}Rebuild completed products</button>
            {job && <JobBar job={job} />}
          </div>
        </div>
      </Card>

      <Card title="Footer (shared by all products)" sub="Used on every datasheet unless a product overrides a field in its own Footer section. Saved to config.yaml.">
        <div className="stack">
          <div className="grid2">
            {Object.entries(meta.footer_fields).map(([f, label]) => (
              <Field key={f} label={label}><input className="input" value={footer[f] ?? ""} onChange={(e) => setFooter({ ...footer, [f]: e.target.value })} /></Field>
            ))}
          </div>
          <div><button className="btn primary" onClick={saveFooter}><Save size={15} />Save shared footer</button></div>
          {footerSaved && <Alert kind="ok">
            Saved. The preview uses it now; completed PDFs and Word files update only when rebuilt.
            <div style={{ marginTop: 8 }}><button className="btn sm" disabled={running} onClick={() => rebuild(false)} title="Products built with the earlier version are not touched.">Rebuild completed products now</button></div>
          </Alert>}
        </div>
      </Card>

      <LogoLibrary logos={meta.logos} onChanged={refreshMeta} startOpen />
      {user.admin && <WorkflowCard />}
      {(user.admin || user.role === "management") && <ApproversCard />}
      {(user.admin || user.role === "management") && <EmailCard />}
    </div></div>
  );
}

type MailStatus = {
  mode: "console" | "graph" | "off"; sender: string; redirect_to: string; public_url: string; problem: string;
  queued: number; waiting_error: string;
  last_sent: { subject: string; to: string[]; at: string } | null;
  last_failed: { subject: string; to: string[]; at: string; error: string } | null;
};
const MODE_TEXT = {
  console: "Console (testing): nothing is sent; each email is saved as a file in backend/work/mail/ on the server.",
  graph: "Microsoft 365: emails are sent from the shared mailbox.",
  off: "Off: no emails are sent.",
};

/** Settings > Email (management and the admin): how email is set up, the last sent / failed email, and a test email. */
function EmailCard() {
  const { toast } = useUI();
  const [s, setS] = useState<MailStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api.get<MailStatus>("/api/mail/status").then(setS).catch(() => setS(null));
  useEffect(() => { load(); }, []);
  if (!s) return null;
  const test = async () => {
    setBusy(true);
    try {
      await api.post("/api/mail/test");
      toast(s.mode === "console" ? "Test email saved in backend/work/mail/ (console mode)." : "Test email sent to you: check your inbox in a minute.");
      setTimeout(load, 4000);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  return (
    <Card title={<span className="row" style={{ gap: 7 }}><Mail size={16} />Email</span>}
      sub="Approval emails: sent for approval, approved, changes requested, withdrawn. Set in the backend settings (MAIL_MODE, MAIL_SENDER, ...)."
      right={<button className="btn" disabled={busy || s.mode === "off"} onClick={test}>{busy ? <Loader2 size={15} className="spin" /> : <Send size={15} />}Send a test email to me</button>}>
      <div className="stack" style={{ gap: 8 }}>
        <div className="small"><b>Mode:</b> {MODE_TEXT[s.mode]}</div>
        {s.mode === "graph" && <div className="small"><b>From:</b> {s.sender || "(not set)"}</div>}
        <div className="small"><b>Links in emails open:</b> <span className="kbd">{s.public_url}</span></div>
        {s.redirect_to && <Alert kind="warn">Testing: every email goes only to <b>{s.redirect_to}</b> (MAIL_REDIRECT_TO), marked [TEST].</Alert>}
        {s.problem && <Alert kind="err">Email can't be sent: {s.problem}</Alert>}
        {s.queued > 0 && <Alert kind={s.waiting_error ? "warn" : "info"}>{s.queued} email(s) waiting to be sent{s.waiting_error ? ` · last try failed: ${s.waiting_error}` : ""}.</Alert>}
        <div className="small muted">Last sent: {s.last_sent ? <>{s.last_sent.subject} → {s.last_sent.to.join(", ")} · {fmtWhen(s.last_sent.at)}</> : "none yet"}</div>
        {s.last_failed && <div className="small" style={{ color: "var(--err)" }}>Last failed: {s.last_failed.subject} → {s.last_failed.to.join(", ")} · {fmtWhen(s.last_failed.at)} · {s.last_failed.error}</div>}
      </div>
    </Card>
  );
}

export function JobBar({ job }: { job: Job }) {
  return (
    <div style={{ flex: 1, minWidth: 200 }} className="stack">
      <div className="progress"><div style={{ width: `${Math.round(job.progress * 100)}%`, background: job.status === "error" ? "var(--err)" : undefined }} /></div>
      <span className="small muted">{job.status === "done" ? "Done" : job.status === "error" ? job.error : job.message}</span>
    </div>
  );
}
