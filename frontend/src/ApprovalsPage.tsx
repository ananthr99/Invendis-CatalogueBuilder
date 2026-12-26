// "Awaiting approval" tab: what waits for the signed-in person (approvers: their categories; management: all)
// and what they sent themselves. "Review" opens one product on its own: the finished datasheet with
// Approve & build, or Request changes with comments per section. The approval email links to #/approvals.
import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  Hammer,
  Hourglass,
  Layers,
  Loader2,
  MessageSquareWarning,
  Plus,
  Undo2,
  X,
} from "lucide-react";
import {
  api,
  ApprovalItem,
  Approvals,
  fmtWhen,
  GroupInfo,
  Job,
  waitJob,
  Rec,
  REVIEW_SECTIONS,
  ReviewInfo,
  sectionLabel,
  Status,
} from "./api";
import { Preview } from "./components/Preview";
import { Alert, Card, Pill, useUI } from "./ui";
import { useAuth } from "./auth";

// ------------------------------------------------------------------ the list
export function ApprovalsPage({
  data,
  refresh,
  review,
  openProduct,
}: {
  data: Approvals | null;
  refresh: () => void;
  review: (id: string) => void;
  openProduct: (id: string) => void;
}) {
  const { user } = useAuth();
  useEffect(() => {
    refresh(); // fresh list on every visit
  }, []); // eslint-disable-line

  const approver =
    user.role === "approver" ||
    user.role === "management" ||
    !!data?.to_review.length;
  return (
    <div className="page-scroll">
      <div className="page-inner">
        <h1 className="page-title">Awaiting approval</h1>
        {!data ? (
          <div className="row-msg">
            <Loader2 className="spin" size={18} />
            Loading…
          </div>
        ) : (
          <>
            {approver && (
              <Card
                title={`Waiting for your approval (${data.to_review.length})`}
                sub={
                  user.role === "approver"
                    ? `Products in ${(user.categories || []).join(", ")} sent for approval, oldest first.`
                    : "Every product sent for approval, oldest first."
                }
              >
                {data.to_review.length ? (
                  <div className="appr-list">
                    {bundle(data.to_review).map((b) =>
                      b.group ? (
                        <GroupRow key={b.group} gid={b.group} g={data.groups?.[b.group]} items={b.items}
                          action={<a className="btn primary" href={`#/review-group/${b.group}`}>Review</a>} />
                      ) : (
                        <Row
                          key={b.items[0].id}
                          it={b.items[0]}
                          action={
                            <button
                              className="btn primary"
                              onClick={() => review(b.items[0].id)}
                            >
                              Review
                            </button>
                          }
                        />
                      ),
                    )}
                  </div>
                ) : (
                  <div className="appr-empty">
                    <CheckCircle2 size={18} color="var(--ok)" />
                    <span>All done: nothing is waiting for your approval.</span>
                    <a href="#/">Go to Products</a>
                  </div>
                )}
              </Card>
            )}
            <Card
              title={`Sent by you (${data.mine.length})`}
              sub="Products you sent for approval: still waiting, or sent back with changes to make."
            >
              {data.mine.length ? (
                <div className="appr-list">
                  {bundle(data.mine).map((b) =>
                    b.group ? (
                      <GroupRow key={b.group} gid={b.group} g={data.groups?.[b.group]} items={b.items} mine
                        openProduct={openProduct}
                        action={<a className="btn" href={`#/review-group/${b.group}`}>Open</a>} />
                    ) : (
                      <Row
                        key={b.items[0].id}
                        it={b.items[0]}
                        mine
                        action={
                          <button
                            className={`btn ${b.items[0].state === "changes" ? "primary" : ""}`}
                            onClick={() => openProduct(b.items[0].id)}
                          >
                            {b.items[0].state === "changes" ? "Make the changes" : "Open"}
                          </button>
                        }
                      />
                    ),
                  )}
                </div>
              ) : (
                <div className="small muted">
                  Nothing sent for approval by you.
                </div>
              )}
            </Card>
          </>
        )}
      </div>
    </div>
  );
}

