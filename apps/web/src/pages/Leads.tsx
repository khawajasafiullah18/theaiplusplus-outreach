import { Fragment, useEffect, useMemo, useState } from "react";
import { api, fmt, type Lead, type LeadStats } from "../lib/api";
import {
  Badge,
  cn,
  Dot,
  Empty,
  Icons,
  Panel,
  PanelHead,
  Skeleton,
  statusTone,
} from "../ui";

/**
 * Statuses follow the spec's progression:
 * discovered -> qualified -> contacted/awaiting_reply -> flagged -> interested -> booked
 * plus disqualified / skipped_has_website / not_interested / failed.
 */
const STATUS_FILTERS = [
  "all",
  "qualified",
  "awaiting_reply",
  "flagged",
  "interested",
  "booked",
  "discovered",
  "skipped_has_website",
  "disqualified",
  "not_interested",
  "skipped",
];

const PRIORITY_FILTERS = ["all", "HOT", "HIGH", "MEDIUM", "LOW"];

/** Verified outcomes — a lead in one of these never moves back a stage. */
const FINISHED_STATUSES = new Set([
  "flagged",
  "interested",
  "booked",
  "not_interested",
]);

const PRIORITY_TONE: Record<string, string> = {
  HOT: "bad",
  HIGH: "warn",
  MEDIUM: "accent",
  LOW: "muted",
};

