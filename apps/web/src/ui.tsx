import clsx from "clsx";
import type { ReactNode } from "react";

export const cn = clsx;

/* ------------------------------------------------------------------ icons */
type IconProps = { className?: string };
const svg = (children: ReactNode) =>
  function Icon({ className }: IconProps) {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth={1.6}
        strokeLinecap="round"
        strokeLinejoin="round"
        className={cn("h-[18px] w-[18px]", className)}
        aria-hidden
      >
        {children}
      </svg>
    );
  };

export const Icons = {
  grid: svg(
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>,
  ),
  rocket: svg(
    <>
      <path d="M4.5 16.5c-1.5 1.26-2 4-2 4s2.74-.5 4-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91 0Z" />
      <path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2Z" />
      <path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0" />
      <path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5" />
    </>,
  ),
  activity: svg(<path d="M22 12h-4l-3 9L9 3l-3 9H2" />),
  users: svg(
    <>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
    </>,
  ),
  file: svg(
    <>
      <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" />
      <path d="M14 2v5h5M8 13h8M8 17h5" />
    </>,
  ),
  settings: svg(
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.6 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.6 1.65 1.65 0 0 0 10 3.09V3a2 2 0 1 1 4 0v.09A1.65 1.65 0 0 0 15 4.6a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9c.14.37.4.7.73.94.36.25.78.38 1.21.37H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
    </>,
  ),
  play: svg(<path d="m5 3 14 9-14 9V3Z" />),
  browser: svg(
    <>
      <rect x="2.5" y="4" width="19" height="16" rx="2.5" />
      <path d="M2.5 9h19" />
      <circle cx="6" cy="6.5" r="0.6" />
      <circle cx="8.4" cy="6.5" r="0.6" />
    </>,
  ),
  pause: svg(
    <>
      <rect x="6" y="4" width="4" height="16" rx="1" />
      <rect x="14" y="4" width="4" height="16" rx="1" />
    </>,
  ),
  stop: svg(<rect x="5" y="5" width="14" height="14" rx="2" />),
  check: svg(<path d="M20 6 9 17l-5-5" />),
  x: svg(<path d="M18 6 6 18M6 6l12 12" />),
  alert: svg(
    <>
      <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0Z" />
      <path d="M12 9v4M12 17h.01" />
    </>,
  ),
  chevron: svg(<path d="m9 18 6-6-6-6" />),
  search: svg(
    <>
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.3-4.3" />
    </>,
  ),
  refresh: svg(
    <>
      <path d="M21 12a9 9 0 1 1-3-6.7L21 8" />
      <path d="M21 3v5h-5" />
    </>,
  ),
  external: svg(
    <>
      <path d="M15 3h6v6M10 14 21 3" />
      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
    </>,
  ),
  shield: svg(
    <>
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
      <path d="m9 12 2 2 4-4" />
    </>,
  ),
  clock: svg(
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>,
  ),
  zap: svg(<path d="M13 2 3 14h7l-1 8 10-12h-7l1-8Z" />),
  copy: svg(
    <>
      <rect x="9" y="9" width="12" height="12" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </>,
  ),
  plus: svg(<path d="M12 5v14M5 12h14" />),
  trash: svg(
    <>
      <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M10 11v6M14 11v6" />
    </>,
  ),
  download: svg(
    <>
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <path d="M7 10l5 5 5-5M12 15V3" />
    </>,
  ),
  target: svg(
    <>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="5" />
      <circle cx="12" cy="12" r="1" />
    </>,
  ),
  camera: svg(
    <>
      <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2Z" />
      <circle cx="12" cy="13" r="4" />
    </>,
  ),
  message: svg(<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2Z" />),
  sparkle: svg(
    <path d="M12 3v4M12 17v4M3 12h4M17 12h4M6.3 6.3l2.8 2.8M14.9 14.9l2.8 2.8M17.7 6.3l-2.8 2.8M9.1 14.9l-2.8 2.8" />,
  ),
  lock: svg(
    <>
      <rect x="4" y="10" width="16" height="11" rx="2.5" />
      <path d="M8 10V7a4 4 0 0 1 8 0v3" />
      <path d="M12 15v2" />
    </>,
  ),
  user: svg(
    <>
      <circle cx="12" cy="8" r="3.6" />
      <path d="M4.5 20.5a7.5 7.5 0 0 1 15 0" />
    </>,
  ),
  eye: svg(
    <>
      <path d="M2.2 12S5.6 5.8 12 5.8 21.8 12 21.8 12 18.4 18.2 12 18.2 2.2 12 2.2 12Z" />
      <circle cx="12" cy="12" r="3" />
    </>,
  ),
  eyeOff: svg(
    <>
      <path d="M10.6 6.1A8.9 8.9 0 0 1 12 6c6.4 0 9.8 6 9.8 6a17 17 0 0 1-2.7 3.5" />
      <path d="M6.4 7.9A17.4 17.4 0 0 0 2.2 12s3.4 6 9.8 6a9 9 0 0 0 3.9-.9" />
      <path d="m2.5 2.5 19 19" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
    </>,
  ),
  logout: svg(
    <>
      <path d="M9 21H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3" />
      <path d="m16 17 5-5-5-5" />
      <path d="M21 12H9" />
    </>,
  ),
};

/* ----------------------------------------------------------------- panels */
export function Panel({
  children,
  className,
  flat,
}: {
  children: ReactNode;
  className?: string;
  flat?: boolean;
}) {
  return <div className={cn(flat ? "panel-flat" : "panel", className)}>{children}</div>;
}

export function PanelHead({
  title,
  hint,
  right,
  icon,
}: {
  title: string;
  hint?: string;
  right?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b hairline px-4 py-3">
      <div className="flex items-center gap-2.5">
        {icon && <span className="text-muted">{icon}</span>}
        <div>
          <h3 className="text-[13.5px] font-semibold tracking-tight text-[#E9EBF2]">{title}</h3>
          {hint && <p className="mt-0.5 text-[12px] text-muted-dim">{hint}</p>}
        </div>
      </div>
      {right}
    </div>
  );
}

/* ----------------------------------------------------------------- badges */
const badgeTones: Record<string, string> = {
  ok: "border-ok/25 bg-ok/10 text-ok",
  warn: "border-warn/25 bg-warn/10 text-warn",
  bad: "border-bad/25 bg-bad/10 text-bad",
  accent: "border-accent/25 bg-accent/10 text-accent-soft",
  muted: "border-ink-500 bg-ink-700/50 text-muted",
  neutral: "border-ink-600 bg-ink-800 text-[#C6CBD9]",
};

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: keyof typeof badgeTones | string;
  className?: string;
}) {
  return (
    <span className={cn("chip", badgeTones[tone] ?? badgeTones.neutral, className)}>
      {children}
    </span>
  );
}

