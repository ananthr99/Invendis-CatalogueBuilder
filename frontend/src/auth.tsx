// Microsoft (Entra ID / Azure AD) sign-in.
//
// The backend owns the settings (GET /api/auth/config gives tenant + client id), so the frontend needs no Azure
// configuration of its own. Flow: Microsoft sign-in page (redirect) -> ID token -> POST /api/auth/login -> the
// backend checks the email allow-list and sets a session cookie -> the app loads.
import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  createStandardPublicClientApplication,
  IPublicClientApplication,
} from "@azure/msal-browser";
import { Loader2, LogIn } from "lucide-react";
import { apiUrl, API_BASE, AUTH_EVENT } from "./api";
import { Alert } from "./ui";

export type Role = "editor" | "reviewer" | "management" | "viewer"; // viewer: Dashboard only
export interface User {
  email: string;
  name: string;
  role?: Role;
  reviewer?: boolean; // ticked as a reviewer (also true for a management member who is ticked)
  admin?: boolean; // ADMIN_EMAILS on the server: may edit the users and approvers in Settings
  real_email?: string; // set while using the local "Act as" switch
}

interface AuthCtx {
  user: User;
  enabled: boolean;
  signOut: () => Promise<void>;
}
const Ctx = createContext<AuthCtx | null>(null);
export const useAuth = () => useContext(Ctx)!;

type State =
  | { kind: "loading" }
  | { kind: "in"; user: User }
  | { kind: "out"; note?: string }
  | { kind: "denied"; message: string }
  | { kind: "error"; message: string };

const SCOPES = ["openid", "profile", "email"];

// The Microsoft sign-in page returns to the site's root, which drops the "#/..." part of the address
// (e.g. the approval email's link to #/approvals). Remember it before leaving and put it back on return.
const RETURN_KEY = "cb-return-to";
function rememberPlace() {
  try {
    if (location.hash && location.hash !== "#/")
      sessionStorage.setItem(RETURN_KEY, location.hash);
  } catch {
    /* private window */
  }
}
function restorePlace() {
  try {
    const h = sessionStorage.getItem(RETURN_KEY);
    sessionStorage.removeItem(RETURN_KEY);
    if (h?.startsWith("#/"))
      history.replaceState(null, "", location.pathname + location.search + h);
  } catch {
    /* private window */
  }
}

