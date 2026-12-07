import { useEffect, useRef, useState } from "react";
import { cn } from "../ui";

/* ------------------------------------------------------------------ */
/* AnimatedNumber — smooth count-up, respects tab visibility           */
/* ------------------------------------------------------------------ */
export function AnimatedNumber({
  value,
  className,
  duration = 700,
}: {
  value: number;
  className?: string;
  duration?: number;
}) {
  const [display, setDisplay] = useState(value);
  const from = useRef(value);
  const raf = useRef<number>();

  useEffect(() => {
    const start = performance.now();
    const begin = from.current;
    const delta = value - begin;
    if (delta === 0) return;

    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      // easeOutExpo
      const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
      setDisplay(begin + delta * eased);
      if (t < 1) raf.current = requestAnimationFrame(step);
      else from.current = value;
    };
    raf.current = requestAnimationFrame(step);
    return () => {
      if (raf.current) cancelAnimationFrame(raf.current);
      from.current = display;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, duration]);

  return <span className={className}>{Math.round(display)}</span>;
}

/* ------------------------------------------------------------------ */
/* OrbCore — 3D reactor: rotating rings, orbiting particles, glow      */
/* ------------------------------------------------------------------ */
export function OrbCore({
  progress,
  live,
  size = 168,
  tone = "accent",
  label,
  sublabel,
}: {
  progress: number; // 0..1
  live?: boolean;
  size?: number;
  tone?: "accent" | "ok" | "warn" | "bad";
  label?: string;
  sublabel?: string;
}) {
  const pct = Math.max(0, Math.min(1, progress));
  const r = 46;
  const circ = 2 * Math.PI * r;
  const stroke = tone === "bad" ? "#F87171" : tone === "warn" ? "#F5B942" : tone === "ok" ? "#35D399" : "#6E8BFF";

  return (
    <div
      className="relative shrink-0"
      style={{ width: size, height: size, perspective: "700px" }}
    >
      {/* ambient bloom */}
      <div
        className={cn(
          "absolute inset-2 rounded-full blur-2xl",
          live && "animate-glowPulse",
        )}
        style={{ background: `radial-gradient(circle, ${stroke}55 0%, transparent 68%)` }}
      />

      {/* 3D rings */}
      <div className="pointer-events-none absolute inset-0 grid place-items-center" style={{ transformStyle: "preserve-3d" }}>
        <div
          className="absolute rounded-full border"
          style={{
            width: size * 0.82,
            height: size * 0.82,
            borderColor: `${stroke}33`,
            transform: "rotateX(70deg)",
            animation: live ? "spinRing 11s linear infinite" : undefined,
          }}
        />
        <div
          className="absolute rounded-full border"
          style={{
            width: size * 0.62,
            height: size * 0.62,
            borderColor: `${stroke}26`,
            borderStyle: "dashed",
            transform: "rotateX(70deg) rotateZ(30deg)",
            animation: live ? "counterSpin 15s linear infinite" : undefined,
          }}
        />
      </div>

      {/* orbiting particles */}
      {live && (
        <>
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className="pointer-events-none absolute left-1/2 top-1/2 h-1.5 w-1.5 rounded-full"
              style={{
                background: stroke,
                boxShadow: `0 0 8px ${stroke}`,
                ["--orbit-r" as string]: `${size * 0.34}px`,
                animation: `orbit ${7 + i * 2.6}s linear infinite`,
                animationDelay: `${i * 0.9}s`,
              }}
            />
          ))}
        </>
      )}

      {/* progress ring */}
      <svg viewBox="0 0 110 110" className="absolute inset-0 h-full w-full -rotate-90">
        <circle cx="55" cy="55" r={r} fill="none" stroke="#1B1E26" strokeWidth="7" />
        <circle
          cx="55"
          cy="55"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - pct)}
          style={{ transition: "stroke-dashoffset 900ms cubic-bezier(0.16,1,0.3,1)", filter: `drop-shadow(0 0 6px ${stroke}88)` }}
        />
      </svg>

      {/* core */}
      <div className="absolute inset-0 grid place-items-center">
        <div
          className={cn(
            "grid place-items-center rounded-full border backdrop-blur",
            live && "animate-float",
          )}
          style={{
            width: size * 0.58,
            height: size * 0.58,
            borderColor: `${stroke}40`,
            background: `radial-gradient(circle at 32% 26%, ${stroke}26, rgba(11,12,16,0.92) 72%)`,
            boxShadow: `inset 0 1px 0 rgba(255,255,255,0.08), 0 12px 30px -14px ${stroke}66`,
          }}
        >
          <div className="text-center leading-none">
            <div className="font-mono text-[22px] font-semibold tracking-tight" style={{ color: stroke }}>
              <AnimatedNumber value={Math.round(pct * 100)} />
              <span className="text-[12px] opacity-60">%</span>
            </div>
            {label && <div className="mt-1 text-[9.5px] uppercase tracking-[0.12em] text-muted-dim">{label}</div>}
            {sublabel && <div className="mt-0.5 font-mono text-[9.5px] text-muted-dim/70">{sublabel}</div>}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* PacingBanner — "stopped for human pacing" with a live countdown      */
