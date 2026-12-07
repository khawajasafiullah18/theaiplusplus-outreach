import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EventFeed, useLiveEvents } from "../components/EventFeed";
import {
  AnimatedNumber,
  OrbCore,
  PacingBanner,
  ScanLine,
  SegBar,
  StagePips,
  StageRail,
  type StageState,
} from "../components/motion";
import { api, artifactUrl, fmt, type Run, type RunStep } from "../lib/api";
import {
  Badge,
  cn,
  Dot,
  Empty,
  Icons,
  Panel,
  PanelHead,
  Skeleton,
  Spinner,
  statusTone,
} from "../ui";

const PIPELINE = ["profile", "story", "comments", "qualify", "inbox", "compose", "send"] as const;

const STAGE_LABEL: Record<string, string> = {
  profile: "Read profile",
  story: "Story",
  comments: "Comments",
  qualify: "Qualify",
  inbox: "Check inbox",
  compose: "Compose",
  send: "Send",
};

/**
 * Per-stage state for one lead.
 *
 * `qualify` is the one step whose status is a *verdict*, not an outcome word
 * (`qualified` / `disqualified` — see the orchestrator). Neither matched the
 * cases below, so a fully processed lead always read as "pending" on qualify;
 * the rail then promoted the next stage to "active" and the pipeline appeared
 * frozen on step 2 for the entire gap between leads.
 */
function stageStates(steps: RunStep[]): StageState[] {
  return PIPELINE.map((stage) => {
    const s = steps.find((x) => x.step === stage);
    if (!s) return "pending";
    switch (s.status) {
      case "ok":
      case "sent":
      case "clean":
      case "qualified":
      // story/comment probes report yes|no — either way the read completed
      case "yes":
      case "no":
        return "done";
      case "disqualified":
        return "warn";
      case "unknown":
        return "warn";
      case "failed":
      case "blocked":
        return "failed";
      case "skipped":
      case "prior":
      case "unsure":
      case "dry_run":
        return "warn";
      case "started":
        return "active";
      default:
        return "pending";
    }
  });
}

/**
 * Is the run sitting in a pacing pause right now?
 *
 * Returns the remaining milliseconds, or null. Driven by `pacing_until` on the
 * run row (not just the event stream) so a refresh or a late-joining viewer
 * still sees the pause.
 */
function pacingRemaining(run: Run | null): number | null {
  if (!run?.pacing_until) return null;
  const at = Date.parse(run.pacing_until);
  if (Number.isNaN(at)) return null;
  const left = at - Date.now();
  return left > 0 ? left : null;
}

