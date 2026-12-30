// Thin client for the backend API (all routes live under /api).
//
// Where the backend is: VITE_API_URL (set in frontend/.env, read at build/dev time).
//   empty (default)  -> same address as the UI; the frontend server forwards /api to the backend (see vite.config.ts)
//   https://api.example.com -> call that backend directly (set CORS_ORIGINS on the backend to the UI's URL)
export const API_BASE = (import.meta.env.VITE_API_URL || "").replace(
  /\/+$/,
  "",
);
export const apiUrl = (path: string) => API_BASE + path;

export type Rec = Record<string, any>;
export type Status =
  | "pending"
  | "changes"
  | "approved"
  | "edited"
  | "draft"
  | "new";

/** The editor's steps; an approver can comment on each of them except Sources. */
export const SECTIONS: [string, string][] = [
  ["sources", "Sources"],
  ["header", "Header"],
  ["tiles", "Tiles & highlights"],
  ["hardware", "Hardware"],
  ["software", "Software"],
  ["management", "Management Function"],
  ["ordering", "Ordering"],
  ["physical", "Physical & use cases"],
  ["compliance", "Compliance"],
  ["footer", "Footer"],
  ["layout", "Page layout"],
  ["pages", "Additional pages"],
];
export const REVIEW_SECTIONS = SECTIONS.filter(([k]) => k !== "sources");
/** Whether an additional-pages section prints anything (a picture, or a table row switched on and filled in). */
export const sectionHasContent = (s: any) => s?.kind === "table"
  ? (s.rows || []).some((r: any) => r && r.show !== false && (String(r.key || "").trim() || String(r.value || "").trim()))
  : (s?.items || []).length > 0;
/** Whether the datasheet has additional pages. */
export const hasExtraPages = (rec?: Rec | null) => (rec?.extra_sections || []).some(sectionHasContent);
/** The sections a reviewer can check or comment on for this datasheet: a variant has no ordering section, and
 *  "Additional pages" only when it has some. */
export const reviewSections = (variant?: boolean, rec?: Rec | null) => {
  const pages = hasExtraPages(rec);
  return REVIEW_SECTIONS.filter(([k]) => !(variant && k === "ordering") && (k !== "pages" || pages));
};
export const sectionLabel = (k: string) =>
  SECTIONS.find(([s]) => s === k)?.[1] || k;

export interface Person {
  email: string;
  name: string;
}
/** One picked reviewer's answer on a two-stage request. */
export interface ReviewerAnswer {
  state: "pending" | "approved" | "changes";
  name?: string;
  at?: string;
  sections?: string[];               // approved: the sections they checked
  comment?: string;                  // approved: optional comment
  comments?: Record<string, string>; // changes: per section
  general?: string;                  // changes
  kept?: boolean;                    // sent again: this approval was kept (nothing they checked changed)
  recheck?: string[];                // their checked sections that changed (sent again, or edited during review)
  changed_by?: string;               // edited during review by this person, so they check again
}
/** A review request (backend work/reviews.json). */
export interface ReviewInfo {
  state: "pending" | "changes";
  name: string;
  category: string;
  by: Person;
  at: string;
  note: string;
  approvers: string[];
  group?: string; // sent together with other datasheets (a group request)
  flow?: 2; // two stages: every picked reviewer approves, then management (older requests: one approval)
  stage?: "review" | "management";
  reviewers?: Record<string, ReviewerAnswer>;
  edits?: Record<string, { name: string; sections: string[]; at?: string }>; // edited during review, per person
  review?: {
    by: Person;
    at: string;
    comments: Record<string, string>;
    general: string;
  };
}
export interface ApprovalItem extends ReviewInfo {
  id: string;
  cat: string;
  variant_of?: string | null; // a variant datasheet: its main product's name
  group?: string;             // sent together with others (a group request)
}
/** Several datasheets of one family sent in one request. */
export interface GroupInfo {
  family: string;
  family_name: string;
  category: string;
  by: Person;
  at: string;
  note: string;
  items: { id: string; name: string }[];
  decisions: Record<string, { state: "approved" | "changes" | "withdrawn"; by: Person; at: string }>;
  done: boolean;
}
export interface Approvals {
  to_review: ApprovalItem[];
  in_review?: ApprovalItem[]; // management: still with the reviewers
  mine: ApprovalItem[];
  groups?: Record<string, GroupInfo>;
}

export interface ProductSummary {
  id: string;
  name: string;
  cat: string;
  status: Status;
  custom: boolean;
  order: number;
  parent?: string; // set for a variant datasheet: its main product's id
  outdated?: boolean; // an approved variant whose main product changed since: needs updating
}

