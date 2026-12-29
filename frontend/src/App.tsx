import { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  History,
  Inbox,
  LayoutDashboard,
  LayoutGrid,
  LogOut,
  Menu,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
} from "lucide-react";
import { api, Approvals, Meta, ProductSummary, Status } from "./api";
import { ApprovalsPage, GroupReviewScreen, ReviewScreen } from "./ApprovalsPage";
import { ProductPage } from "./ProductPage";
import { NewProductWizard } from "./NewProductWizard";
import { SettingsPage } from "./SettingsPage";
import { MasterPage } from "./MasterPage";
import { AuditPage } from "./AuditPage";
import { HistoryPage } from "./HistoryPage";
import { DashboardPage } from "./DashboardPage";
import { Alert, useUI } from "./ui";
import { useAuth, type User, type Role } from "./auth";

const ROLE_LABEL: Record<Role, string> = {
  editor: "Editor",
  reviewer: "Reviewer",
  management: "Management",
  viewer: "Viewer",
};
// the admin who is otherwise an editor shows as Admin (a reviewer or management member keeps that badge)
const asAdmin = (u: User) => !!u.admin && (u.role || "editor") === "editor";
const roleHint = (u: User) =>
  asAdmin(u)
    ? "Admin: manages the users, reviewers and the approval workflow in Settings; edits datasheets like an editor"
    : u.role === "management"
    ? "Management: can approve every product"
    : u.role === "reviewer"
      ? "Reviewer: reviews the datasheets sent to them; can also edit datasheets and send them for review"
      : "Editor: edits datasheets and sends them for approval";

type View =
  | "dashboard"
  | "products"
  | "approvals"
  | "review"
  | "review-group"
  | "master"
  | "settings"
  | "audit"
  | "history";
const FILTERS: [string, string, (s: Status) => boolean][] = [
  ["all", "All", () => true],
  ["todo", "To do", (s) => s === "new" || s === "draft" || s === "changes"],
  ["pending", "Awaiting approval", (s) => s === "pending"],
  ["edited", "Reopened", (s) => s === "edited"],
  ["approved", "Completed", (s) => s === "approved"],
];

function readHash(): { view: View; pid: string | null } {
  const h = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
  if (h === "master" || h === "settings" || h === "approvals")
    return { view: h, pid: null };
  if (h === "master/custom") return { view: "master", pid: "custom" }; // #/master/custom: Custom catalogues tab
  if (h.startsWith("review-group/")) return { view: "review-group", pid: h.slice(13) }; // #/review-group/<group id>
  if (h.startsWith("review/")) return { view: "review", pid: h.slice(7) }; // #/review/<product id>
  if (h.startsWith("history/")) return { view: "history", pid: h.slice(8) }; // #/history/<product id>
  if (h === "audit" || h.startsWith("audit/"))
    return { view: "audit", pid: h.slice(6) || null }; // #/audit/<product id>
  if (h.startsWith("p/")) return { view: "products", pid: h.slice(2) }; // #/p/<product id>
  if (h === "products") return { view: "products", pid: null };
  return { view: "dashboard", pid: null }; // #/ : the landing page
}

/** true while the window matches the media query (phones and small tablets: "(max-width: 900px)") */
function useMedia(q: string) {
  const [m, setM] = useState(() => typeof matchMedia !== "undefined" && matchMedia(q).matches);
  useEffect(() => {
    const mq = matchMedia(q);
    const f = () => setM(mq.matches);
    mq.addEventListener("change", f);
    f();
    return () => mq.removeEventListener("change", f);
  }, [q]);
  return m;
}