/** Items sent together become one entry (in the order of the first one); the rest stay single. */
function bundle(items: ApprovalItem[]): { group?: string; items: ApprovalItem[] }[] {
  const out: { group?: string; items: ApprovalItem[] }[] = [];
  for (const it of items) {
    const b = it.group ? out.find((x) => x.group === it.group) : undefined;
    b ? b.items.push(it) : out.push({ group: it.group, items: [it] });
  }
  return out;
}

/** A group request: "RTXX family · 3 datasheets", each with its state. */
function GroupRow({ gid, g, items, action, mine, openProduct }: {
  gid: string; g?: GroupInfo; items: ApprovalItem[]; action: React.ReactNode; mine?: boolean;
  openProduct?: (id: string) => void;
}) {
  const first = items[0];
  return (
    <div className="appr-row">
      <div className="grow">
        <div className="appr-name">
          <Layers size={15} />
          {g?.family_name || first.variant_of || first.name} family
          <span className="small muted" style={{ fontWeight: 400 }}>
            {items.length} datasheet{items.length === 1 ? "" : "s"} sent together
          </span>
        </div>
        <div className="small muted">
          {first.cat || "No category"} · sent{mine ? "" : <> by <b>{first.by.name}</b></>} · {fmtWhen(first.at)}
        </div>
        <div className="grp-chips">
          {items.map((it) => (
            <button key={it.id} className="grp-chip" title={mine ? "Open this datasheet" : undefined}
              onClick={() => (mine && openProduct ? openProduct(it.id) : (location.hash = `/review-group/${gid}`))}>
              {it.name}
              <Pill status={it.state as Status} />
            </button>
          ))}
        </div>
        {first.note && <div className="review-note">{first.note}</div>}
      </div>
      {action}
    </div>
  );
}

function Row({
  it,
  action,
  mine,
}: {
  it: ApprovalItem;
  action: React.ReactNode;
  mine?: boolean;
}) {
  const r = it.review;
  const n = r ? Object.keys(r.comments).length + (r.general ? 1 : 0) : 0;
  return (
    <div className="appr-row">
      <div className="grow">
        <div className="appr-name">
          {it.name}
          {it.variant_of && <span className="small muted" style={{ fontWeight: 400 }}>variant of {it.variant_of}</span>}
          <Pill status={it.state as Status} />
        </div>
        <div className="small muted">
          {it.cat || "No category"} · sent{mine ? "" : <> by <b>{it.by.name}</b></>}{" "}
          · {fmtWhen(it.at)}
        </div>
        {it.state === "changes" && r ? (
          <div className="small appr-changes">
            Changes requested by <b>{r.by.name}</b> · {fmtWhen(r.at)} · {n}{" "}
            comment{n === 1 ? "" : "s"}
          </div>
        ) : (
          it.note && <div className="review-note">{it.note}</div>
        )}
      </div>
      {action}
    </div>
  );
}

// ------------------------------------------------------------------ one product: approve or request changes
type Opened = {
  id: string;
  status: Status;
  cat: string;
  record?: Rec;
  can_approve: boolean;
  review?: ReviewInfo;
  variant?: { parent: string; parent_name: string; attrs: Record<string, string> };
};