async function call(method: string, path: string, body?: unknown) {
  const r = await fetch(apiUrl(path), {
    method,
    credentials: API_BASE ? "include" : "same-origin",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data: any = null;
  try {
    data = await r.json();
  } catch {
    /* empty */
  }
  return {
    status: r.status,
    ok: r.ok,
    data,
    detail: typeof data?.detail === "string" ? data.detail : r.statusText,
  };
}

// One MSAL instance + one redirect handling per page load (StrictMode runs effects twice).
let msal: IPublicClientApplication | null = null;
let started: Promise<State> | null = null;

async function start(): Promise<{ state: State; enabled: boolean }> {
  let cfg;
  try {
    cfg = await call("GET", "/api/auth/config");
  } catch (e: any) {
    return {
      enabled: true,
      state: {
        kind: "error",
        message: `Can't reach the backend: ${e.message}. Start it first (in backend/: uvicorn api.main:app --port 8000), then reload this page.`,
      },
    };
  }
  if (!cfg.ok)
    return {
      enabled: true,
      state: { kind: "error", message: `Backend error: ${cfg.detail}` },
    };
  const { enabled, configured, tenant_id, client_id } = cfg.data;
  if (!enabled)
    return {
      enabled: false,
      state: { kind: "in", user: { email: "", name: "Sign-in disabled" } },
    };
  if (!configured)
    return {
      enabled,
      state: {
        kind: "error",
        message:
          "Microsoft sign-in isn't set up on the server yet: set AZURE_TENANT_ID and AZURE_CLIENT_ID in backend/.env and restart the backend.",
      },
    };

  const pca = await createStandardPublicClientApplication({
    auth: {
      clientId: client_id,
      authority: `https://login.microsoftonline.com/${tenant_id}`,
      redirectUri: location.origin + "/",
    },
    cache: { cacheLocation: "sessionStorage" },
  });
  msal = pca;
  let result = null;
  try {
    result = await pca.handleRedirectPromise();
  } catch (e: any) {
    return {
      enabled,
      state: {
        kind: "out",
        note: `Microsoft sign-in failed: ${e.errorMessage || e.message}`,
      },
    };
  }
  if (result?.idToken) {
    // just came back from the Microsoft sign-in page
    const r = await call("POST", "/api/auth/login", {
      id_token: result.idToken,
    });
    if (r.ok) {
      restorePlace();
      return { enabled, state: { kind: "in", user: r.data.user } };
    }
    return {
      enabled,
      state:
        r.status === 403
          ? { kind: "denied", message: r.detail }
          : { kind: "out", note: r.detail },
    };
  }
  const me = await call("GET", "/api/auth/me"); // already have a session cookie?
  if (me.ok) return { enabled, state: { kind: "in", user: me.data.user } };
  if (me.status === 403)
    return { enabled, state: { kind: "denied", message: me.detail } };
  return { enabled, state: { kind: "out" } };
}

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ kind: "loading" });
  const [enabled, setEnabled] = useState(true);
  const [busy, setBusy] = useState(false);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    started ??= start().then(({ state, enabled }) => {
      setEnabled(enabled);
      return state;
    });
    started.then(setState);
  }, []);

  // any API call that comes back 401/403 (sign-in expired, removed from the list) sends the user back here
  useEffect(() => {
    const h = (e: Event) => {
      if (stateRef.current.kind !== "in") return;
      const status = (e as CustomEvent).detail;
      setState(
        status === 403
          ? {
              kind: "denied",
              message:
                "You are no longer on the list of people allowed to use Datasheet Builder.",
            }
          : {
              kind: "out",
              note: "Your sign-in has expired. Please sign in again.",
            },
      );
    };
    addEventListener(AUTH_EVENT, h);
    return () => removeEventListener(AUTH_EVENT, h);
  }, []);

  const signIn = async (pickAccount = false) => {
    if (!msal) return;
    setBusy(true);
    try {
      if (pickAccount) await msal.clearCache();
      rememberPlace();
      await msal.loginRedirect({ scopes: SCOPES, prompt: "select_account" }); // leaves the page
    } catch (e: any) {
      setBusy(false);
      setState({ kind: "out", note: e.errorMessage || e.message });
    }
  };

  const signOut = useCallback(async () => {
    await call("POST", "/api/auth/logout");
    try {
      await msal?.clearCache();
    } catch {
      /* ignore */
    }
    setState({ kind: "out", note: "You have signed out." });
  }, []);

  if (state.kind === "in")
    return (
      <Ctx.Provider value={{ user: state.user, enabled, signOut }}>
        {children}
      </Ctx.Provider>
    );

  return (
    <div className="login-page">
      <section className="login-brand">
        <img
          src="/invendis-logo.png"
          alt="Invendis: Invent, Discover."
          width={154}
          height={50}
        />
        <div>
          <span className="redline" aria-hidden />
          <div className="kicker">Datasheet Builder</div>
          <h1>
            Product datasheets, <span>built the same way every time.</span>
          </h1>
        </div>
      </section>
      <section className="login-side">
        <div className="login-form">
          {state.kind === "loading" && (
            <div className="row-msg">
              <Loader2 className="spin" size={18} />
              Checking your sign-in…
            </div>
          )}
          {state.kind === "error" && (
            <>
              <h2>Can't start</h2>
              <Alert kind="err">{state.message}</Alert>
            </>
          )}
          {state.kind === "out" && (
            <>
              <div>
                <h2>Welcome</h2>
                <p className="lead">
                  Sign in with your Invendis Microsoft work account.
                </p>
              </div>
              {state.note && (
                <Alert
                  kind={state.note.startsWith("You have") ? "info" : "warn"}
                >
                  {state.note}
                </Alert>
              )}
              <button
                className="ms-btn"
                disabled={busy}
                onClick={() => signIn()}
              >
                {busy ? <Loader2 className="spin" size={18} /> : <MsLogo />}Sign
                in with Microsoft
              </button>
              <p className="login-foot">
                Only people on the Datasheet Builder editors list can sign in.
                <br />
                Need access? Ask the administrator.
              </p>
            </>
          )}
          {state.kind === "denied" && (
            <>
              <div>
                <h2>Access denied</h2>
                <p className="lead">
                  You signed in with Microsoft, but this account can't use
                  Datasheet Builder.
                </p>
              </div>
              <Alert kind="err">{state.message}</Alert>
              <button
                className="ms-btn"
                disabled={busy}
                onClick={() => signIn(true)}
              >
                <LogIn size={18} />
                Sign in with a different account
              </button>
              <p className="login-foot">
                If you need access, ask the administrator to add your
                @invendis.com email to the editors list.
              </p>
            </>
          )}
        </div>
      </section>
    </div>
  );
}

function MsLogo() {
  return (
    <svg width="20" height="20" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#f25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
      <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
      <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
    </svg>
  );
}