function fmtCountdown(ms: number): string {
  const total = Math.ceil(ms / 1000);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

/* The single stage the agent is on right now, for the hero rail. */
function currentStages(
  run: Run | null,
  pacing: boolean,
): { key: string; label: string; state: StageState }[] {
  const steps = run?.steps ?? [];
  const live = run?.status === "running" || run?.status === "pending";

  // Which lead is in flight? The last one that has steps.
  let current: string | null = null;
  for (const s of steps) if (s.username) current = s.username;

  if (!current) {
    return PIPELINE.map((p, i) => ({
      key: p,
      label: STAGE_LABEL[p],
      state: i === 0 && live && !pacing ? "active" : "pending",
    }));
  }

  const mine = steps.filter((s) => s.username === current);
  const states = stageStates(mine);
  const lastIdx = states.reduce((acc, st, i) => (st !== "pending" ? i : acc), -1);

  return PIPELINE.map((p, i) => {
    let state = states[i];
    // Promote the next stage to "active" while the run is live — but never
    // during a pacing pause: nothing is moving, so nothing should look active.
    if (live && !pacing && i === lastIdx + 1 && !states.some((s) => s === "active")) {
      state = "active";
    }
    return { key: p, label: STAGE_LABEL[p], state };
  });
}

/* 3D tilt on hover — subtle, cheap, no rerender per pixel. */
function useTilt<T extends HTMLElement>(max = 5) {
  const ref = useRef<T | null>(null);
  const onMove = useCallback(
    (e: React.MouseEvent) => {
      const el = ref.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;
      const py = (e.clientY - r.top) / r.height - 0.5;
      el.style.transform = `perspective(900px) rotateX(${-py * max}deg) rotateY(${px * max}deg) translateZ(4px)`;
    },
    [max],
  );
  const onLeave = useCallback(() => {
    const el = ref.current;
    if (el) el.style.transform = "perspective(900px) rotateX(0deg) rotateY(0deg) translateZ(0px)";
  }, []);
  return { ref, onMove, onLeave };
}

function elapsed(startIso: string | null | undefined, endIso?: string | null) {
  if (!startIso) return "—";
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  const secs = Math.max(0, Math.floor((end - start) / 1000));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return m > 0 ? `${m}m ${String(s).padStart(2, "0")}s` : `${s}s`;
}

export default function RunLive() {
  const { id } = useParams();
  const runId = Number(id);
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [lightbox, setLightbox] = useState<string | null>(null);
  const [, forceTick] = useState(0);
  const events = useLiveEvents(runId, 400);

  const load = async () => {
    try {
      setRun(await api.run(runId));
    } catch {
      /* handled by shell */
    }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  // Drive the live clock so elapsed-time feels alive even between polls.
  useEffect(() => {
    const t = setInterval(() => forceTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, []);

  const leads = useMemo(() => {
    if (!run) return [];
    const map = new Map<string, { username: string; steps: RunStep[] }>();
    for (const s of run.steps ?? []) {
      if (!s.username) continue;
      const cur = map.get(s.username) ?? { username: s.username, steps: [] };
      cur.steps = [...cur.steps, s];
      map.set(s.username, cur);
    }
    return [...map.values()];
  }, [run]);

  const progress = run ? Math.min(1, run.sent_count / Math.max(1, run.targets)) : 0;
  const live = run?.status === "running" || run?.status === "pending";

  // Pacing pause: recorded on the run row as `pacing_until`, so it survives a
  // refresh and shows a real countdown instead of a frozen pipeline stage.
  const pacingLeft = pacingRemaining(run);
  const pacing = live && pacingLeft !== null;
  const pacingTotal = (run?.pacing_secs ?? 0) * 1000;

  const stages = useMemo(() => currentStages(run, pacing), [run, pacing]);

  const seedEvents = useMemo(
    () =>
      [...(run?.steps ?? [])].reverse().map((s) => ({
        ts: s.created_at,
        kind: "step",
        step: s.step,
        status: s.status,
        username: s.username,
        detail: s.detail,
        screenshot: s.screenshot,
        run_id: s.run_id,
      })),
    [run?.steps],
  );

  const currentLead = leads.length ? leads[leads.length - 1] : null;
  const currentStep = currentLead?.steps[currentLead.steps.length - 1];
  const examined = leads.length;
  const qualified = leads.filter(
    (l) => l.steps.find((s) => s.step === "qualify")?.status === "qualified",
  ).length;

  async function control(action: "abort" | "pause" | "resume") {
    setBusy(true);
    try {
      if (action === "abort") await api.abortRun(runId);
      if (action === "pause") await api.pauseRun(runId);
      if (action === "resume") await api.resumeRun(runId);
      await load();
    } finally {
      setBusy(false);
    }
  }

  if (!run) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* ---------------- hero ---------------- */}
      <Panel className="relative overflow-hidden">
        {/* ambient motion field */}
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -right-24 -top-24 h-72 w-72 rounded-full bg-accent/10 blur-3xl animate-glowPulse" />
          <div className="absolute -bottom-28 left-1/4 h-64 w-64 rounded-full bg-ok/[0.07] blur-3xl animate-floatSlow" />
        </div>

        <div className="relative flex flex-wrap items-center gap-5 p-4 sm:p-5">
          <OrbCore
            progress={progress}
            live={live}
            tone={
              run.status === "failed"
                ? "bad"
                : run.status === "completed" || run.status === "completed_partial"
                  ? "ok"
                  : "accent"
            }
            label={live ? "in flight" : run.status.replace(/_/g, " ")}
            sublabel={`${run.sent_count}/${run.targets} sent`}
          />

          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[12px] text-muted-dim">run #{run.id}</span>
              <Badge tone={statusTone(run.status)}>
                <Dot tone={statusTone(run.status)} pulse={live} />
                {run.status.replace(/_/g, " ")}
              </Badge>
              <Badge tone={run.dry_run ? "warn" : "accent"}>
                {run.dry_run ? "dry run" : "live sends"}
              </Badge>
              {live && !pacing && (
                <span className="flex items-center gap-1.5 rounded-full border border-accent/25 bg-accent/10 px-2 py-0.5 text-[10.5px] font-medium text-accent-soft">
                  <span className="relative flex h-1.5 w-1.5">
                    <span className="absolute inset-0 animate-ping rounded-full bg-accent" />
                    <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" />
                  </span>
                  working
                </span>
              )}
              {live && pacing && (
                <span className="flex items-center gap-1.5 rounded-full border border-warn/30 bg-warn/10 px-2 py-0.5 text-[10.5px] font-medium text-warn">
                  <span className="inline-flex h-1.5 w-1.5 rounded-full bg-warn" />
                  pacing hold
                </span>
              )}
            </div>

            <h2 className="mt-2 bg-gradient-to-r from-[#EDEFF5] via-[#EDEFF5] to-[#9EA8C8] bg-clip-text text-[22px] font-semibold tracking-tight text-transparent">
              {run.city}
            </h2>

            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11.5px] text-muted-dim">
              <span>started {fmt.ago(run.started_at ?? run.created_at)}</span>
              <span className="text-muted-dim/40">·</span>
              <span className="font-mono">
                elapsed {elapsed(run.started_at ?? run.created_at, run.finished_at)}
              </span>
              {run.finished_at && (
                <>
                  <span className="text-muted-dim/40">·</span>
                  <span>finished {fmt.ago(run.finished_at)}</span>
                </>
              )}
            </div>

            {/* what is happening right now */}
            {live && pacing && pacingLeft !== null && (
              <div className="mt-3 flex items-center gap-2 overflow-hidden rounded-lg border border-warn/25 bg-warn/[0.07] px-2.5 py-1.5">
                <span className="grid h-3 w-3 shrink-0 place-items-center text-[8px] font-bold text-warn">
                  II
                </span>
                <span className="shrink-0 font-mono text-[10.5px] uppercase tracking-wide text-warn">
                  human pacing
                </span>
                <span className="truncate text-[11.5px] text-[#C9CEDA]">
                  pipeline held on purpose — next lead in {fmtCountdown(pacingLeft)}
                </span>
              </div>
            )}
            {live && !pacing && currentStep && (
              <div className="mt-3 flex items-center gap-2 overflow-hidden rounded-lg border border-accent/20 bg-accent/[0.06] px-2.5 py-1.5">
                <Spinner className="h-3 w-3 shrink-0 text-accent" />
                <span className="shrink-0 font-mono text-[10.5px] uppercase tracking-wide text-accent-soft">
                  {STAGE_LABEL[currentStep.step] ?? currentStep.step}
                </span>
                <span className="truncate text-[11.5px] text-[#C9CEDA]">
                  {currentStep.username ? `@${currentStep.username}` : ""}{" "}
                  {currentStep.detail?.slice(0, 110)}
                </span>
              </div>
            )}

            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Metric label="Sent" value={run.sent_count} tone="text-ok" />
              <Metric label="Examined" value={examined} tone="text-accent-soft" />
              <Metric label="Qualified" value={qualified} tone="text-[#A6B6FF]" />
              <Metric label="Skipped" value={run.skipped_count + run.failed_count} tone="text-warn" />
            </div>
          </div>

          <div className="flex gap-1.5 self-start">
            {live && (
              <>
                <button className="btn-ghost" disabled={busy} onClick={() => control("pause")}>
                  <Icons.pause className="h-3.5 w-3.5" /> Pause
                </button>
                <button className="btn-danger" disabled={busy} onClick={() => control("abort")}>
                  {busy ? <Spinner className="h-3.5 w-3.5" /> : <Icons.stop className="h-3.5 w-3.5" />}
                  Abort
                </button>
              </>
            )}
            {run.status === "paused" && (
              <button className="btn-ghost" onClick={() => control("resume")}>
                <Icons.play className="h-3.5 w-3.5" /> Resume
              </button>
            )}
            <Link to="/launch" className="btn-ghost">
              <Icons.plus className="h-3.5 w-3.5" /> New
            </Link>
          </div>
        </div>

        {/* stage rail */}
        <div className="relative border-t hairline px-4 py-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="label">Pipeline</span>
            <span className="font-mono text-[10.5px] text-muted-dim">
              {run.run_hashtags
                ? run.run_hashtags.split(",").slice(0, 3).map((h) => `#${h}`).join("  ")
                : "hashtags pending"}
            </span>
          </div>
          <StageRail
            stages={stages}
            paused={pacing}
            holdText={
              pacing && pacingLeft !== null
                ? `next lead in ${fmtCountdown(pacingLeft)}`
                : undefined
            }
          />
          {pacing && pacingLeft !== null ? (
            <div className="mt-2.5">
              <PacingBanner remainingMs={pacingLeft} totalMs={pacingTotal} />
            </div>
          ) : (
            <ScanLine active={!!live} label={live ? "live" : undefined} />
          )}

          <div className="mt-3 flex items-center justify-between text-[11.5px]">
            <span className="text-muted-dim">Delivery progress</span>
            <span className="font-mono text-muted">
              <AnimatedNumber value={run.sent_count} />/{run.targets}
            </span>
          </div>
          <div className="mt-1.5">
            <SegBar
              value={run.sent_count}
              total={run.targets}
              live={!!live}
              tone={run.status === "failed" ? "bad" : "accent"}
              height={8}
            />
          </div>

          {run.error && (
            <div className="mt-3 flex items-start gap-2 rounded-lg border border-bad/25 bg-bad/10 p-2.5">
              <Icons.alert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bad" />
              <p className="text-[11.5px] leading-relaxed text-bad/90">{run.error}</p>
            </div>
          )}
        </div>
      </Panel>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.42fr)_minmax(0,1fr)]">
        {/* ---------------- lead pipeline ---------------- */}
        <div className="space-y-4">
          <Panel>
            <PanelHead
              title="Lead pipeline"
              hint={`${leads.length} accounts examined · ${qualified} qualified`}
              icon={<Icons.users />}
              right={
                live ? (
                  <Badge tone="accent">
                    <Dot tone="accent" pulse /> live
                  </Badge>
                ) : undefined
              }
            />
            {leads.length === 0 ? (
              <Empty
                title={live ? "Scanning the tag feed…" : "No leads examined"}
                hint={
                  live
                    ? "Profiles appear here the moment the agent finds them."
                    : run.error ?? "This run did not reach any profiles."
                }
                icon={live ? <Icons.search /> : <Icons.users />}
              />
            ) : (
              <ul className="divide-y divide-ink-600/40">
                {[...leads].reverse().map((l, idx) => (
                  <LeadRow
                    key={l.username}
                    lead={l}
                    fresh={live && idx === 0}
                    onShot={setLightbox}
                  />
                ))}
              </ul>
            )}
          </Panel>

          <Panel>
            <PanelHead
              title="Composed messages"
              hint={`${(run.messages ?? []).length} drafted for this run`}
              icon={<Icons.message />}
            />
            {(run.messages ?? []).length === 0 ? (
              <Empty
                title="Nothing composed yet"
                />
            ) : (
              <ul className="divide-y divide-ink-600/40">
                {(run.messages ?? []).map((m, i) => (
                  <li
                    key={m.id}
                    className="animate-rise px-4 py-3"
                    style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}
                  >
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <span className="text-[12.5px] font-medium text-[#DFE3EC]">@{m.username}</span>
                      <Badge tone="muted">{(m.segment || "unassigned").replace(/_/g, " ")}</Badge>
                      <Badge tone={m.sent ? "ok" : "warn"} className="ml-auto">
                        {m.sent ? (
                          <>
                            <Icons.check className="h-3 w-3" /> sent
                          </>
                        ) : (
                          "draft only"
                        )}
                      </Badge>
                    </div>
                    <p className="rounded-lg border border-ink-600/60 bg-[#0d0f14] p-3 text-[12px] leading-relaxed text-[#C9CEDA]">
                      {m.body}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        {/* ---------------- right rail ---------------- */}
        <div className="space-y-4">
          <Panel className="overflow-hidden">
            <PanelHead
              title="Live activity"
              icon={<Icons.activity />}
              right={
                live ? (
                  <Badge tone="ok">
                    <Dot tone="ok" pulse /> streaming
                  </Badge>
                ) : (
                  <Badge tone="muted">closed</Badge>
                )
              }
            />
            <EventFeed runId={runId} height="h-[520px]" seed={seedEvents} />
          </Panel>

          <Panel>
            <PanelHead title="Step ledger" icon={<Icons.clock />} />
            <div className="max-h-[320px] overflow-y-auto p-2">
              {(run.steps ?? []).length === 0 && (
                <p className="px-2 py-6 text-center text-[12px] text-muted-dim">No steps yet.</p>
              )}
              <ul className="space-y-0.5">
                {[...(run.steps ?? [])].reverse().map((s) => (
                  <li
                    key={s.id}
                    className="flex items-start gap-2 rounded-lg px-2 py-1.5 text-[11.5px] transition-colors hover:bg-ink-750/40"
                  >
                    <span className="mt-0.5 font-mono text-[10px] text-muted-dim/70">
                      {new Date(s.created_at).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                        second: "2-digit",
                      })}
                    </span>
                    <span className="font-mono text-[10.5px] uppercase tracking-wide text-muted">
                      {s.step}
                    </span>
                    <span
                      className={cn(
                        "truncate",
                        s.status === "ok" || s.status === "sent"
                          ? "text-ok/80"
                          : s.status === "failed"
                            ? "text-bad/80"
                            : "text-muted",
                      )}
                    >
                      {s.username ? `@${s.username} ` : ""}
                      {s.status}
                    </span>
                    {s.screenshot && (
                      <button
                        className="ml-auto shrink-0 text-muted-dim transition hover:text-accent-soft"
                        onClick={() => setLightbox(s.screenshot)}
                      >
                        <Icons.camera className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </Panel>
        </div>
      </div>

      <p className="text-center text-[11px] text-muted-dim/60">
        {events.length > 0
          ? `${events.length} new live events this session`
          : live
            ? "replaying history · streaming new steps live"
            : "run history replayed"}
      </p>

      {lightbox && (
        <div
          className="fixed inset-0 z-50 flex animate-fadeUp items-center justify-center bg-black/85 p-6 backdrop-blur"
          onClick={() => setLightbox(null)}
        >
          <div className="max-h-full max-w-5xl overflow-hidden rounded-xl border border-ink-600 bg-ink-900 shadow-2xl">
            <img src={artifactUrl(lightbox)} alt="step screenshot" className="max-h-[80vh] w-auto" />
            <div className="flex items-center justify-between border-t hairline px-3 py-2">
              <span className="truncate font-mono text-[10.5px] text-muted-dim">{lightbox}</span>
              <button className="btn-ghost !py-1 !text-[11px]" onClick={() => setLightbox(null)}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */

function Metric({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="group relative overflow-hidden rounded-lg border hairline bg-ink-850/60 px-2.5 py-2 transition-colors hover:border-ink-500">
      <div className={cn("font-mono text-[19px] font-semibold leading-none", tone)}>
        <AnimatedNumber value={value} />
      </div>
      <div className="mt-1 text-[9.5px] uppercase tracking-[0.09em] text-muted-dim">{label}</div>
      <span className="pointer-events-none absolute inset-x-0 bottom-0 h-[2px] origin-left scale-x-0 bg-gradient-to-r from-accent to-transparent transition-transform duration-500 group-hover:scale-x-100" />
    </div>
  );
}

function LeadRow({
  lead,
  fresh,
  onShot,
}: {
  lead: { username: string; steps: RunStep[] };
  fresh: boolean;
  onShot: (p: string) => void;
}) {
  const tilt = useTilt<HTMLDivElement>(4);
  const states = stageStates(lead.steps);
  const outcome =
    lead.steps.find((s) => s.step === "send")?.status ??
    lead.steps.find((s) => s.step === "qualify")?.status ??
    lead.steps[lead.steps.length - 1]?.status ??
    "—";
  const profile = lead.steps.find((s) => s.step === "profile");
  const compose = lead.steps.find((s) => s.step === "compose");
  const qualify = lead.steps.find((s) => s.step === "qualify");
  const shot = [...lead.steps].reverse().find((s) => s.screenshot)?.screenshot;

  return (
    <li
      className={cn("animate-rise px-4 py-3", fresh && "bg-accent/[0.03]")}
      style={{ animationDelay: "20ms" }}
    >
      <div
        ref={tilt.ref}
        onMouseMove={tilt.onMove}
        onMouseLeave={tilt.onLeave}
        className="rounded-xl transition-transform duration-200 will-change-transform"
        style={{ transformStyle: "preserve-3d" }}
      >
        <div className="flex items-center gap-2">
          <span className="relative flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF] text-[10px] font-bold text-white">
            {lead.username.slice(0, 1).toUpperCase()}
            {fresh && (
              <span className="absolute -right-0.5 -top-0.5 flex h-2 w-2">
                <span className="absolute inset-0 animate-ping rounded-full bg-accent" />
                <span className="relative inline-flex h-2 w-2 rounded-full bg-accent" />
              </span>
            )}
          </span>
          <a
            href={`https://www.instagram.com/${lead.username}/`}
            target="_blank"
            rel="noreferrer"
            className="group flex items-center gap-1 text-[13px] font-medium text-[#DFE3EC] hover:text-white"
          >
            @{lead.username}
            <Icons.external className="h-3 w-3 text-muted-dim opacity-0 transition group-hover:opacity-100" />
          </a>
          <StagePips steps={PIPELINE.map((p, i) => ({ key: p, state: states[i] }))} />
          <Badge tone={statusTone(outcome)} className="ml-auto">
            {outcome.replace(/_/g, " ")}
          </Badge>
        </div>

        {/* stage chips */}
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 pl-9">
          {PIPELINE.map((p) => {
            const s = lead.steps.find((x) => x.step === p);
            if (!s) {
              return (
                <span
                  key={p}
                  className="chip border-ink-600/60 bg-ink-850/40 text-[10.5px] text-muted-dim/50"
                >
                  {p}
                </span>
              );
            }
            return (
              <span
                key={p}
                title={s.detail}
                className={cn(
                  "chip text-[10.5px] transition-all duration-300",
                  s.status === "ok" || s.status === "sent" || s.status === "clean"
                    ? "border-ok/25 bg-ok/10 text-ok"
                    : s.status === "skipped" || s.status === "prior" || s.status === "unsure"
                      ? "border-warn/25 bg-warn/10 text-warn"
                      : s.status === "failed" || s.status === "blocked"
                        ? "border-bad/25 bg-bad/10 text-bad"
                        : "border-accent/30 bg-accent/10 text-accent-soft animate-pulseDot",
                )}
              >
                {p}
                <span className="font-mono opacity-60">·{s.status}</span>
              </span>
            );
          })}
          {shot && (
            <button
              onClick={() => onShot(shot)}
              className="chip border-ink-600 bg-ink-800 text-muted transition hover:border-accent/40 hover:text-accent-soft"
            >
              <Icons.camera className="h-3 w-3" /> shot
            </button>
          )}
        </div>

        {profile?.status === "ok" && (
          <p className="mt-1.5 pl-9 font-mono text-[10.5px] text-muted-dim">
            {profile.detail?.slice(0, 120)}
          </p>
        )}
        {(compose || qualify) && (
          <p className="mt-1 pl-9 text-[11.5px] leading-relaxed text-muted-dim">
            {(compose?.detail ?? qualify?.detail ?? "").slice(0, 190)}
            {(compose?.detail ?? qualify?.detail ?? "").length > 190 ? "…" : ""}
          </p>
        )}
      </div>
    </li>
  );
}
