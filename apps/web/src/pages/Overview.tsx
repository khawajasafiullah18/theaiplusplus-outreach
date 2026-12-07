import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useHealth } from "../App";
import { EventFeed } from "../components/EventFeed";
import { AnimatedNumber, OrbCore, SegBar } from "../components/motion";
import { api, fmt, type LeadStats, type Run } from "../lib/api";
import {
  Badge,
  cn,
  Dot,
  Empty,
  Icons,
  Panel,
  PanelHead,
  Skeleton,
  Stat,
  statusTone,
} from "../ui";

export default function Overview() {
  const health = useHealth();
  const [stats, setStats] = useState<LeadStats | null>(null);
  const [runs, setRuns] = useState<Run[] | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [l, r] = await Promise.all([api.leads({}), api.runs()]);
        if (!alive) return;
        setStats(l.stats);
        setRuns(r.runs);
      } catch {
        /* health banner covers it */
      }
    };
    load();
    const t = setInterval(load, 8000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  const funnel = useMemo(() => {
    const s = stats?.by_status ?? {};
    const qualified = (s.qualified ?? 0) + (s.drafted ?? 0) + (s.sent ?? 0) +
      (s.contacted_prior ?? 0);
    const contacted = (s.sent ?? 0) + (s.contacted_prior ?? 0);
    const total = stats?.total ?? 0;
    return [
      { label: "Discovered", value: total, tone: "bg-accent" },
      { label: "Qualified", value: qualified, tone: "bg-[#7A9BFF]" },
      { label: "Contacted", value: contacted, tone: "bg-ok" },
      { label: "Sent today", value: health?.guardrails.sent_today ?? 0, tone: "bg-[#35D399]" },
    ];
  }, [stats, health]);

  const maxFunnel = Math.max(1, ...funnel.map((f) => f.value));

  const quota = health
    ? Math.min(1, (health.guardrails.sent_today ?? 0) / Math.max(1, health.guardrails.daily_cap ?? 1))
    : 0;
  const activeRun = runs?.find((r) => r.status === "running") ?? null;

  return (
    <div className="space-y-5">
      {/* hero: live quota reactor */}
      <Panel className="relative overflow-hidden">
        <div className="pointer-events-none absolute inset-0">
          <div className="absolute -right-20 -top-24 h-64 w-64 rounded-full bg-accent/10 blur-3xl animate-glowPulse" />
          <div className="absolute -bottom-24 left-10 h-56 w-56 rounded-full bg-ok/[0.06] blur-3xl animate-floatSlow" />
        </div>
        <div className="relative flex flex-wrap items-center gap-5 p-4 sm:p-5">
          <OrbCore
            progress={quota}
            live={!!activeRun}
            tone={quota >= 1 ? "warn" : "accent"}
            size={152}
            label="today"
            sublabel={`${health?.guardrails.sent_today ?? 0}/${health?.guardrails.daily_cap ?? "—"}`}
          />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="bg-gradient-to-r from-[#EDEFF5] to-[#9EA8C8] bg-clip-text text-[20px] font-semibold tracking-tight text-transparent">
                Quota &amp; throughput
              </h2>
              {health && (
                <Badge tone={health.guardrails.dry_run ? "warn" : "accent"}>
                  {health.guardrails.dry_run ? "dry run" : "live sends"}
                </Badge>
              )}
              {activeRun && (
                <Link
                  to={`/runs/${activeRun.id}`}
                  className="flex items-center gap-1.5 rounded-full border border-accent/25 bg-accent/10 px-2.5 py-0.5 text-[10.5px] font-medium text-accent-soft transition hover:bg-accent/20"
                >
                  <span className="relative flex h-1.5 w-1.5">
                    <span className="absolute inset-0 animate-ping rounded-full bg-accent" />
                    <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-accent" />
                  </span>
                  run #{activeRun.id} in flight · {activeRun.city}
                </Link>
              )}
            </div>
            <p className="mt-1 text-[12px] text-muted-dim">
              {health?.guardrails.allowed_now
                ? "Sends are permitted right now."
                : health?.guardrails.reason || "Waiting for the guardrails to open."}
            </p>

            <div className="mt-3 space-y-2.5">
              <div>
                <div className="mb-1 flex items-center justify-between text-[11px]">
                  <span className="text-muted-dim">Daily DM budget</span>
                  <span className="font-mono text-[#D6DAE6]">
                    <AnimatedNumber value={health?.guardrails.sent_today ?? 0} /> /{" "}
                    {health?.guardrails.daily_cap ?? "—"}
                  </span>
                </div>
                <SegBar
                  value={health?.guardrails.sent_today ?? 0}
                  total={health?.guardrails.daily_cap ?? 1}
                  live={!!activeRun}
                  tone={quota >= 1 ? "warn" : "ok"}
                />
              </div>
              <div>
                <div className="mb-1 flex items-center justify-between text-[11px]">
                  <span className="text-muted-dim">Qualified pool</span>
                  <span className="font-mono text-[#D6DAE6]">
                    <AnimatedNumber
                      value={(stats?.by_status?.qualified ?? 0) + (stats?.by_status?.drafted ?? 0)}
                    />
                  </span>
                </div>
                <SegBar
                  value={(stats?.by_status?.qualified ?? 0) + (stats?.by_status?.drafted ?? 0)}
                  total={Math.max(1, stats?.total ?? 1)}
                  tone="accent"
                />
              </div>
            </div>
          </div>
        </div>
      </Panel>

      {/* stat row */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="DMs today"
          value={
            health ? <AnimatedNumber value={health.guardrails.sent_today ?? 0} /> : "—"
          }
          sub={`/ ${health?.guardrails.daily_cap ?? "—"} cap`}
          icon={<Icons.message className="h-3.5 w-3.5" />}
          tone="accent"
        />
        <Stat
          label="Leads tracked"
          value={stats ? <AnimatedNumber value={stats.total} /> : "—"}
          sub="all time"
          icon={<Icons.users className="h-3.5 w-3.5" />}
          tone="muted"
        />
        <Stat
          label="Qualified"
          value={<AnimatedNumber value={stats?.by_status?.qualified ?? 0} />}
          sub={`${stats?.by_status?.sent ?? 0} contacted`}
          icon={<Icons.target className="h-3.5 w-3.5" />}
          tone="ok"
        />
        <Stat
          label="Filtered out"
          value={
            stats ? (
              <AnimatedNumber
                value={(stats.by_status?.disqualified ?? 0) + (stats.by_status?.skipped ?? 0)}
              />
            ) : (
              "—"
            )
          }
          sub="disqualified / skipped"
          icon={<Icons.shield className="h-3.5 w-3.5" />}
          tone="warn"
        />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
        {/* funnel + guardrails */}
        <div className="space-y-5 xl:col-span-1">
          <Panel>
            <PanelHead title="Funnel" icon={<Icons.activity />} />
            <div className="space-y-3.5 p-4">
              {funnel.map((f, i) => (
                <div key={f.label}>
                  <div className="mb-1.5 flex items-center justify-between text-[12px]">
                    <span className="text-muted">{f.label}</span>
                    <span className="font-mono text-[11.5px] text-[#D6DAE6]">
                      <AnimatedNumber value={f.value} />
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-700/70">
                    <div
                      className={cn("h-full rounded-full transition-all duration-700 ease-out", f.tone)}
                      style={{
                        width: `${Math.max(f.value ? 4 : 0, (f.value / maxFunnel) * 100)}%`,
                        opacity: 1 - i * 0.12,
                        boxShadow: f.value ? "0 0 10px -2px rgba(110,139,255,0.6)" : undefined,
                      }}
                    />
                  </div>
                </div>
              ))}
              {stats && stats.total === 0 && (
                <p className="pt-1 text-[11.5px] text-muted-dim">
                  No leads yet — start a run to populate the funnel.
                </p>
              )}
            </div>
          </Panel>

          <Panel>
            <PanelHead title="Safety state" icon={<Icons.shield />} />
            <ul className="divide-y divide-ink-600/50">
              <SafetyRow
                label="Kill switch"
                value={!health ? "—" : health.guardrails.kill_switch ? "ENGAGED" : "released"}
                tone={!health ? "muted" : health.guardrails.kill_switch ? "bad" : "ok"}
              />
              <SafetyRow
                label="Send mode"
                value={!health ? "—" : health.guardrails.dry_run ? "dry run" : "live sends"}
                tone={!health ? "muted" : health.guardrails.dry_run ? "warn" : "accent"}
              />
              <SafetyRow
                label="Run policy"
                value="finishes all leads once started"
                tone="ok"
              />
              <SafetyRow
                label="Daily cap"
                value={`${health?.guardrails.sent_today ?? 0}/${health?.guardrails.daily_cap ?? "—"}`}
                tone="muted"
              />
              <SafetyRow
                label="Engine"
                value="active"
                tone={health?.llm.configured ? "ok" : "bad"}
              />
            </ul>
          </Panel>
        </div>

        {/* runs table */}
        <div className="xl:col-span-2">
          <Panel className="overflow-hidden">
            <PanelHead
              title="Recent runs"
              icon={<Icons.rocket />}
              right={
                <Link to="/launch" className="btn-ghost !px-2.5 !py-1.5 text-[12px]">
                  <Icons.plus className="h-3.5 w-3.5" /> Launch
                </Link>
              }
            />
            {!runs && (
              <div className="space-y-2 p-4">
                {[0, 1, 2].map((i) => (
                  <Skeleton key={i} className="h-11 w-full" />
                ))}
              </div>
            )}
            {runs && runs.length === 0 && (
              <Empty
                title="No runs yet"
                icon={<Icons.rocket />}
              />
            )}
            {runs && runs.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[12.5px]">
                  <thead>
                    <tr className="border-b hairline text-[10.5px] uppercase tracking-[0.08em] text-muted-dim">
                      <th className="px-4 py-2.5 font-medium">Run</th>
                      <th className="px-3 py-2.5 font-medium">City</th>
                      <th className="px-3 py-2.5 font-medium">Status</th>
                      <th className="px-3 py-2.5 text-right font-medium">Sent</th>
                      <th className="px-3 py-2.5 text-right font-medium">Skipped</th>
                      <th className="px-4 py-2.5 text-right font-medium">When</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ink-600/40">
                    {runs.map((r) => (
                      <tr key={r.id} className="row-hover cursor-pointer">
                        <td className="px-4 py-2.5">
                          <Link to={`/runs/${r.id}`} className="group flex items-center gap-2">
                            <span className="font-mono text-[11.5px] text-muted-dim">#{r.id}</span>
                            <span className="font-medium text-[#DFE3EC] group-hover:text-white">
                              {r.dry_run ? "Dry run" : "Live run"}
                            </span>
                            {r.dry_run ? (
                              <Badge tone="warn">dry</Badge>
                            ) : (
                              <Badge tone="accent">live</Badge>
                            )}
                          </Link>
                        </td>
                        <td className="px-3 py-2.5 text-muted">{r.city}</td>
                        <td className="px-3 py-2.5">
                          <Badge tone={statusTone(r.status)}>
                            <Dot tone={statusTone(r.status)} pulse={r.status === "running"} />
                            {r.status}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-[11.5px] text-ok">
                          {r.sent_count}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-[11.5px] text-muted">
                          {r.skipped_count}
                        </td>
                        <td className="px-4 py-2.5 text-right text-[11.5px] text-muted-dim">
                          {fmt.ago(r.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>
      </div>

      <Panel>
        <PanelHead title="Live activity" icon={<Icons.activity />} />
        <EventFeed height="h-[300px]" />
      </Panel>
    </div>
  );
}

function SafetyRow({ label, value, tone }: { label: string; value: string; tone: string }) {
  return (
    <li className="flex items-center justify-between px-4 py-2.5">
      <span className="text-[12.5px] text-muted">{label}</span>
      <Badge tone={tone}>
        <Dot tone={tone === "accent" ? "accent" : tone} />
        {value}
      </Badge>
    </li>
  );
}
