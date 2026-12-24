// "Awaiting approval" tab: what waits for the signed-in person (approvers: their categories; management: all)
// and what they sent themselves. "Review" opens one product on its own: the finished datasheet with
// Approve & build, or Request changes with comments per section. The approval email links to #/approvals.
import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronLeft,
  Hammer,
  Hourglass,
  Loader2,
  MessageSquareWarning,
  Plus,
  X,
} from "lucide-react";
import {
  api,
  ApprovalItem,
  Approvals,
  fmtWhen,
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
                    {data.to_review.map((it) => (
                      <Row
                        key={it.id}
                        it={it}
                        action={
                          <button
                            className="btn primary"
                            onClick={() => review(it.id)}
                          >
                            Review
                          </button>
                        }
                      />
                    ))}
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
                  {data.mine.map((it) => (
                    <Row
                      key={it.id}
                      it={it}
                      mine
                      action={
                        <button
                          className={`btn ${it.state === "changes" ? "primary" : ""}`}
                          onClick={() => openProduct(it.id)}
                        >
                          {it.state === "changes" ? "Make the changes" : "Open"}
                        </button>
                      }
                    />
                  ))}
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
                  {REVIEW_SECTIONS.filter(([k]) => !(k in comments)).map(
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
