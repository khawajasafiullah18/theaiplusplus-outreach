import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useHealth } from "../App";
import { api, type Icp, type Template } from "../lib/api";
import {
  Badge,
  cn,
  Dot,
  Field,
  Icons,
  Panel,
  PanelHead,
  Spinner,
  Toggle,
} from "../ui";

const SUGGESTIONS = [
  "Austin, Texas",
  "Denver, Colorado",
  "Miami, Florida",
  "Phoenix, Arizona",
  "Dallas, Texas",
  "Seattle, Washington",
  "Nashville, Tennessee",
  "Atlanta, Georgia",
  "San Diego, California",
  "Charlotte, North Carolina",
];

/**
 * The mandatory qualification checklist (spec section 2).
 *
 * Per-run, because different campaigns want different strictness. `auto` means
 * the agent can prove it from the profile; `manual` means it cannot be verified
 * reliably over browser automation yet, so it is enforced only when the
 * operator opts in and never awards scoring points.
 */
type CheckDef = {
  key: string;
  label: string;
  hint: string;
  auto: boolean;
};

const CHECKS: CheckDef[] = [
  {
    key: "automotive_business",
    label: "Real automotive business",
    hint: "Bio or category reads as a detailing, wrap, repair or performance shop.",
    auto: true,
  },
  {
    key: "max_followers",
    label: "Fewer than 30,000 followers",
    hint: "Hard cut-off — bigger accounts are not the target.",
    auto: true,
  },
  {
    key: "no_website",
    label: "No website link in bio",
    hint: "Accounts that already have a site are skipped for this campaign.",
    auto: true,
  },
  {
    key: "recent_post",
    label: "Posted within 48 hours",
    hint: "Activity signal. Unknown post dates are treated as unverified, never a pass.",
    auto: true,
  },
  {
    key: "no_prior_contact",
    label: "Never messaged before",
    hint: "Blocks a second cold DM to the same account.",
    auto: true,
  },
  {
    key: "active_story",
    label: "Has an active Story",
    hint: "Read from the profile story ring / payload. Unconfirmed awards nothing.",
    auto: true,
  },
  {
    key: "replies_comments",
    label: "Replies to customer comments",
    hint: "Opens the latest post and checks for shop replies. Unconfirmed awards nothing.",
    auto: true,
  },
];

const DEFAULT_CHECKS = CHECKS.filter((c) => c.auto).map((c) => c.key);