/* ------------------------------------------------------------------ */
export function PacingBanner({
  remainingMs,
  totalMs,
}: {
  remainingMs: number;
  totalMs: number;
}) {
  const safeTotal = Math.max(1, totalMs);
  const left = Math.max(0, Math.min(1, remainingMs / safeTotal));
  const total = Math.ceil(remainingMs / 1000);
  const mm = Math.floor(total / 60);
  const ss = total % 60;
  const countdown = `${mm}:${String(ss).padStart(2, "0")}`;
  const color = "#F5B942";

  return (
    <div
      className="relative overflow-hidden rounded-lg border px-3 py-2"
      style={{
        borderColor: `${color}3d`,
        background: `linear-gradient(100deg, ${color}14, rgba(11,12,16,0.55) 65%)`,
        boxShadow: `inset 0 1px 0 rgba(255,255,255,0.05), 0 0 22px -12px ${color}`,
      }}
    >
      {/* slow breathing glow — reads as "holding", not "working" */}
      <span
        className="pointer-events-none absolute inset-0"
        style={{
          background: `radial-gradient(120% 160% at 0% 50%, ${color}22, transparent 62%)`,
          animation: "pacingBreath 3.4s ease-in-out infinite",
        }}
      />

      <div className="relative flex items-center gap-2.5">
        <span className="relative grid h-6 w-6 shrink-0 place-items-center">
          <span
            className="absolute inset-0 rounded-full"
            style={{ background: `${color}26`, border: `1px solid ${color}55` }}
          />
          <span className="text-[10px] font-bold leading-none" style={{ color }}>
            II
          </span>
        </span>

        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span
              className="text-[10.5px] font-semibold uppercase tracking-[0.11em]"
              style={{ color }}
            >
              Paused · human pacing
            </span>
            <span className="truncate text-[10px] text-muted-dim/80">
              waiting before the next lead
            </span>
          </div>

          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-ink-700/80">
            <div
              className="h-full rounded-full transition-[width] duration-1000 ease-linear"
              style={{
                width: `${left * 100}%`,
                background: `linear-gradient(90deg, ${color}cc, ${color}66)`,
                boxShadow: `0 0 10px ${color}88`,
              }}
            />
          </div>
        </div>

        <div className="shrink-0 text-right">
          <div className="font-mono text-[15px] font-semibold leading-none" style={{ color }}>
            {countdown}
          </div>
          <div className="mt-0.5 text-[8.5px] uppercase tracking-[0.14em] text-muted-dim/70">
            to resume
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* StageRail — 3D perspective pipeline with lifting active node        */
/* ------------------------------------------------------------------ */
export type StageState = "done" | "active" | "pending" | "failed" | "warn";

export function StageRail({
  stages,
  compact,
  paused,
  holdText,
}: {
  stages: { key: string; label: string; state: StageState }[];
  compact?: boolean;
  /** When set, the rail renders as held: no pulsing node, no sweep. */
  paused?: boolean;
  /** Extra line shown under the stages while paused (e.g. the countdown). */
  holdText?: string;
}) {
  const doneCount = stages.filter((s) => s.state === "done").length;
  const moving = !paused;

  return (
    <div
      className="relative w-full overflow-hidden rounded-xl border hairline bg-gradient-to-b from-ink-850/80 to-ink-900/60 px-3 pb-2 pt-3"
      style={{ perspective: "900px" }}
    >
      {/* drifting grid floor */}
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.35]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(110,139,255,0.10) 1px, transparent 1px), linear-gradient(90deg, rgba(110,139,255,0.10) 1px, transparent 1px)",
          backgroundSize: "26px 26px",
          transform: "rotateX(58deg) translateY(34%) scale(1.5)",
          transformOrigin: "center bottom",
          animation: "gridDrift 18s linear infinite",
          maskImage: "linear-gradient(to top, rgba(0,0,0,0.9), transparent 75%)",
          WebkitMaskImage: "linear-gradient(to top, rgba(0,0,0,0.9), transparent 75%)",
        }}
      />

      <div
        className="relative flex items-end justify-between gap-1"
        style={{ transformStyle: "preserve-3d" }}
      >
        {stages.map((s, i) => {
          const isHeld = s.state === "active" && !moving;
          const isActive = s.state === "active" && moving;
          const isDone = s.state === "done";
          const isFailed = s.state === "failed";
          const isWarn = s.state === "warn" || isHeld;
          const color = isFailed
            ? "#F87171"
            : isWarn
              ? "#F5B942"
              : isDone
                ? "#35D399"
                : isActive
                  ? "#6E8BFF"
                  : "#2E3342";

          return (
            <div key={s.key} className="relative flex flex-1 flex-col items-center">
              {/* connector */}
              {i > 0 && (
                <div className="absolute right-1/2 top-[15px] -z-0 h-[2px] w-full overflow-hidden bg-ink-700">
                  <div
                    className="h-full transition-all duration-700"
                    style={{
                      width: isDone || isActive ? "100%" : "0%",
                      background: `linear-gradient(90deg, ${color}, ${color}66)`,
                      boxShadow: `0 0 8px ${color}99`,
                    }}
                  />
                  {(isDone || isActive) && (
                    <span
                      className="absolute top-0 h-full w-6 animate-sweep bg-white/25 blur-[1px]"
                      style={{ animationDuration: isActive ? "1.4s" : "3s" }}
                    />
                  )}
                </div>
              )}

              {/* node */}
              <div
                className="relative z-10 grid place-items-center transition-all duration-500"
                style={{
                  width: compact ? 30 : 34,
                  height: compact ? 30 : 34,
                  transformStyle: "preserve-3d",
                  transform: isActive
                    ? "translateZ(34px) translateY(-5px) scale(1.08)"
                    : isHeld
                      ? "translateZ(16px) scale(0.97)"
                      : isDone
                        ? "translateZ(12px)"
                        : "translateZ(0)",
                }}
              >
                {isActive && (
                  <>
                    <span
                      className="absolute inset-0 rounded-full animate-ping"
                      style={{ border: `1.5px solid ${color}`, opacity: 0.5 }}
                    />
                    <span className="absolute -inset-2 rounded-full blur-md" style={{ background: `${color}33` }} />
                  </>
                )}
                {isHeld && (
                  <span
                    className="absolute -inset-1.5 rounded-full border border-dashed"
                    style={{ borderColor: `${color}77` }}
                  />
                )}
                <div
                  className={cn(
                    "grid h-full w-full place-items-center rounded-full border text-[11px] font-semibold transition-all duration-500",
                    isActive && "animate-float",
                  )}
                  style={{
                    borderColor: isHeld ? `${color}99` : `${color}${isActive || isDone ? "cc" : "55"}`,
                    background:
                      isActive || isDone
                        ? `radial-gradient(circle at 34% 28%, ${color}44, rgba(11,12,16,0.94) 76%)`
                        : isHeld
                          ? `radial-gradient(circle at 34% 28%, ${color}22, rgba(11,12,16,0.94) 76%)`
                          : "rgba(18,20,26,0.9)",
                    boxShadow:
                      isActive || isDone
                        ? `0 0 16px -2px ${color}88, inset 0 1px 0 rgba(255,255,255,0.12)`
                        : "inset 0 1px 0 rgba(255,255,255,0.04)",
                    color: isActive || isHeld || isDone || isFailed || isWarn ? color : "#616779",
                  }}
                >
                  {isDone ? "✓" : isFailed ? "✕" : isHeld ? "II" : i + 1}
                </div>
              </div>

              <div
                className={cn(
                  "mt-1.5 text-center text-[9.5px] font-medium uppercase tracking-[0.06em] transition-colors duration-500",
                  isActive ? "text-[#DCE3FF]" : isDone ? "text-ok/80" : "text-muted-dim/70",
                )}
              >
                {s.label}
              </div>
            </div>
          );
        })}
      </div>

      <div className="relative mt-1 flex items-center justify-center gap-2 text-[10px] text-muted-dim/70">
        {paused ? (
          <>
            <span className="inline-flex items-center gap-1 font-semibold uppercase tracking-[0.1em] text-[#F5B942]">
              <span className="inline-block h-1.5 w-1.5 rounded-full bg-[#F5B942]" />
              held · human pacing
            </span>
            {holdText && (
              <span className="font-mono tabular-nums text-[#F5B942]/90">{holdText}</span>
            )}
            <span className="font-mono">
              {doneCount}/{stages.length} stages complete
            </span>
          </>
        ) : (
          <>
            <span className="font-mono">{doneCount}/{stages.length}</span>
            <span>stages complete</span>
          </>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* SegBar — segmented bar with traveling light                         */
/* ------------------------------------------------------------------ */
export function SegBar({
  value,
  total,
  live,
  height = 8,
  tone = "accent",
}: {
  value: number;
  total: number;
  live?: boolean;
  height?: number;
  tone?: "accent" | "ok" | "warn" | "bad";
}) {
  const pct = total > 0 ? Math.max(0, Math.min(1, value / total)) : 0;
  const color =
    tone === "bad" ? "#F87171" : tone === "warn" ? "#F5B942" : tone === "ok" ? "#35D399" : "#6E8BFF";

  return (
    <div
      className="relative w-full overflow-hidden rounded-full bg-ink-700/70"
      style={{ height }}
    >
      <div
        className="relative h-full rounded-full transition-all duration-700 ease-out"
        style={{
          width: `${pct * 100}%`,
          background: `linear-gradient(90deg, ${color}aa, ${color})`,
          boxShadow: `0 0 12px -2px ${color}cc`,
        }}
      >
        {live && (
          <span className="absolute inset-y-0 w-10 animate-sweep bg-white/35 blur-[2px]" />
        )}
      </div>
      {live && (
        <span
          className="absolute top-0 h-full w-6 animate-sweep bg-white/10"
          style={{ animationDuration: "2.8s" }}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* StagePips — per-lead micro pipeline                                 */
/* ------------------------------------------------------------------ */
export function StagePips({
  steps,
}: {
  steps: { key: string; state: StageState }[];
}) {
  return (
    <div className="flex items-center gap-1">
      {steps.map((s, i) => {
        const color =
          s.state === "failed"
            ? "#F87171"
            : s.state === "warn"
              ? "#F5B942"
              : s.state === "done"
                ? "#35D399"
                : s.state === "active"
                  ? "#6E8BFF"
                  : "#2E3342";
        return (
          <span key={`${s.key}-${i}`} className="relative flex items-center">
            <span
              className={cn(
                "h-1.5 rounded-full transition-all duration-500",
                s.state === "active" && "animate-pulseDot",
              )}
              style={{
                width: s.state === "active" ? 20 : 12,
                background: color,
                boxShadow: s.state === "active" || s.state === "done" ? `0 0 7px ${color}aa` : "none",
              }}
            />
          </span>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* ScanLine — animated scanning indicator for "searching" states       */
/* ------------------------------------------------------------------ */
export function ScanLine({ active, label }: { active: boolean; label?: string }) {
  if (!active) return null;
  return (
    <div className="relative mt-2 h-[2px] w-full overflow-hidden rounded-full bg-ink-700">
      <div className="absolute inset-y-0 w-1/3 animate-sweep bg-gradient-to-r from-transparent via-accent to-transparent" />
      {label && (
        <span className="absolute -top-5 right-0 font-mono text-[10px] text-accent-soft/80">{label}</span>
      )}
    </div>
  );
}
