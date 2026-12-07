/** Typed API client + SSE hook. */

export type Health = {
  ok: boolean;
  time: string;
  llm: { configured: boolean; model: string; base_url: string };
  browser: { cdp_url: string; connected: boolean };
  guardrails: {
    allowed_now: boolean;
    reason: string;
    sent_today: number;
    daily_cap: number;
    dry_run: boolean;
    kill_switch: boolean;
    next_delay_seconds: number;
  };
  run: { active: boolean; run_id: number | null };
};

export type RunStep = {
  id: number;
  run_id: number;
  lead_id: number | null;
  username: string;
  step: string;
  status: string;
  detail: string;
  screenshot: string;
  created_at: string;
};

export type Message = {
  id: number;
  run_id: number;
  lead_id: number;
  username: string;
  segment: string;
  body: string;
  sent: number;
  sent_at: string | null;
  created_at: string;
};

export type Run = {
  id: number;
  city: string;
  run_hashtags: string;
  dry_run: number;
  targets: number;
  status: string;
  sent_count: number;
  skipped_count: number;
  failed_count: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  /** Set while the run is pausing between leads for human pacing. */
  pacing_until: string | null;
  /** Duration of the current pacing pause, in seconds. */
  pacing_secs: number | null;
  created_at: string;
  steps?: RunStep[];
  messages?: Message[];
};

export type Lead = {
  id: number;
  username: string;
  full_name: string | null;
  profile_url: string | null;
  city: string | null;
  source_hashtag: string | null;
  bio: string | null;
  followers: number | null;
  posts: number | null;
  icp_segment: string | null;
  qualification: string | null;
  qualification_reason: string | null;
  status: string;
  last_contacted_at: string | null;
  first_seen_at: string;
  // automotive fields + checklist evidence
  business_name: string | null;
  business_category: string | null;
  website_link: string | null;
  last_post_at: string | null;
  has_story: number | null;
  replies_comments: number | null;
  lead_score: number | null;
  lead_priority: string | null;
  checklist_json: string | null;
  outreach_status: string | null;
  reply_status: string | null;
};

export type LeadStats = {
  total: number;
  by_status: Record<string, number>;
  by_segment: Record<string, number>;
  by_priority?: Record<string, number>;
};

export type Template = {
  id: number;
  segment: string;
  name: string;
  body: string;
  weight: number;
  updated_at: string;
};

export type IcpProduct = {
  name: string;
  one_liner: string;
  offer: string;
  proof: string;
  cta: string;
  tone: string;
  forbidden: string[];
};

export type Icp = {
  product: IcpProduct;
  icps: {
    segment: string;
    label: string;
    weight?: number;
    must_have: string[];
    nice_to_have: string[];
    disqualifiers: string[];
  }[];
  search_hints: {
    hashtag_patterns: string[];
    min_followers: number;
    max_followers: number;
    location_hint: string;
  };
};

export type ActivityEvent = {
  id: number;
  run_id: number | null;
  level: string;
  kind: string;
  message: string;
  data: unknown;
  created_at: string;
};

export type LiveEvent = {
  ts: string;
  kind: string;
  message?: string;
  level?: string;
  data?: Record<string, unknown>;
  run_id?: number;
  step?: string;
  status?: string;
  username?: string;
  detail?: string;
  screenshot?: string;
};

export type CookieRow = {
  name: string;
  domain: string;
  path: string;
  preview: string;
  httpOnly: boolean;
  secure: boolean;
  sameSite: string;
  expired: boolean;
  expires: string | null;
};

export type CookieStatus = {
  present: boolean;
  count: number;
  saved_at?: string;
  source?: string;
  names?: string[];
  has_session?: boolean;
  missing_recommended?: string[];
  cookies: CookieRow[];
  error?: string;
};

export type CookieValidation = {
  ok: boolean;
  count: number;
  names: string[];
  missing_recommended: string[];
  expired: string[];
  expires_at: string | null;
  warnings: string[];
  cookies: CookieRow[];
};

export type CookieVerify = {
  checked: boolean;
  logged_in?: boolean;
  handle?: string | null;
  applied?: number;
  screenshot?: string;
  error?: string;
};

const BASE = "";

