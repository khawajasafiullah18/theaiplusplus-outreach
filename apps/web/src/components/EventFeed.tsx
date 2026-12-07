import { useEffect, useMemo, useRef, useState } from "react";
import { subscribeEvents, type LiveEvent } from "../lib/api";
import { Badge, cn, Dot } from "../ui";

const KIND_GLYPH: Record<string, string> = {
  step: "•",
  wait: "◌",
  logged_in: "✓",
  run_started: "▶",
  run_finished: "■",
  run_failed: "!",
  hashtags: "#",
  guard: "⛨",
  llm: "◈",
  settings: "⚙",
};

const STEP_GLYPH: Record<string, string> = {
  login_check: "⚿",
  search: "#",
  profile: "◎",
  story: "◍",
  comments: "❝",
  qualify: "◇",
  inbox: "✉",
  compose: "✎",
  send: "➤",
  wait: "◌",
};

export function useLiveEvents(runId?: number, keep = 300) {
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const seen = useRef(0);

  useEffect(() => {
    seen.current = 0;
    setEvents([]);
    const unsub = subscribeEvents((e) => {
      setEvents((prev) => {
        const next = [e, ...prev];
        return next.slice(0, keep);
      });
      seen.current += 1;
    }, runId);
    return unsub;
  }, [runId, keep]);

  return events;
}

export function EventFeed({
  runId,
  height = "h-[420px]",
  showEmpty = true,
  seed = [],
}: {
  runId?: number;
  height?: string;
  showEmpty?: boolean;
  seed?: LiveEvent[];
}) {
  const live = useLiveEvents(runId);

  // Merge replayed history under the live stream so the feed is never blank
  // when you open a run that was already in flight.
  const events = useMemo(() => {
    if (live.length === 0) return seed;
    const key = (e: LiveEvent) => `${e.ts}|${e.step}|${e.username}|${e.status}|${e.detail}`;
    const seen = new Set(live.map(key));
    return [...live, ...seed.filter((e) => !seen.has(key(e)))];
  }, [live, seed]);

  return (
    <div className={cn("overflow-y-auto px-1 pr-2", height)}>
      {events.length === 0 && showEmpty && (
        <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
          <div className="relative grid h-12 w-12 place-items-center">
            <span className="absolute inset-0 rounded-full border border-accent/25" />
            <span className="absolute inset-0 animate-ping rounded-full border border-accent/20" />
            <Dot tone="accent" pulse />
          </div>
          <p className="text-[12.5px] text-muted-dim">Listening for live events…</p>
          <p className="max-w-[240px] text-[11px] leading-relaxed text-muted-dim/70">
            Start a run and every step lands here the instant it happens.
          </p>
        </div>
      )}
      <ul className="space-y-1">
        {events.map((e, i) => {
          const tone =
            e.level === "error"
              ? "bad"
              : e.level === "warn"
                ? "warn"
                : e.step === "send" || e.status === "sent"
                  ? "ok"
                  : "accent";
          const color =
            tone === "bad" ? "#F87171" : tone === "warn" ? "#F5B942" : tone === "ok" ? "#35D399" : "#6E8BFF";
          return (
            <li
              key={`${e.ts}-${i}`}
              className={cn(
                "animate-slideIn rounded-lg border-l-2 py-2 pl-2.5 pr-2 text-[12.5px] leading-relaxed transition-colors hover:bg-ink-750/50",
                i === 0 && "animate-pulseDot",
              )}
              style={{ borderColor: i === 0 ? color : `${color}55` }}
            >
              <div className="flex items-start gap-2">
                <span
                  className="mt-[1px] w-4 shrink-0 text-center font-mono text-[11px]"
                  style={{ color }}
                >
                  {STEP_GLYPH[e.step ?? ""] ?? KIND_GLYPH[e.kind] ?? "·"}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {e.username && <Badge tone="neutral">@{e.username}</Badge>}
                    {e.step && (
                      <span className="font-mono text-[10.5px] uppercase tracking-wide text-muted-dim">
                        {e.step}
                      </span>
                    )}
                    {e.status && <Badge tone={statusToneOf(e.status)}>{e.status}</Badge>}
                    <span className="ml-auto shrink-0 font-mono text-[10.5px] text-muted-dim/70">
                      {e.ts ? new Date(e.ts).toLocaleTimeString() : ""}
                    </span>
                  </div>
                  <p
                    className={cn(
                      "mt-0.5 break-words",
                      e.level === "error" ? "text-bad/90" : "text-[#C9CEDA]",
                    )}
                  >
                    {e.detail || e.message}
                  </p>
                </div>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function statusToneOf(s: string) {
  const t = s.toLowerCase();
  if (["sent", "ok", "clean", "qualified", "dry_run"].includes(t)) return "ok";
  if (["failed", "blocked", "error"].includes(t)) return "bad";
  if (["skipped", "prior", "unsure"].includes(t)) return "warn";
  if (["started", "running"].includes(t)) return "accent";
  return "muted";
}