export function statusTone(status: string): string {
  const s = status.toLowerCase();
  if (["sent", "completed", "qualified", "ok", "clean", "dry_run", "booked", "interested"].includes(s)) return "ok";
  if (["running", "searching", "started", "compose", "discovered", "drafted", "awaiting_reply", "contacted"].includes(s))
    return "accent";
  if (["skipped", "unsure", "contacted_prior", "dragging", "paused", "completed_partial", "flagged", "skipped_has_website"].includes(s))
    return "warn";
  if (["failed", "disqualified", "aborted", "blocked", "not_interested"].includes(s)) return "bad";
  return "muted";
}

export function Dot({ tone = "muted", pulse }: { tone?: string; pulse?: boolean }) {
  const map: Record<string, string> = {
    ok: "bg-ok",
    warn: "bg-warn",
    bad: "bg-bad",
    accent: "bg-accent",
    muted: "bg-muted-dim",
  };
  return (
    <span
      className={cn("inline-block h-1.5 w-1.5 rounded-full", map[tone] ?? map.muted, pulse && "animate-pulseDot")}
    />
  );
}

/* ----------------------------------------------------------------- fields */
export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <p className="mt-1.5 text-[11.5px] leading-relaxed text-muted-dim">{hint}</p>}
    </label>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  desc,
  tone = "accent",
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  desc?: string;
  tone?: "accent" | "bad";
}) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className="flex w-full items-start justify-between gap-4 rounded-xl border hairline bg-ink-850/60 px-3.5 py-3 text-left transition hover:border-ink-500"
    >
      <span>
        <span className="block text-[13px] font-medium text-[#E4E7EF]">{label}</span>
        {desc && <span className="mt-0.5 block text-[11.5px] leading-relaxed text-muted-dim">{desc}</span>}
      </span>
      <span
        className={cn(
          "mt-0.5 flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition",
          checked ? (tone === "bad" ? "bg-bad" : "bg-accent") : "bg-ink-600",
        )}
      >
        <span
          className={cn(
            "h-4 w-4 rounded-full bg-white shadow transition-transform",
            checked ? "translate-x-4" : "translate-x-0",
          )}
        />
      </span>
    </button>
  );
}

export function ProgressRing({
  value,
  max,
  size = 44,
  stroke = 4,
  label,
}: {
  value: number;
  max: number;
  size?: number;
  stroke?: number;
  label?: string;
}) {
  const pct = max <= 0 ? 0 : Math.min(1, value / max);
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#232734" strokeWidth={stroke} />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          stroke={pct >= 1 ? "#F5B942" : "#6E8BFF"}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - pct)}
          style={{ transition: "stroke-dashoffset 0.5s ease" }}
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-[10.5px] font-semibold text-[#DCE0EA]">
        {label ?? `${value}/${max}`}
      </div>
    </div>
  );
}

export function Stat({
  label,
  value,
  sub,
  icon,
  tone = "accent",
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  icon?: ReactNode;
  tone?: string;
}) {
  const toneMap: Record<string, string> = {
    accent: "text-accent-soft bg-accent/10 border-accent/20",
    ok: "text-ok bg-ok/10 border-ok/20",
    warn: "text-warn bg-warn/10 border-warn/20",
    bad: "text-bad bg-bad/10 border-bad/20",
    muted: "text-muted bg-ink-700/60 border-ink-600",
  };
  return (
    <div className="panel animate-fadeUp p-4">
      <div className="flex items-start justify-between">
        <span className="label">{label}</span>
        {icon && (
          <span className={cn("flex h-7 w-7 items-center justify-center rounded-lg border", toneMap[tone])}>
            {icon}
          </span>
        )}
      </div>
      <div className="mt-2.5 flex items-baseline gap-2">
        <span className="text-[26px] font-semibold leading-none tracking-tight">{value}</span>
        {sub && <span className="text-[11.5px] text-muted-dim">{sub}</span>}
      </div>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <svg
      className={cn("h-4 w-4 animate-spin text-accent", className)}
      viewBox="0 0 24 24"
      fill="none"
    >
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeOpacity="0.2" strokeWidth="3" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function Empty({ title, hint, icon }: { title: string; hint?: string; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl border hairline bg-ink-800 text-muted">
        {icon ?? <Icons.sparkle />}
      </div>
      <p className="text-[13.5px] font-medium text-[#D6DAE6]">{title}</p>
      {hint && <p className="mt-1 max-w-sm text-[12px] leading-relaxed text-muted-dim">{hint}</p>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("skel", className)} />;
}