export default function Leads() {
  const [leads, setLeads] = useState<Lead[] | null>(null);
  const [stats, setStats] = useState<LeadStats | null>(null);
  const [status, setStatus] = useState("all");
  const [priority, setPriority] = useState("all");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [monitoring, setMonitoring] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = async () => {
    try {
      const r = await api.leads({
        status: status === "all" ? undefined : status,
        priority: priority === "all" ? undefined : priority,
        search: search || undefined,
      });
      setLeads(r.leads);
      setStats(r.stats);
    } catch {
      /* shell handles */
    }
  };

  useEffect(() => {
    const t = setTimeout(load, search ? 250 : 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, priority, search]);

  const counts = useMemo(() => stats?.by_status ?? {}, [stats]);
  const prioCounts = useMemo(() => stats?.by_priority ?? {}, [stats]);

  async function toggleSkip(lead: Lead) {
    setBusyId(lead.id);
    try {
      await api.patchLead(lead.id, lead.status === "skipped" ? "qualified" : "skipped");
      await load();
    } finally {
      setBusyId(null);
    }
  }

  async function setFunnel(lead: Lead, next: string) {
    setBusyId(lead.id);
    try {
      await api.setLeadFunnel(lead.id, next);
      await load();
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setBusyId(null);
    }
  }

  async function checkReplies() {
    setMonitoring(true);
    setNote(null);
    try {
      const r = await api.monitorReplies();
      setNote(
        r.checked === 0
          ? r.errors?.length
            ? `Could not check: ${r.errors[0]}`
            : "Nothing awaiting a reply."
          : `${r.checked} thread(s) checked, ${r.flagged.length} genuine repl${
              r.flagged.length === 1 ? "y" : "ies"
            } flagged.`,
      );
      await load();
    } catch (e) {
      setNote((e as Error).message);
    } finally {
      setMonitoring(false);
    }
  }

  return (
    <div className="space-y-5">
      <Panel>
        <PanelHead
          title="Lead database"
          hint={`${stats?.total ?? 0} accounts tracked`}
          icon={<Icons.users />}
          right={
            <div className="flex items-center gap-1.5">
              <button
                className="btn-ghost !px-2.5 !py-1.5 text-[12px]"
                onClick={checkReplies}
                disabled={monitoring}
              >
                {monitoring ? (
                  <Icons.refresh className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Icons.message className="h-3.5 w-3.5" />
                )}
                Check replies
              </button>
              <a href="/api/export/leads.csv" className="btn-ghost !px-2.5 !py-1.5 text-[12px]">
                <Icons.download className="h-3.5 w-3.5" /> CSV
              </a>
            </div>
          }
        />

        <div className="flex flex-wrap items-center gap-2 border-b hairline px-4 py-3">
          <div className="relative">
            <Icons.search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-dim" />
            <input
              className="w-56 rounded-lg border border-ink-600 bg-ink-900/80 py-1.5 pl-8 pr-3 text-[12.5px] placeholder:text-muted-dim focus:border-accent/60"
              placeholder="Search handle or bio…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <div className="flex flex-wrap gap-1">
            {STATUS_FILTERS.map((s) => (
              <button
                key={s}
                onClick={() => setStatus(s)}
                className={cn(
                  "chip border-ink-600 bg-ink-850 text-[11px] transition hover:border-ink-500 hover:text-[#D6DAE6]",
                  status === s && "border-accent/50 bg-accent/10 text-accent-soft",
                )}
              >
                {s.replace(/_/g, " ")}
                {s !== "all" && counts[s] != null && (
                  <span className="font-mono text-[10px] opacity-60">{counts[s]}</span>
                )}
              </button>
            ))}
          </div>

          <div className="ml-auto flex items-center gap-1">
            {PRIORITY_FILTERS.map((p) => (
              <button
                key={p}
                onClick={() => setPriority(p)}
                className={cn(
                  "chip border-ink-600 bg-ink-850 text-[10.5px] uppercase tracking-[0.05em] transition",
                  priority === p && "border-accent/50 bg-accent/10 text-accent-soft",
                )}
              >
                {p}
                {p !== "all" && prioCounts[p] != null && (
                  <span className="font-mono text-[9.5px] opacity-60">{prioCounts[p]}</span>
                )}
              </button>
            ))}
          </div>
        </div>

        {note && (
          <div className="border-b hairline bg-ink-850/60 px-4 py-2 text-[11.5px] text-muted">
            {note}
          </div>
        )}

        {!leads && (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        )}

        {leads && leads.length === 0 && (
          <Empty title="No leads match" icon={<Icons.search />} />
        )}

        {leads && leads.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[12.5px]">
              <thead>
                <tr className="border-b hairline text-[10.5px] uppercase tracking-[0.08em] text-muted-dim">
                  <th className="px-4 py-2.5 font-medium">Account</th>
                  <th className="px-3 py-2.5 font-medium">Segment</th>
                  <th className="px-3 py-2.5 font-medium">Priority</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="px-3 py-2.5 text-right font-medium">Followers</th>
                  <th className="px-3 py-2.5 font-medium">Website</th>
                  <th className="px-4 py-2.5 text-right font-medium">Seen</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-600/40">
                {leads.map((l) => {
                  const isOpen = open === l.id;
                  return (
                    <Fragment key={l.id}>
                      <tr
                        key={l.id}
                        className="row-hover cursor-pointer"
                        onClick={() => setOpen(isOpen ? null : l.id)}
                      >
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-2">
                            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF] text-[9.5px] font-bold text-white">
                              {l.username.slice(0, 1).toUpperCase()}
                            </span>
                            <div className="min-w-0">
                              <div className="truncate font-medium text-[#DFE3EC]">@{l.username}</div>
                              <div className="truncate text-[11px] text-muted-dim">
                                {l.business_name || l.full_name || "—"}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td className="px-3 py-2.5">
                          <span className="text-[11.5px] text-muted">
                            {(l.icp_segment ?? "—").replace(/_/g, " ")}
                          </span>
                        </td>
                        <td className="px-3 py-2.5">
                          {l.lead_priority ? (
                            <Badge tone={PRIORITY_TONE[l.lead_priority] ?? "muted"}>
                              {l.lead_priority}
                              <span className="ml-1 font-mono text-[9.5px] opacity-70">
                                {l.lead_score ?? 0}
                              </span>
                            </Badge>
                          ) : (
                            <span className="text-[11px] text-muted-dim">—</span>
                          )}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge tone={statusTone(l.status)}>
                            <Dot tone={statusTone(l.status)} />
                            {l.status.replace(/_/g, " ")}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono text-[11.5px] text-muted">
                          {fmt.num(l.followers)}
                        </td>
                        <td className="px-3 py-2.5">
                          {l.website_link ? (
                            <span className="font-mono text-[10.5px] text-warn">has site</span>
                          ) : (
                            <span className="font-mono text-[10.5px] text-ok">none</span>
                          )}
                        </td>
                        <td className="px-4 py-2.5 text-right text-[11px] text-muted-dim">
                          {fmt.ago(l.first_seen_at)}
                        </td>
                      </tr>

                      {isOpen && (
                        <tr key={`${l.id}-detail`} className="bg-ink-850/50">
                          <td colSpan={7} className="px-4 py-3">
                            <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
                              <div>
                                <p className="label mb-1.5">Profile bio</p>
                                <p className="rounded-lg border border-ink-600/60 bg-[#0d0f14] p-3 text-[12px] leading-relaxed text-[#C9CEDA]">
                                  {l.bio || "No bio captured."}
                                </p>
                                {l.qualification_reason && (
                                  <>
                                    <p className="label mb-1.5 mt-3">Checklist verdict</p>
                                    <p className="text-[12px] leading-relaxed text-muted">
                                      {l.qualification_reason}
                                    </p>
                                  </>
                                )}
                                {l.checklist_json && <ChecklistView json={l.checklist_json} />}
                              </div>
                              <div className="space-y-2">
                                <Detail label="Category" value={l.business_category || "—"} />
                                <Detail label="City" value={l.city || "—"} />
                                <Detail label="Followers" value={fmt.num(l.followers)} />
                                <Detail label="Posts" value={fmt.num(l.posts)} />
                                <Detail
                                  label="Last post"
                                  value={l.last_post_at ? fmt.dateTime(l.last_post_at) : "unknown"}
                                />
                                <Detail
                                  label="Website"
                                  value={l.website_link || "none in bio"}
                                />
                                <Detail
                                  label="Score"
                                  value={
                                    l.lead_priority
                                      ? `${l.lead_score ?? 0} / 9 (${l.lead_priority})`
                                      : "not scored"
                                  }
                                />
                                <Detail label="Last contacted" value={fmt.dateTime(l.last_contacted_at)} />
                                <Detail label="First seen" value={fmt.dateTime(l.first_seen_at)} />
                                <div className="flex flex-wrap gap-1.5 pt-1">
                                  <a
                                    href={l.profile_url ?? "#"}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="btn-ghost !px-2 !py-1 !text-[11px]"
                                  >
                                    <Icons.external className="h-3 w-3" /> Profile
                                  </a>
                                  {l.status !== "booked" && (
                                    <button
                                      className="btn-ghost !px-2 !py-1 !text-[11px]"
                                      disabled={busyId === l.id}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        setFunnel(l, "booked");
                                      }}
                                    >
                                      Mark booked
                                    </button>
                                  )}
                                  {l.status !== "interested" && (
                                    <button
                                      className="btn-ghost !px-2 !py-1 !text-[11px]"
                                      disabled={busyId === l.id}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        setFunnel(l, "interested");
                                      }}
                                    >
                                      Mark interested
                                    </button>
                                  )}
                                  {l.status !== "not_interested" && (
                                    <button
                                      className="btn-ghost !px-2 !py-1 !text-[11px]"
                                      disabled={busyId === l.id}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        setFunnel(l, "not_interested");
                                      }}
                                    >
                                      Not interested
                                    </button>
                                  )}
                                  {!FINISHED_STATUSES.has(l.status) && (
                                    <button
                                      className="btn-ghost !px-2 !py-1 !text-[11px]"
                                      disabled={busyId === l.id}
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        toggleSkip(l);
                                      }}
                                    >
                                      {l.status === "skipped" ? "Restore" : "Skip"}
                                    </button>
                                  )}
                                </div>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}

function ChecklistView({ json }: { json: string }) {
  let parsed: Record<string, { status: string; reason?: string }> = {};
  try {
    const data = JSON.parse(json) as { results?: Record<string, { status: string; reason?: string }> };
    parsed = data.results ?? {};
  } catch {
    return null;
  }
  const keys = Object.keys(parsed);
  if (!keys.length) return null;
  return (
    <>
      <p className="label mb-1.5 mt-3">Checklist detail</p>
      <div className="space-y-1">
        {keys.map((k) => {
          const r = parsed[k];
          const tone =
            r.status === "pass" ? "ok" : r.status === "fail" ? "bad" : "warn";
          return (
            <div key={k} className="flex items-start gap-2 text-[11px]">
              <Dot tone={tone} />
              <span className="w-40 shrink-0 text-muted">{k.replace(/_/g, " ")}</span>
              <span className="text-[#C9CEDA]">{r.reason}</span>
            </div>
          );
        })}
      </div>
    </>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between text-[11.5px]">
      <span className="text-muted-dim">{label}</span>
      <span className="text-[#C9CEDA]">{value}</span>
    </div>
  );
}