export interface Meta {
  icons: { tile: string[]; badge: string[]; compliance: string[] };
  logos: string[];
  presets: Record<string, { name: string; icon: string; label: string }>;
  categories: string[];
  footer_fields: Record<string, string>;
  shared_footer: Record<string, string>;
  movable: string[];
  default_side: Record<string, string>;
  section_names: Record<string, string>;
  min_density: number;
  spec_fields: Record<string, string>;
  master: {
    exists: boolean;
    name: string;
    pages: number;
    briefs: { number: number; title: string; detailed: number | null }[];
  };
  paths: Record<string, string>;
}

export interface Job {
  id: string;
  status: "running" | "done" | "error";
  progress: number;
  message: string;
  result: any;
  error: string | null;
}

/** Fired when the backend says the sign-in is missing/expired (401) or the user isn't allowed (403). */
export const AUTH_EVENT = "cs-auth-required";

async function req<T = any>(
  method: string,
  url: string,
  body?: unknown,
): Promise<T> {
  const isForm = body instanceof FormData;
  const r = await fetch(apiUrl(url), {
    method,
    credentials: API_BASE ? "include" : "same-origin", // send the session cookie to a separate backend URL too
    headers:
      body !== undefined && !isForm
        ? { "Content-Type": "application/json" }
        : undefined,
    body:
      body === undefined
        ? undefined
        : isForm
          ? (body as FormData)
          : JSON.stringify(body),
  });
  if (!r.ok) {
    if ((r.status === 401 || r.status === 403) && !url.startsWith("/api/auth/"))
      dispatchEvent(new CustomEvent(AUTH_EVENT, { detail: r.status }));
    let msg = r.statusText;
    try {
      const d = await r.json();
      msg = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail);
    } catch {
      /* not JSON */
    }
    throw new Error(msg || `Request failed (${r.status})`);
  }
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>;
}

export const api = {
  get: <T = any>(u: string) => req<T>("GET", u),
  post: <T = any>(u: string, b?: unknown) => req<T>("POST", u, b ?? {}),
  put: <T = any>(u: string, b?: unknown) => req<T>("PUT", u, b),
  del: <T = any>(u: string) => req<T>("DELETE", u),
};

export const iconUrl = (name: string, color = "#1d2333") =>
  apiUrl(
    `/api/icons/${encodeURIComponent(name)}.png?color=${encodeURIComponent(color)}&px=64`,
  );
export const fileUrl = (path: string, download = false) =>
  apiUrl(`/api/file?path=${encodeURIComponent(path)}&download=${download}`);
export const masterPageUrl = (n: number) =>
  apiUrl(`/api/master/page/${n}.png?zoom=0.6`);
export const baseName = (p: string) => (p || "").split(/[\\/]/).pop() || "";

/** Poll a background job until it finishes. */
export async function waitJob(
  job: Job,
  onProgress: (j: Job) => void,
): Promise<Job> {
  let j = job;
  while (j.status === "running") {
    onProgress(j);
    await new Promise((r) => setTimeout(r, 700));
    j = await api.get<Job>(`/api/jobs/${j.id}`);
  }
  onProgress(j);
  if (j.status === "error") throw new Error(j.error || "Failed");
  return j;
}

// What the page shows, without timestamps/status (mirrors core.sources.content_key, but density counts).
const VOLATILE = new Set([
  "updated",
  "status",
  "approved_at",
  "created",
  "conflicts",
  "_built",
]);
export function contentKey(rec: Rec | null): string {
  if (!rec) return "";
  const o: Rec = {};
  for (const k of Object.keys(rec).sort()) if (!VOLATILE.has(k)) o[k] = rec[k];
  return JSON.stringify(o);
}

/** A stored time as a Date. Times saved without an offset were made in India, so they are read as IST. */
export const toDate = (iso: string) =>
  new Date(/(Z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : `${iso}+05:30`);

const IST_PARTS = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

/** "24-12-2026 19:25:03" (24-hour): every time in the app, in India time whatever the viewer's or server's zone. */
export const fmtWhen = (iso: string) => {
  if (!iso) return "";
  const d = toDate(iso);
  if (isNaN(d.getTime())) return iso;
  const p: Record<string, string> = {};
  for (const x of IST_PARTS.formatToParts(d)) p[x.type] = x.value;
  return `${p.day}-${p.month}-${p.year} ${p.hour}:${p.minute}:${p.second}`;
};