function MemberApp() {
  const { toast, confirm } = useUI();
  const { user, enabled: authOn, signOut } = useAuth();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [list, setList] = useState<ProductSummary[]>([]);
  const [route, setRoute] = useState(readHash());
  const [lastPid, setLastPid] = useState<string | null>(null);
  const [filter, setFilter] = useState("all");
  const [q, setQ] = useState("");
  const [wizard, setWizard] = useState(false);
  // product list folded away to a slim strip, so the editor gets the room (remembered in this browser)
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("cb-sidebar") === "collapsed";
    } catch {
      return false;
    }
  });
  // phones and small tablets: the product list slides in over the page instead (closed after picking a product)
  const narrow = useMedia("(max-width: 900px)");
  const [drawer, setDrawer] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false); // phones: the tabs open from the menu button
  const folded = narrow ? !drawer : collapsed;
  const toggleSidebar = () =>
    narrow ? setDrawer((d) => !d) : setCollapsed((c) => {
      try {
        localStorage.setItem("cb-sidebar", c ? "open" : "collapsed");
      } catch {
        /* private window */
      }
      return !c;
    });
  const [err, setErr] = useState("");
  useEffect(() => {                   // a new page or product: close the phone menu and the product list
    setMenuOpen(false);
    setDrawer(false);
  }, [route.view, route.pid]);

  const refreshList = useCallback(
    async () => setList((await api.get("/api/products")).products),
    [],
  );
  const refreshMeta = useCallback(
    async () => setMeta(await api.get<Meta>("/api/meta")),
    [],
  );
  // what waits for this person (Awaiting approval tab and its count)
  const [approvals, setApprovals] = useState<Approvals | null>(null);
  const refreshApprovals = useCallback(async () => {
    try {
      setApprovals(await api.get<Approvals>("/api/approvals"));
    } catch {
      /* the tab shows its own loading state */
    }
  }, []);
  const refreshAll = useCallback(async () => {
    await Promise.all([refreshList(), refreshApprovals()]);
  }, [refreshList, refreshApprovals]);
  useEffect(() => {
    (async () => {
      try {
        // once per visit: register datasheets already in the output folder (as the Streamlit app did per session)
        const found = (await api.post("/api/completed/scan")).found as string[];
        if (found.length)
          toast(
            `Found ${found.length} datasheet(s) already generated — marked as completed and locked.`,
          );
        await Promise.all([refreshMeta(), refreshList(), refreshApprovals()]);
      } catch (e: any) {
        setErr(e.message);
      }
    })();
  }, []); // eslint-disable-line
  useEffect(() => {
    const h = () => setRoute(readHash());
    addEventListener("hashchange", h);
    return () => removeEventListener("hashchange", h);
  }, []);

  const go = (view: View, pid?: string | null) => {
    location.hash =
      view === "dashboard"
        ? "/"
        : view === "products"
        ? pid
          ? `/p/${pid}`
          : "/products"
        : (view === "audit" || view === "review" || view === "history") && pid
          ? `/${view}/${pid}`
          : `/${view}`;
  };
  const pid =
    route.view === "products"
      ? route.pid && list.some((p) => p.id === route.pid)
        ? route.pid
        : lastPid && list.some((p) => p.id === lastPid)
          ? lastPid
          : list[0]?.id
      : null;
  useEffect(() => {
    if (pid) setLastPid(pid);
  }, [pid]);

  const counts = useMemo(
    () =>
      Object.fromEntries(
        FILTERS.map(([k, , f]) => [k, list.filter((p) => f(p.status)).length]),
      ),
    [list],
  );
  // variant datasheets are listed under their main product, folded away unless opened (remembered)
  const [expanded, setExpanded] = useState<Set<string>>(() => {
    try {
      return new Set(JSON.parse(localStorage.getItem("cb-expanded") || "[]"));
    } catch {
      return new Set();
    }
  });
  const toggleExpanded = (id: string) =>
    setExpanded((s) => {
      const n = new Set(s);
      n.has(id) ? n.delete(id) : n.add(id);
      try {
        localStorage.setItem("cb-expanded", JSON.stringify([...n]));
      } catch {
        /* private window */
      }
      return n;
    });
  const mains = useMemo(() => list.filter((p) => !p.parent), [list]);
  const kids = useMemo(() => {
    const k: Record<string, ProductSummary[]> = {};
    for (const p of list) if (p.parent) (k[p.parent] ||= []).push(p);
    return k;
  }, [list]);
  // the open product always stays listed, whatever the filter; filtering shows matching variants too
  const tree = useMemo(() => {
    const f = FILTERS.find(([k]) => k === filter)![2];
    const s = q.trim().toLowerCase();
    const searching = filter !== "all" || !!s;
    const hit = (p: ProductSummary) =>
      f(p.status) &&
      (!s ||
        p.name.toLowerCase().includes(s) ||
        p.cat.toLowerCase().includes(s) ||
        p.id.includes(s));
    const openParent = list.find((p) => p.id === pid)?.parent;
    const out: { p: ProductSummary; subs: ProductSummary[] }[] = [];
    for (const m of mains) {
      const all = kids[m.id] || [];
      const showKids = expanded.has(m.id) || searching || openParent === m.id;
      const subs = showKids
        ? all.filter((k) => k.id === pid || hit(k) || (!searching && showKids))
        : [];
      if (m.id === pid || hit(m) || subs.length || openParent === m.id)
        out.push({ p: m, subs });
    }
    return out;
  }, [list, mains, kids, filter, q, pid, expanded]);
  const groups = useMemo(() => {
    const g: [string, { p: ProductSummary; subs: ProductSummary[] }[]][] = [];
    for (const n of tree) {
      const c = n.p.custom ? "New products" : n.p.cat || "Other";
      const e = g.find(([k]) => k === c);
      e ? e[1].push(n) : g.push([c, [n]]);
    }
    return g.sort(
      (a, b) =>
        Number(b[0] === "New products") - Number(a[0] === "New products"),
    ); // new ones on top
  }, [tree]);
  useEffect(() => {
    document.querySelector(".pitem.on")?.scrollIntoView({ block: "nearest" });
  }, [pid, groups]);
  const ordered = groups.flatMap(([, ns]) => ns.flatMap((n) => [n.p, ...n.subs]));
  const i = ordered.findIndex((p) => p.id === pid);
  const names = useMemo(
    () => Object.fromEntries(list.map((p) => [p.id, p.name])),
    [list],
  );
  const done = mains.filter((p) => p.status === "approved").length;
  // needs this person's action: products to approve, and their own products sent back with changes
  const todoApprovals = approvals
    ? approvals.to_review.length +
      approvals.mine.filter((m) => m.state === "changes").length
    : 0;

  if (err)
    return (
      <div className="empty-state">
        <Alert kind="err">
          Can't reach the backend: {err}. Start it first (in backend/:{" "}
          <code>uvicorn api.main:app --port 8000</code>), then reload this page.
        </Alert>
      </div>
    );
  if (!meta)
    return (
      <div className="empty-state">
        <Loader2 className="spin" />
        Loading Datasheet Builder…
      </div>
    );

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <img
            src="/invendis-logo.png"
            alt="Invendis"
            width={104}
            height={34}
          />
          <span className="app-name">
            Datasheet
            <br />
            Builder
          </span>
        </div>
        <button className="iconbtn menu-btn" onClick={() => setMenuOpen((o) => !o)} aria-expanded={menuOpen}
          aria-label="Menu" title="Menu">
          <Menu size={20} />
        </button>
        {menuOpen && <div className="menu-backdrop" onClick={() => setMenuOpen(false)} />}
        <nav className={`nav${menuOpen ? " open" : ""}`}>
          <button
            className={route.view === "dashboard" ? "on" : ""}
            onClick={() => go("dashboard")}
            title="All approved datasheets and the Master Catalogue"
          >
            <LayoutDashboard size={16} />
            <span className="nav-label">Dashboard</span>
          </button>
          <button
            className={route.view === "products" ? "on" : ""}
            onClick={() => go("products", pid)}
            title="Products"
          >
            <LayoutGrid size={16} />
            <span className="nav-label">Products</span>
          </button>
          <button
            className={
              route.view === "approvals" || route.view === "review" || route.view === "review-group" ? "on" : ""
            }
            onClick={() => go("approvals")}
            title="Products waiting for your approval, and the ones you sent"
          >
            <Inbox size={16} />
            <span className="nav-label">Awaiting approval</span>
            {todoApprovals > 0 && (
              <span className="nav-count">{todoApprovals}</span>
            )}
          </button>
          <button
            className={route.view === "master" ? "on" : ""}
            onClick={() => go("master")}
            title="Catalogues: the Master Catalogue and custom catalogues"
          >
            <BookOpen size={16} />
            <span className="nav-label">Catalogues</span>
          </button>
          <button
            className={route.view === "settings" ? "on" : ""}
            onClick={() => go("settings")}
            title="Settings"
          >
            <Settings size={16} />
            <span className="nav-label">Settings</span>
          </button>
          <button
            className={route.view === "audit" || route.view === "history" ? "on" : ""}
            onClick={() => go("audit")}
            title="Audit log"
          >
            <History size={16} />
            <span className="nav-label">Audit log</span>
          </button>
          {authOn && (
            <button className="nav-signout" onClick={async () => {
              if (await confirm({ title: "Sign out of Datasheet Builder?", body: "Your drafts are saved automatically.", ok: "Sign out" }))
                await signOut();
            }}>
              <LogOut size={16} />
              <span className="nav-label">Sign out ({user.email})</span>
            </button>
          )}
        </nav>
        <div className="spacer" />
        <button
          className="btn primary new-product"
          onClick={() => setWizard(true)}
          title="New product"
        >
          <Plus size={16} />
          <span className="nav-label">New product</span>
        </button>
        {authOn && <ActAs user={user} />}
        {authOn && (
          <div className="user-box" title={`${user.name} · ${user.email}`}>
            <span className="avatar">
              {(user.name || user.email)
                .split(/\s+/)
                .map((w) => w[0])
                .slice(0, 2)
                .join("")
                .toUpperCase()}
            </span>
            <span className="who">
              <span className="user-name">{user.name}</span>
              <span className="user-mail">{user.email}</span>
              <span
                className={`role-badge ${asAdmin(user) ? "admin" : user.role || "editor"}`}
                title={roleHint(user)}
              >
                {asAdmin(user) ? "Admin" : ROLE_LABEL[user.role || "editor"]}
              </span>
            </span>
            <button
              className="signout"
              onClick={async () => {
                if (
                  await confirm({
                    title: "Sign out of Datasheet Builder?",
                    body: "Your drafts are saved automatically.",
                    ok: "Sign out",
                  })
                )
                  await signOut();
              }}
            >
              Sign out
            </button>
          </div>
        )}
      </header>

      <div
        className={`body ${route.view === "products" ? (folded ? "collapsed" : narrow ? "collapsed drawer-open" : "") : "full"}`}
      >
        {route.view === "products" && narrow && drawer && <div className="drawer-backdrop" onClick={() => setDrawer(false)} />}
        {route.view === "products" && (folded || narrow) && (
          <aside className="sidebar-rail">
            <button
              className="iconbtn"
              onClick={toggleSidebar}
              title="Show the product list"
            >
              <PanelLeftOpen size={18} />
            </button>
            {pid && (
              <span
                className={`dot ${list.find((p) => p.id === pid)?.status}`}
                title={names[pid]}
              />
            )}
            <span className="rail-label">{pid ? names[pid] : "Products"}</span>
          </aside>
        )}
        {route.view === "products" && !folded && (
          <aside className="sidebar">
            <div className="sidebar-head">
              <div className="sidebar-top">
                <span className="pgroup" style={{ padding: 0 }}>
                  Products
                </span>
                <button
                  className="iconbtn"
                  onClick={toggleSidebar}
                  title="Hide the product list (more room for the editor)"
                >
                  <PanelLeftClose size={18} />
                </button>
              </div>
              <div className="progress-label">
                <span>
                  <b>{done}</b> / {mains.length} completed
                </span>
                <span>
                  {mains.length ? Math.round((done / mains.length) * 100) : 0}%
                </span>
              </div>
              <div className="progress">
                <div
                  style={{
                    width: `${mains.length ? (done / mains.length) * 100 : 0}%`,
                  }}
                />
              </div>
              <div className="search">
                <Search size={15} />
                <input
                  placeholder="Search products…"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </div>
              <div className="chips">
                {FILTERS.map(([k, l]) => (
                  <button
                    key={k}
                    className={`chip ${filter === k ? "on" : ""}`}
                    onClick={() => setFilter(k)}
                  >
                    {l}
                    <b>{counts[k]}</b>
                  </button>
                ))}
              </div>
            </div>
            <div className="plist">
              {groups.map(([c, ns]) => (
                <div key={c}>
                  <div className="pgroup">{c}</div>
                  {ns.map(({ p, subs }) => {
                    const n = (kids[p.id] || []).length;
                    const open = subs.length > 0;
                    return (
                      <div key={p.id}>
                        <button
                          className={`pitem ${p.id === pid ? "on" : ""}`}
                          onClick={() => go("products", p.id)}
                          title={`${p.name} · ${p.cat}`}
                        >
                          <span className={`dot ${p.status}`} />
                          <span className="nm">{p.name}</span>
                          {p.custom && <span className="tag">NEW</span>}
                          {n > 0 && (
                            <span
                              role="button"
                              tabIndex={0}
                              className={`vtoggle ${open ? "open" : ""}`}
                              title={`${open ? "Hide" : "Show"} ${n} variant datasheet${n === 1 ? "" : "s"}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                toggleExpanded(p.id);
                              }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ") {
                                  e.preventDefault();
                                  e.stopPropagation();
                                  toggleExpanded(p.id);
                                }
                              }}
                            >
                              {n}
                              <ChevronDown size={13} />
                            </span>
                          )}
                        </button>
                        {subs.map((v) => (
                          <button
                            key={v.id}
                            className={`pitem sub ${v.id === pid ? "on" : ""}`}
                            onClick={() => go("products", v.id)}
                            title={`${v.name}: variant of ${p.name}`}
                          >
                            <span className={`dot ${v.status}`} />
                            <span className="nm">{v.name}</span>
                            {v.outdated && (
                              <span className="tag warn" title={`${p.name} changed since this was approved: needs updating`}>update</span>
                            )}
                          </button>
                        ))}
                      </div>
                    );
                  })}
                </div>
              ))}
              {ordered.length <= 1 && (
                <div className="small muted" style={{ padding: 12 }}>
                  Nothing else matches.
                </div>
              )}
            </div>
            <div className="legend">
              <span>
                <i className="dot pending" />
                awaiting approval
              </span>
              <span>
                <i className="dot changes" />
                changes requested
              </span>
              <span>
                <i className="dot approved" />
                completed (locked)
              </span>
              <span>
                <i className="dot edited" />
                reopened
              </span>
              <span>
                <i className="dot draft" />
                draft
              </span>
              <span>
                <i className="dot new" />
                not started
              </span>
            </div>
          </aside>
        )}
        <main className="main">
          {route.view === "products" &&
            (pid ? (
              <ProductPage
                key={pid}
                pid={pid}
                meta={meta}
                names={names}
                nav={{ prev: ordered[i - 1]?.id, next: ordered[i + 1]?.id }}
                onStatus={refreshAll}
                goTo={(id) => go("products", id)}
                refreshMeta={refreshMeta}
                onDeleted={async () => {
                  await refreshList();
                  go("products", null);
                }}
              />
            ) : (
              <div className="empty-state">
                No products found. Add product JSONs to the json folder, or
                create a new product.
              </div>
            ))}
          {route.view === "approvals" && (
            <ApprovalsPage
              data={approvals}
              refresh={refreshApprovals}
              review={(id) => go("review", id)}
              openProduct={(id) => go("products", id)}
            />
          )}
          {route.view === "review-group" && route.pid && (
            <GroupReviewScreen key={route.pid} gid={route.pid} onBack={() => go("approvals")}
              onDone={async () => { await refreshAll(); go("approvals"); }} />
          )}
          {route.view === "review" && route.pid && (
            <ReviewScreen
              key={route.pid}
              pid={route.pid}
              name={names[route.pid] || route.pid}
              onBack={() => go("approvals")}
              onDone={async () => {
                await refreshAll();
                go("approvals");
              }}
              openProduct={(id) => go("products", id)}
            />
          )}
          {route.view === "master" && <MasterPage tab={route.pid === "custom" ? "custom" : "master"} />}
          {route.view === "settings" && (
            <SettingsPage
              meta={meta}
              refreshMeta={refreshMeta}
              onStatus={refreshList}
            />
          )}
          {route.view === "dashboard" && <DashboardPage member openProduct={(id) => go("products", id)} />}
          {route.view === "history" && route.pid && (
            <HistoryPage key={route.pid} pid={route.pid} onBack={() => history.back()}
              openProduct={(id) => go("products", id)} />
          )}
          {route.view === "audit" && (
            <AuditPage
              product={route.pid}
              names={names}
              onProduct={(id) => go("audit", id)}
              openProduct={(id) => go("products", id)}
            />
          )}
        </main>
      </div>

      {wizard && (
        <NewProductWizard
          meta={meta}
          products={list}
          onClose={() => setWizard(false)}
          onCreated={async (id) => {
            setWizard(false);
            await refreshList();
            setFilter("all");
            go("products", id);
          }}
        />
      )}
    </div>
  );
}

/** Local testing (backend DEV_ACT_AS=1): act as another listed person. Hidden when the backend says 404. */
function ActAs({ user }: { user: User }) {
  const [people, setPeople] = useState<string[] | null>(null);
  useEffect(() => {
    api
      .get<{ people: string[] }>("/api/auth/act-as")
      .then((d) => setPeople(d.people))
      .catch(() => setPeople(null));
  }, []);
  if (!people) return null;
  const pick = async (email: string) => {
    await api.post("/api/auth/act-as", { email });
    location.reload();
  };
  return (
    <select
      className={`act-as ${user.real_email ? "on" : ""}`}
      value={user.real_email ? user.email : ""}
      onChange={(e) => pick(e.target.value)}
      title="Local testing only: see the app as another person"
    >
      <option value="">Act as: myself</option>
      {people.map((p) => (
        <option key={p} value={p}>
          Act as: {p}
        </option>
      ))}
    </select>
  );
}

/** Viewers (any @invendis.com account not added in Settings) get the Dashboard only. */
function ViewerApp() {
  const { user, signOut } = useAuth();
  const { confirm } = useUI();
  return (
    <div className="shell viewer-shell">
      <header className="topbar">
        <div className="brand">
          <img src="/invendis-logo.png" alt="Invendis" width={104} height={34} />
          <span className="app-name">
            Datasheet
            <br />
            Builder
          </span>
        </div>
        <nav className="nav">
          <button className="on" title="All approved datasheets and the Master Catalogue">
            <LayoutDashboard size={16} />
            <span className="nav-label">Dashboard</span>
          </button>
        </nav>
        <div className="spacer" />
        <div className="user-box" title={`${user.name} · ${user.email}`}>
          <span className="avatar">
            {(user.name || user.email).split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase()}
          </span>
          <span className="who">
            <span className="user-name">{user.name}</span>
            <span className="user-mail">{user.email}</span>
            <span className="role-badge viewer" title="You can view and download approved datasheets and the Master Catalogue">Viewer</span>
          </span>
          <button className="signout" onClick={async () => {
            if (await confirm({ title: "Sign out of Datasheet Builder?", body: "", ok: "Sign out" })) await signOut();
          }}>Sign out</button>
        </div>
      </header>
      <div className="body full">
        <main className="main">
          <DashboardPage member={false} />
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const { user } = useAuth();
  return user.role === "viewer" ? <ViewerApp /> : <MemberApp />;
}