export default function Launch() {
  const health = useHealth();
  const navigate = useNavigate();

  const [city, setCity] = useState("");
  const [targets, setTargets] = useState(3);
  const [dryRun, setDryRun] = useState(true);
  const [simulate, setSimulate] = useState(false);
  const [icp, setIcp] = useState<Icp | null>(null);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [previewSegment, setPreviewSegment] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pacing, setPacing] = useState<[number, number]>([8, 25]);
  const [checks, setChecks] = useState<string[]>(DEFAULT_CHECKS);
  const [login, setLogin] = useState<
    { state: "idle" | "checking" | "ok" | "bad"; text: string } | null
  >(null);

  useEffect(() => {
    (async () => {
      try {
        const [i, t, s] = await Promise.all([api.icp(), api.templates(), api.settings()]);
        setIcp(i);
        setTemplates(t.templates);
        setPreviewSegment(i.icps[0]?.segment ?? "");
        const env = s.stored ?? s.env ?? {};
        const mn = Number(env.min_delay_minutes);
        const mx = Number(env.max_delay_minutes);
        if (Number.isFinite(mn) && Number.isFinite(mx)) setPacing([mn, mx]);
      } catch (e) {
        setError((e as Error).message);
      }
    })();
  }, []);

  useEffect(() => {
    if (health) setDryRun(health.guardrails.dry_run);
  }, [health?.guardrails.dry_run]);

  const preview = useMemo(() => {
    const t = templates.find((x) => x.segment === previewSegment);
    if (!t) return null;
    return t.body
      .replace(/\{name\}/g, "Swan")
      .replace(/\{username\}/g, "swansmedia")
      .replace(/\{city\}/g, city || "Austin, Texas")
      .replace(/\s+/g, " ")
      .trim();
  }, [templates, previewSegment, city]);

  const hashtagPreview = useMemo(() => {
    const slug = city.toLowerCase().replace(/[^a-z0-9]/g, "");
    const patterns = icp?.search_hints.hashtag_patterns ?? [];
    return patterns.slice(0, 4).map((p) => `#${p.replace("{city}", slug || "city")}`);
  }, [icp, city]);

  const canStart =
    city.trim().length >= 2 &&
    !busy &&
    !(health?.guardrails.kill_switch && !simulate) &&
    pacing[0] >= 0 &&
    pacing[1] >= pacing[0];

  function toggleCheck(key: string) {
    setChecks((cur) =>
      cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key],
    );
  }

  // Estimated wall-clock time: leads + the average gap between them.
  const estMinutes = useMemo(() => {
    const mids = (pacing[0] + pacing[1]) / 2;
    return Math.round((Math.max(0, targets) * mids) / 1) || 0;
  }, [pacing, targets]);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const { run_id } = await api.startRun({
        city: city.trim(),
        targets,
        dry_run: simulate ? true : dryRun,
        simulate,
        checks,
        min_delay_minutes: pacing[0],
        max_delay_minutes: pacing[1],
      });
      navigate(`/runs/${run_id}`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function checkLogin() {
    setLogin({ state: "checking", text: "Checking your session…" });
    try {
      const r = await api.loginState();
      if (r.logged_in) {
        setLogin({ state: "ok", text: `Signed in${r.handle ? ` as @${r.handle}` : ""}` });
      } else {
        setLogin({ state: "bad", text: r.error ?? "Not signed in — log in inside the Chrome window" });
      }
    } catch (e) {
      setLogin({ state: "bad", text: (e as Error).message });
    }
  }

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Panel>
          <PanelHead
            title="New outreach run"
            icon={<Icons.rocket />}
            right={
              <span className="chip border-ink-600 bg-ink-800 text-muted">
                <Icons.clock className="h-3.5 w-3.5" /> ~{estMinutes} min
              </span>
            }
          />

          <div className="space-y-4 p-4">
            <Field label="Market / city">
              <div className="relative">
                <Icons.search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-dim" />
                <input
                  className="input pl-9"
                  placeholder="Austin, Texas"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && canStart) start();
                  }}
                />
              </div>
            </Field>

            <div className="flex flex-wrap gap-1.5">
              {SUGGESTIONS.slice(0, 7).map((s) => (
                <button
                  key={s}
                  onClick={() => setCity(s)}
                  className={cn(
                    "chip border-ink-600 bg-ink-850 text-muted transition hover:border-accent/40 hover:text-accent-soft",
                    city === s && "border-accent/50 bg-accent/10 text-accent-soft",
                  )}
                >
                  {s}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Leads to contact">
                <div className="flex items-center gap-1 rounded-xl border border-ink-600 bg-ink-900/80 p-1">
                  <button
                    className="btn h-8 w-8 !px-0 text-muted hover:bg-ink-750 hover:text-white"
                    onClick={() => setTargets((t) => Math.max(1, t - 1))}
                  >
                    −
                  </button>
                  <span className="flex-1 text-center font-mono text-[14px] font-semibold">
                    {targets}
                  </span>
                  <button
                    className="btn h-8 w-8 !px-0 text-muted hover:bg-ink-750 hover:text-white"
                    onClick={() => setTargets((t) => Math.min(health?.guardrails.daily_cap ?? 15, t + 1))}
                  >
                    +
                  </button>
                </div>
              </Field>

              <Field label="Pacing between leads (minutes)">
                <div className="flex h-[42px] items-center gap-2 rounded-xl border border-ink-600 bg-ink-900/80 px-2">
                  <Icons.clock className="h-4 w-4 shrink-0 text-muted-dim" />
                  <input
                    type="number"
                    min={0}
                    max={240}
                    className="w-14 bg-transparent text-center font-mono text-[13px] text-[#D6DAE6] outline-none"
                    value={pacing[0]}
                    onChange={(e) =>
                      setPacing([Number(e.target.value) || 0, pacing[1]])
                    }
                    aria-label="Minimum pacing minutes"
                  />
                  <span className="text-[11.5px] text-muted-dim">to</span>
                  <input
                    type="number"
                    min={0}
                    max={240}
                    className="w-14 bg-transparent text-center font-mono text-[13px] text-[#D6DAE6] outline-none"
                    value={pacing[1]}
                    onChange={(e) =>
                      setPacing([pacing[0], Number(e.target.value) || 0])
                    }
                    aria-label="Maximum pacing minutes"
                  />
                  <Badge tone={pacing[1] >= pacing[0] ? "muted" : "bad"} className="ml-auto">
                    {pacing[1] >= pacing[0] ? "human pacing" : "invalid"}
                  </Badge>
                </div>
              </Field>
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="label">Qualification checklist</span>
                <span className="font-mono text-[10.5px] text-muted-dim">
                  {checks.length}/{CHECKS.length} enforced
                </span>
              </div>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {CHECKS.map((c) => {
                  const on = checks.includes(c.key);
                  return (
                    <button
                      key={c.key}
                      type="button"
                      onClick={() => toggleCheck(c.key)}
                      className={cn(
                        "flex items-start gap-2 rounded-lg border p-2 text-left transition",
                        on
                          ? "border-accent/40 bg-accent/[0.07]"
                          : "border-ink-600/70 bg-ink-900/40 hover:border-ink-600",
                      )}
                    >
                      <span
                        className={cn(
                          "mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded border",
                          on
                            ? "border-accent bg-accent text-ink-950"
                            : "border-ink-500 bg-ink-850 text-transparent",
                        )}
                      >
                        <Icons.check className="h-2.5 w-2.5" />
                      </span>
                      <span className="min-w-0">
                        <span className="flex items-center gap-1.5">
                          <span className="text-[11.5px] font-medium text-[#DFE3EC]">
                            {c.label}
                          </span>
                          {!c.auto && (
                            <span className="rounded-full border border-warn/30 bg-warn/10 px-1.5 py-0.5 text-[8.5px] font-semibold uppercase tracking-[0.06em] text-warn">
                              manual
                            </span>
                          )}
                        </span>
                        <span className="mt-0.5 block text-[10.5px] leading-relaxed text-muted-dim">
                          {c.hint}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-1.5 text-[10.5px] leading-relaxed text-muted-dim">
                Story and comment replies are best-effort signals: when they
                cannot be confirmed the lead still qualifies but earns no
                points. Unchecked checks are not enforced. Priority bands use
                the reachable 7-point scale unless story verification is enabled
                (STORY_PROBE_VIEWER), so an unreadable story never blocks HOT.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Toggle
                label="Dry run"
                checked={dryRun || simulate}
                onChange={(v) => setDryRun(v)}
              />
              <Toggle
                label="Preview with sample data"
                checked={simulate}
                onChange={setSimulate}
              />
            </div>

            {health?.guardrails.kill_switch && (
              <div className="flex items-start gap-2.5 rounded-xl border border-bad/25 bg-bad/10 p-3">
                <Icons.alert className="mt-0.5 h-4 w-4 shrink-0 text-bad" />
                <p className="text-[12px] leading-relaxed text-bad/90">
                  Kill switch is engaged. Live runs are blocked — simulation is still allowed.
                  Release it in Settings.
                </p>
              </div>
            )}

            {error && (
              <div className="flex items-start gap-2.5 rounded-xl border border-bad/25 bg-bad/10 p-3">
                <Icons.alert className="mt-0.5 h-4 w-4 shrink-0 text-bad" />
                <p className="break-words text-[12px] leading-relaxed text-bad/90">{error}</p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button className="btn-ghost" onClick={checkLogin}>
                <Icons.camera className="h-3.5 w-3.5" /> Check session
              </button>
              {login && (
                <span
                  className={cn(
                    "chip",
                    login.state === "ok" && "border-ok/25 bg-ok/10 text-ok",
                    login.state === "bad" && "border-bad/25 bg-bad/10 text-bad",
                    login.state === "checking" && "border-ink-600 bg-ink-800 text-muted",
                  )}
                >
                  {login.state === "checking" && <Spinner className="h-3 w-3" />}
                  {login.text}
                </span>
              )}
            </div>
          </div>
        </Panel>

        <Panel>
          <PanelHead
            title="Message preview"
            icon={<Icons.message />}
            right={
              <select
                className="rounded-lg border border-ink-600 bg-ink-900 px-2 py-1 text-[11.5px] text-[#D6DAE6]"
                value={previewSegment}
                onChange={(e) => setPreviewSegment(e.target.value)}
              >
                {(icp?.icps ?? []).map((s) => (
                  <option key={s.segment} value={s.segment}>
                    {s.label}
                  </option>
                ))}
              </select>
            }
          />
          <div className="p-4">
            <div className="rounded-xl border border-ink-600/70 bg-[#0d0f14] p-3.5">
              <div className="mb-2 flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF] text-[10px] font-bold text-white">
                  D
                </span>
                <span className="text-[12px] font-medium text-[#D6DAE6]">you</span>
                <Badge tone="accent" className="ml-auto">
                  cold DM
                </Badge>
              </div>
              <p className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-[#C9CEDA]">
                {preview ?? "No template found for this segment."}
              </p>
            </div>
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
              <Badge tone="muted">{preview?.length ?? 0} chars</Badge>
              {(preview?.length ?? 0) > 700 && <Badge tone="bad">too long</Badge>}
            </div>
          </div>
        </Panel>
      </div>

      <div className="space-y-5">
        <Panel className="relative overflow-hidden">
          <div className="pointer-events-none absolute -right-14 -top-14 h-36 w-36 rounded-full bg-accent/10 blur-2xl animate-glowPulse" />
          <div className="relative p-4">
            <button
              className="btn-primary w-full !py-3.5 !text-[14px]"
              disabled={!canStart}
              onClick={start}
            >
              {busy ? <Spinner /> : <Icons.play className="h-4 w-4" />}
              {simulate ? "Start simulation" : dryRun ? "Start dry run" : "Start live run"}
            </button>
            <div className="mt-2.5 flex flex-wrap items-center justify-center gap-1.5">
              <Badge tone={city.trim() ? "accent" : "muted"}>
                {city.trim() || "no market yet"}
              </Badge>
              <Badge tone="muted">{targets} leads</Badge>
              <Badge tone={simulate ? "warn" : dryRun ? "warn" : "ok"}>
                {simulate ? "simulation" : dryRun ? "dry run" : "live"}
              </Badge>
            </div>
          </div>
        </Panel>

        <Panel>
          <PanelHead title="Predicted hashtags" icon={<Icons.zap />} />
          <div className="flex flex-wrap gap-1.5 p-4">
            {hashtagPreview.map((h) => (
              <span
                key={h}
                className="chip border-ink-600 bg-ink-850 font-mono text-[11px] text-muted"
              >
                {h}
              </span>
            ))}
            {hashtagPreview.length === 0 && (
              <span className="text-[11.5px] text-muted-dim">—</span>
            )}
          </div>
        </Panel>

        <Panel>
          <PanelHead title="Target segments" icon={<Icons.target />} />
          <ul className="divide-y divide-ink-600/50">
            {(icp?.icps ?? []).map((s) => (
              <li key={s.segment} className="flex items-center gap-2 px-4 py-3">
                <Dot tone="accent" />
                <span className="text-[12.5px] font-medium text-[#DFE3EC]">{s.label}</span>
                <span className="ml-auto font-mono text-[10px] text-muted-dim">
                  {s.must_have.length}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  );
}