/** Broadcast when the server rejects the session, so the UI can show login. */
export const UNAUTHORIZED_EVENT = "outreach:unauthorized";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    ...init,
  });
  if (res.status === 401) {
    // The session expired or was revoked on the server. Tell the auth layer so
    // the dashboard is replaced by the login screen instead of a wall of errors.
    window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : String(detail));
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  activity: (limit = 60) =>
    request<{ events: ActivityEvent[] }>(`/api/activity?limit=${limit}`),

  settings: () =>
    request<{
      env: Record<string, unknown>;
      stored: Record<string, unknown>;
      overridable: string[];
      config: Record<string, string>;
    }>("/api/settings"),
  patchSettings: (values: Record<string, unknown>) =>
    request<{ applied: Record<string, unknown>; env: Record<string, unknown> }>(
      "/api/settings",
      { method: "PUT", body: JSON.stringify({ values }) },
    ),

  icp: () => request<Icp>("/api/icp"),
  saveIcp: (data: Icp) =>
    request<Icp>("/api/icp", { method: "PUT", body: JSON.stringify({ data }) }),

  templates: (segment?: string) =>
    request<{ templates: Template[] }>(
      `/api/templates${segment ? `?segment=${encodeURIComponent(segment)}` : ""}`,
    ),
  saveTemplate: (t: { segment: string; name: string; body: string; weight: number }) =>
    request<{ id: number }>("/api/templates", { method: "POST", body: JSON.stringify(t) }),
  deleteTemplate: (id: number) =>
    request<{ ok: boolean }>(`/api/templates/${id}`, { method: "DELETE" }),
  seedTemplates: () =>
    request<{ seeded: number; total: number }>("/api/templates/seed", { method: "POST" }),
  previewTemplate: (body: string, city: string) =>
    request<{ rendered: string; issues: string[] }>("/api/templates/preview", {
      method: "POST",
      body: JSON.stringify({ body, city }),
    }),

  leads: (params: {
    status?: string;
    segment?: string;
    search?: string;
    priority?: string;
  } = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => v && q.set(k, v));
    return request<{ leads: Lead[]; stats: LeadStats }>(`/api/leads?${q.toString()}`);
  },
  patchLead: (id: number, status: string) =>
    request<{ ok: boolean }>(`/api/leads/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  setLeadFunnel: (id: number, status: string) =>
    request<{ ok: boolean; lead: Lead }>(`/api/leads/${id}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }),
  monitorReplies: () =>
    request<{ checked: number; flagged: { id: number; username: string }[]; errors: string[] }>(
      `/api/leads/monitor`,
      { method: "POST" },
    ),
  monitorRunReplies: (runId: number) =>
    request<{ checked: number; flagged: { id: number; username: string }[]; errors: string[] }>(
      `/api/runs/${runId}/monitor`,
      { method: "POST" },
    ),
  messages: () => request<{ messages: Message[] }>("/api/messages?limit=100"),

  runs: () =>
    request<{ runs: Run[]; active: boolean; active_id: number | null }>("/api/runs"),
  run: (id: number) => request<Run>(`/api/runs/${id}`),
  startRun: (payload: {
    city: string;
    targets?: number;
    dry_run?: boolean;
    simulate?: boolean;
    checks?: string[];
    min_delay_minutes?: number;
    max_delay_minutes?: number;
  }) => request<{ run_id: number }>("/api/runs", { method: "POST", body: JSON.stringify(payload) }),
  abortRun: (id: number) =>
    request<{ aborted: boolean }>(`/api/runs/${id}/abort`, { method: "POST" }),
  pauseRun: (id: number) => request<{ paused: boolean }>(`/api/runs/${id}/pause`, { method: "POST" }),
  resumeRun: (id: number) =>
    request<{ resumed: boolean }>(`/api/runs/${id}/resume`, { method: "POST" }),

  loginState: () =>
    request<{
      ok: boolean;
      logged_in: boolean;
      handle?: string | null;
      error?: string;
      screenshot?: string;
      cookies_applied?: number;
    }>("/api/system/login"),

  launchBrowser: () =>
    request<{
      ok: boolean;
      state: "attached" | "launched" | "missing" | "timeout" | "error";
      port: number;
      message: string;
      cdp_url?: string;
    }>("/api/system/browser/launch", { method: "POST" }),
  resetSelectors: () =>
    request<{ ok: boolean }>("/api/system/reset-selectors", { method: "POST" }),

  cookies: () => request<CookieStatus>("/api/system/cookies"),
  validateCookies: (raw: string) =>
    request<CookieValidation>("/api/system/cookies/validate", {
      method: "POST",
      body: JSON.stringify({ raw }),
    }),
  importCookies: (raw: string) =>
    request<CookieValidation & { verified: CookieVerify; status: CookieStatus }>(
      "/api/system/cookies",
      { method: "POST", body: JSON.stringify({ raw }) },
    ),
  deleteCookies: () =>
    request<{ deleted: boolean }>("/api/system/cookies", { method: "DELETE" }),
};

/** Subscribe to the SSE firehose. Returns an unsubscribe function. */
export function subscribeEvents(
  onEvent: (e: LiveEvent) => void,
  runId?: number,
): () => void {
  const path = runId ? `/api/runs/${runId}/events` : "/api/events";
  const es = new EventSource(path);
  es.onmessage = (ev) => {
    try {
      onEvent(JSON.parse(ev.data) as LiveEvent);
    } catch {
      /* comment/ping */
    }
  };
  es.onerror = () => {
    /* browser auto-reconnects */
  };
  return () => es.close();
}

export function artifactUrl(path: string): string {
  if (!path) return "";
  const norm = path.replace(/\\/g, "/");
  const idx = norm.indexOf("/artifacts/");
  if (idx >= 0) return norm.slice(idx);
  const dataIdx = norm.indexOf("/data/artifacts/");
  if (dataIdx >= 0) return norm.slice(dataIdx + 5);
  return path;
}

export const fmt = {
  time: (iso: string | null) =>
    iso
      ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
      : "—",
  dateTime: (iso: string | null) =>
    iso ? new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "—",
  ago: (iso: string | null) => {
    if (!iso) return "—";
    const s = (Date.now() - new Date(iso).getTime()) / 1000;
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  },
  num: (n: number | null | undefined) =>
    n == null ? "—" : n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(n),
  minutes: (sec: number) => `${Math.round(sec / 60)}m`,
};