export function ReviewScreen({
  pid,
  name,
  onDone,
  onBack,
  openProduct,
}: {
  pid: string;
  name: string;
  onDone: () => void;
  onBack: () => void;
  openProduct: (id: string) => void;
}) {
  const { toast, confirm } = useUI();
  const [data, setData] = useState<Opened | null>(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState<"" | "approve" | "changes">("");
  const [general, setGeneral] = useState("");
  const [comments, setComments] = useState<Record<string, string>>({});

  useEffect(() => {
    api
      .get<Opened>(`/api/products/${pid}`)
      .then(setData)
      .catch((e) => setErr(e.message));
  }, [pid]);

  const back = (
    <button className="back-link" onClick={onBack}>
      <ChevronLeft size={15} />
      Back to awaiting approval
    </button>
  );
  if (err)
    return (
      <div className="page-scroll">
        <div className="page-inner">
          {back}
          <Alert kind="err">{err}</Alert>
        </div>
      </div>
    );
  if (!data)
    return (
      <div className="empty-state">
        <Loader2 className="spin" />
      </div>
    );

  const title = data.record?.name || name;
  const rv = data.review;
  // no longer waiting (approved, withdrawn or sent back by someone else), or not this person's category
  if (data.status !== "pending" || !rv || !data.can_approve || !data.record)
    return (
      <div className="page-scroll">
        <div className="page-inner">
          {back}
          <Card title={title}>
            <div className="stack">
              <div className="small muted">
                {data.status !== "pending" ? (
                  <>
                    This product is no longer waiting for approval. It is now{" "}
                    <Pill status={data.status} />.
                  </>
                ) : (
                  <>
                    Only an approver for {data.cat || "this category"} or
                    management can approve it.
                  </>
                )}
              </div>
              <div>
                <button className="btn" onClick={() => openProduct(pid)}>
                  Open the product
                </button>
              </div>
            </div>
          </Card>
        </div>
      </div>
    );

  const opened = Object.keys(comments);
  const filled =
    Object.values(comments).filter((v) => v.trim()).length +
    (general.trim() ? 1 : 0);

  const approve = async () => {
    setBusy("approve");
    try {
      await api.post(`/api/products/${pid}/approve`, data.record);
      toast(`${title} approved: PDF and Word built.`);
      onDone();
    } catch (e: any) {
      toast(e.message, true);
      setBusy("");
    }
  };
  const sendBack = async () => {
    if (
      !(await confirm({
        title: `Send ${title} back for changes?`,
        body: `${rv.by.name} will see your ${filled} comment${filled === 1 ? "" : "s"} and can edit it again, then send it for approval again.`,
        ok: "Request changes",
        danger: true,
      }))
    )
      return;
    setBusy("changes");
    try {
      const filledComments = Object.fromEntries(
        Object.entries(comments).filter(([, v]) => v.trim()),
      );
      await api.post(`/api/products/${pid}/request-changes`, {
        comments: filledComments,
        general,
      });
      toast(`${title} sent back to ${rv.by.name} with your comments.`);
      onDone();
    } catch (e: any) {
      toast(e.message, true);
      setBusy("");
    }
  };

  return (
    <div className="workspace">
      <div className="editor-col">
        {back}
        <div className="phead">
          <div className="grow">
            <h1>
              {title}
              <Pill status="pending" />
            </h1>
            <div className="small muted" style={{ marginTop: 4 }}>
              {data.cat}
              {data.variant && <> · variant of <b>{data.variant.parent_name}</b> ({Object.entries(data.variant.attrs).map(([k, v]) => `${k}: ${v || "—"}`).join(" · ")})</>}
            </div>
          </div>
        </div>
        <div className="stack" style={{ marginTop: 12 }}>
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <h3 style={{ margin: 0 }}>Sent for approval</h3>
                <div className="small muted" style={{ marginTop: 3 }}>
                  by <b>{rv.by.name}</b> · {fmtWhen(rv.at)}
                </div>
              </div>
              <Hourglass size={20} color="var(--pending)" />
            </div>
            {rv.note ? (
              <div className="review-note">{rv.note}</div>
            ) : (
              <div className="small muted" style={{ marginTop: 8 }}>
                No note from the editor.
              </div>
            )}
          </div>

          <Card
            title="Approve"
            sub="Builds the PDF and Word files and locks the datasheet."
          >
            <div className="stack" style={{ gap: 10 }}>
              <label className="check">
                <input
                  type="checkbox"
                  checked={ok}
                  onChange={(e) => setOk(e.target.checked)}
                />
                I have reviewed this datasheet and approve it
              </label>
              <div>
                <button
                  className="btn success"
                  disabled={!ok || !!busy}
                  onClick={approve}
                >
                  {busy === "approve" ? (
                    <Loader2 size={15} className="spin" />
                  ) : (
                    <Hammer size={15} />
                  )}
                  {busy === "approve" ? "Building PDF & Word…" : "Approve & build"}
                </button>
              </div>
            </div>
          </Card>

          <Card
            title="Request changes"
            sub="Tell the editor exactly what to change: a general comment, and/or a comment on each section that needs work."
          >
            <div className="stack" style={{ gap: 10 }}>
              <textarea
                className="textarea"
                rows={3}
                value={general}
                onChange={(e) => setGeneral(e.target.value)}
                placeholder="General comment (optional)"
              />
              {opened.map((k) => (
                <div key={k} className="rv-sec">
                  <div className="rv-sec-head">
                    <b>{sectionLabel(k)}</b>
                    <button
                      className="iconbtn"
                      title="Remove this comment"
                      onClick={() =>
                        setComments((c) => {
                          const n = { ...c };
                          delete n[k];
                          return n;
                        })
                      }
                    >
                      <X size={15} />
                    </button>
                  </div>
                  <textarea
                    className="textarea"
                    rows={2}
                    autoFocus
                    value={comments[k]}
                    onChange={(e) =>
                      setComments((c) => ({ ...c, [k]: e.target.value }))
                    }
                    placeholder={`What should change in ${sectionLabel(k)}?`}
                  />
                </div>
              ))}
              <div>
                <div className="small muted" style={{ marginBottom: 6 }}>
                  Comment on a section:
                </div>
                <div className="chips">
                  {REVIEW_SECTIONS.filter(([k]) => !(k in comments) && !(data.variant && k === "ordering")).map(
                    ([k, l]) => (
                      <button
                        key={k}
                        className="chip"
                        onClick={() => setComments((c) => ({ ...c, [k]: "" }))}
                      >
                        <Plus size={11} style={{ verticalAlign: -1 }} /> {l}
                      </button>
                    ),
                  )}
                </div>
              </div>
              <div>
                <button
                  className="btn danger"
                  disabled={!filled || !!busy}
                  onClick={sendBack}
                  title={filled ? "" : "Write at least one comment first"}
                >
                  {busy === "changes" ? (
                    <Loader2 size={15} className="spin" />
                  ) : (
                    <MessageSquareWarning size={15} />
                  )}
                  Request changes
                </button>
              </div>
            </div>
          </Card>
        </div>
      </div>
      <div className="preview-col">
        <Preview rec={data.record} />
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ a group request: several datasheets, one screen
type GroupItem = { id: string; name: string; exists: boolean; state: "pending" | "changes" | null;
  decision: { state: "approved" | "changes" | "withdrawn"; by: { name: string }; at: string } | null;
  variant_of: string | null; can_approve: boolean };
type Group = Omit<GroupInfo, "items"> & { id: string; items: GroupItem[] };
const DECISION_LABEL = { approved: "Approved", changes: "Changes requested", withdrawn: "Withdrawn" } as const;

export function GroupReviewScreen({ gid, onBack, onDone }: { gid: string; onBack: () => void; onDone: () => void }) {
  const { toast, confirm } = useUI();
  const { user } = useAuth();
  const [g, setG] = useState<Group | null>(null);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [item, setItem] = useState<Opened | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState<"" | "approve" | "changes" | "all" | "withdraw">("");
  const [job, setJob] = useState<Job | null>(null);
  const [general, setGeneral] = useState("");
  const [comments, setComments] = useState<Record<string, string>>({});

  const load = async (keep?: string | null) => {
    try {
      const d = await api.get<Group>(`/api/approvals/groups/${gid}`);
      setG(d);
      const waiting = d.items.filter((i) => i.state === "pending");
      setSel((cur) => (keep && d.items.some((i) => i.id === keep) && d.items.find((i) => i.id === keep)!.state === "pending"
        ? keep : waiting[0]?.id || cur || d.items[0]?.id || null));
    } catch (e: any) { setErr(e.message); }
  };
  useEffect(() => { load(); }, [gid]); // eslint-disable-line
  useEffect(() => {
    if (!sel) return;
    setItem(null); setOk(false); setGeneral(""); setComments({});
    api.get<Opened>(`/api/products/${sel}`).then(setItem).catch((e) => toast(e.message, true));
  }, [sel]); // eslint-disable-line

  const back = <button className="back-link" onClick={onBack}><ChevronLeft size={15} />Back to awaiting approval</button>;
  if (err) return <div className="page-scroll"><div className="page-inner">{back}<Alert kind="err">{err}</Alert></div></div>;
  if (!g) return <div className="empty-state"><Loader2 className="spin" /></div>;

  const waiting = g.items.filter((i) => i.state === "pending");
  const canReview = waiting.some((i) => i.can_approve);
  const mine = g.by.email.toLowerCase() === (user.email || "").toLowerCase();
  const cur = g.items.find((i) => i.id === sel);
  const filled = Object.values(comments).filter((v) => v.trim()).length + (general.trim() ? 1 : 0);
  const afterAction = async (msg: string) => {
    toast(msg);
    setBusy("");
    await load(null);
  };

  const approveOne = async () => {
    if (!item?.record || !cur) return;
    setBusy("approve");
    try { await api.post(`/api/products/${cur.id}/approve`, item.record); await afterAction(`${cur.name} approved: PDF and Word built.`); }
    catch (e: any) { toast(e.message, true); setBusy(""); }
  };
  const sendBack = async () => {
    if (!cur) return;
    setBusy("changes");
    try {
      await api.post(`/api/products/${cur.id}/request-changes`, {
        comments: Object.fromEntries(Object.entries(comments).filter(([, v]) => v.trim())), general });
      await afterAction(`${cur.name} sent back with your comments.`);
    } catch (e: any) { toast(e.message, true); setBusy(""); }
  };
  const approveAll = async () => {
    if (!(await confirm({ title: `Approve all ${waiting.length} remaining datasheets?`, body: `Builds the PDF and Word files for ${waiting.map((i) => i.name).join(", ")} and locks them. Check each one first: tick through the tabs.`, ok: `Approve all ${waiting.length}` }))) return;
    setBusy("all");
    try {
      const j = await waitJob(await api.post<Job>(`/api/approvals/groups/${gid}/approve`), setJob);
      const r = j.result || {};
      if (r.failed?.length) toast(`Approved ${r.approved.length}; not approved: ${r.failed.map((f: any) => `${f.name} (${f.error})`).join("; ")}`, true);
      else toast(`All ${r.approved.length} approved: PDF and Word built.`);
    } catch (e: any) { toast(e.message, true); }
    setJob(null); setBusy(""); await load(null);
  };
  const withdrawAll = async () => {
    if (!(await confirm({ title: "Withdraw the whole group?", body: "Every datasheet of this request that is still waiting goes back to draft, and the approvers get one email.", ok: "Withdraw all" }))) return;
    setBusy("withdraw");
    try { await api.post(`/api/approvals/groups/${gid}/withdraw`); toast("Group withdrawn: the datasheets can be edited again."); onDone(); }
    catch (e: any) { toast(e.message, true); setBusy(""); }
  };

  return (
    <div className="workspace">
      <div className="editor-col">
        {back}
        <div className="phead">
          <div className="grow">
            <h1><Layers size={20} style={{ verticalAlign: -2, marginRight: 6 }} />{g.family_name} family</h1>
            <div className="small muted" style={{ marginTop: 4 }}>
              {g.items.length} datasheets sent together by <b>{g.by.name}</b> · {fmtWhen(g.at)} · {g.category}
            </div>
          </div>
        </div>
        <div className="stack" style={{ marginTop: 12 }}>
          {g.note && <div className="review-note">{g.note}</div>}

          <div className="grp-tabs">
            {g.items.map((i) => (
              <button key={i.id} className={`grp-tab ${i.id === sel ? "on" : ""}`} onClick={() => setSel(i.id)}>
                <span>{i.name}</span>
                {i.state === "pending" ? <Pill status="pending" />
                  : i.decision ? <span className={`grp-dec ${i.decision.state}`}>{DECISION_LABEL[i.decision.state]}</span>
                  : <span className="small muted">—</span>}
              </button>
            ))}
          </div>

          {(canReview && waiting.length > 0) || ((mine || user.role === "management") && waiting.length > 0) ? (
            <div className="row" style={{ gap: 8 }}>
              {canReview && waiting.length > 0 && (
                <button className="btn success" disabled={!!busy} onClick={approveAll}>
                  {busy === "all" ? <Loader2 size={15} className="spin" /> : <Hammer size={15} />}
                  Approve all remaining ({waiting.length})
                </button>
              )}
              {(mine || user.role === "management") && waiting.length > 0 && (
                <button className="btn" disabled={!!busy} onClick={withdrawAll}><Undo2 size={15} />Withdraw all</button>
              )}
            </div>
          ) : null}
          {job && (
            <div className="stack" style={{ gap: 4 }}>
              <div className="progress"><div style={{ width: `${Math.round(job.progress * 100)}%` }} /></div>
              <span className="small muted">{job.message}</span>
            </div>
          )}
          {waiting.length === 0 && (
            <Alert kind="ok">
              Every datasheet of this request has been decided.{" "}
              <button className="linkbtn" onClick={onDone}>Back to awaiting approval</button>
            </Alert>
          )}

          {cur && (
            <Card title={<>{cur.name}{cur.variant_of && <span className="small muted" style={{ fontWeight: 400 }}> · variant of {cur.variant_of}</span>}</>}>
              {!item ? <div className="row-msg"><Loader2 className="spin" size={16} />Loading…</div>
                : cur.state !== "pending" ? (
                  <div className="small">
                    {cur.decision ? <>{DECISION_LABEL[cur.decision.state]} by <b>{cur.decision.by.name}</b> · {fmtWhen(cur.decision.at)}</> : "Not waiting for approval."}{" "}
                    <a href={`#/p/${encodeURIComponent(cur.id)}`}>Open the datasheet</a>
                  </div>
                ) : !cur.can_approve ? (
                  <div className="small muted">Waiting for an approver for {g.category || "this category"} or management.</div>
                ) : (
                  <div className="stack" style={{ gap: 12 }}>
                    <label className="check">
                      <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
                      I have reviewed {cur.name} and approve it
                    </label>
                    <div>
                      <button className="btn success" disabled={!ok || !!busy} onClick={approveOne}>
                        {busy === "approve" ? <Loader2 size={15} className="spin" /> : <Hammer size={15} />}
                        {busy === "approve" ? "Building PDF & Word…" : `Approve & build ${cur.name}`}
                      </button>
                    </div>
                    <div className="grp-sep">or request changes to {cur.name}</div>
                    <textarea className="textarea" rows={2} value={general} onChange={(e) => setGeneral(e.target.value)}
                      placeholder="General comment (optional)" />
                    {Object.keys(comments).map((k) => (
                      <div key={k} className="rv-sec">
                        <div className="rv-sec-head"><b>{sectionLabel(k)}</b>
                          <button className="iconbtn" title="Remove this comment"
                            onClick={() => setComments((c) => { const n = { ...c }; delete n[k]; return n; })}><X size={15} /></button>
                        </div>
                        <textarea className="textarea" rows={2} autoFocus value={comments[k]}
                          onChange={(e) => setComments((c) => ({ ...c, [k]: e.target.value }))}
                          placeholder={`What should change in ${sectionLabel(k)}?`} />
                      </div>
                    ))}
                    <div className="chips">
                      {REVIEW_SECTIONS.filter(([k]) => !(k in comments) && !(item.variant && k === "ordering")).map(([k, l]) => (
                        <button key={k} className="chip" onClick={() => setComments((c) => ({ ...c, [k]: "" }))}>
                          <Plus size={11} style={{ verticalAlign: -1 }} /> {l}
                        </button>
                      ))}
                    </div>
                    <div>
                      <button className="btn danger" disabled={!filled || !!busy} onClick={sendBack}
                        title={filled ? "" : "Write at least one comment first"}>
                        {busy === "changes" ? <Loader2 size={15} className="spin" /> : <MessageSquareWarning size={15} />}
                        Request changes to {cur.name}
                      </button>
                    </div>
                  </div>
                )}
            </Card>
          )}
        </div>
      </div>
      <div className="preview-col">
        {item?.record ? <Preview rec={item.record} />
          : item ? <div className="empty-state">Approved and locked: <a href={`#/p/${encodeURIComponent(item.id)}`}>open {cur?.name}</a> to see its PDF.</div>
          : <div className="empty-state"><Loader2 className="spin" /></div>}
      </div>
    </div>
  );
}
