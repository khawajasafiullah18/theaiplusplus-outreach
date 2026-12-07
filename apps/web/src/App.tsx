import { createContext, useContext, useEffect, useMemo, useState } from "react";
import {
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { api, fmt, type Health } from "./lib/api";
import Overview from "./pages/Overview";
import Launch from "./pages/Launch";
import RunLive from "./pages/RunLive";
import Leads from "./pages/Leads";
import Templates from "./pages/Templates";
import Settings from "./pages/Settings";
import { Badge, cn, Dot, Icons, ProgressRing, Spinner } from "./ui";

const HealthCtx = createContext<Health | null>(null);
export const useHealth = () => useContext(HealthCtx);

const NAV = [
  { to: "/", label: "Overview", icon: Icons.grid, end: true },
  { to: "/launch", label: "Launch run", icon: Icons.rocket },
  { to: "/leads", label: "Leads", icon: Icons.users },
  { to: "/templates", label: "Templates", icon: Icons.file },
  { to: "/settings", label: "Settings", icon: Icons.settings },
];

const TITLES: Record<string, string> = {
  "/": "Overview",
  "/launch": "Launch a run",
  "/leads": "Leads",
  "/templates": "Message templates",
  "/settings": "Settings",
};

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);
  const location = useLocation();

  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const h = await api.health();
        if (!cancelled) {
          setHealth(h);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    };
    poll();
    const t = setInterval(poll, 5000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);

  const title = useMemo(() => {
    if (location.pathname.startsWith("/runs/")) return "Live run";
    return TITLES[location.pathname] ?? "Outreach Control";
  }, [location.pathname]);

  return (
    <HealthCtx.Provider value={health}>
      <div className="flex h-full min-h-screen bg-ink-900">
        <Sidebar health={health} />

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-[62px] shrink-0 items-center gap-4 border-b hairline bg-ink-900/85 px-6 backdrop-blur-xl">
            {health?.run.active && (
              <div className="pointer-events-none absolute inset-x-0 bottom-0 h-[2px] overflow-hidden">
                <div className="h-full w-1/3 animate-sweep bg-gradient-to-r from-transparent via-accent to-transparent" />
              </div>
            )}
            <div className="min-w-0">
              <h1 className="truncate text-[15px] font-semibold tracking-tight text-[#EDEFF5]">
                {title}
              </h1>
              <p className="text-[11.5px] text-muted-dim">
                {health
                  ? `${health.guardrails.sent_today} of ${health.guardrails.daily_cap} DMs used today`
                  : "connecting…"}
              </p>
            </div>

            <div className="ml-auto flex items-center gap-2.5">
              {error && (
                <Badge tone="bad" className="hidden md:inline-flex">
                  <Icons.alert className="h-3.5 w-3.5" /> API offline
                </Badge>
              )}

              {health?.guardrails.dry_run && (
                <Badge tone="warn" className="hidden sm:inline-flex">
                  <Icons.shield className="h-3.5 w-3.5" /> Dry run
                </Badge>
              )}
              {health?.guardrails.kill_switch && (
                <Badge tone="bad">
                  <Dot tone="bad" pulse /> Kill switch
                </Badge>
              )}

              <LivePill health={health} />

              {health && (
                <div className="hidden items-center gap-2 rounded-xl border hairline bg-ink-850 px-2 py-1.5 lg:flex">
                  <ProgressRing
                    value={health.guardrails.sent_today}
                    max={health.guardrails.daily_cap}
                    size={30}
                    stroke={3}
                    label=""
                  />
                  <span className="pr-1 text-[11px] text-muted-dim">
                    of {health.guardrails.daily_cap} today
                  </span>
                </div>
              )}

              <Link to="/launch" className="btn-primary">
                <Icons.play className="h-3.5 w-3.5" /> New run
              </Link>
              <div className="md:hidden">
                <ConnectButton compact />
              </div>
            </div>
          </header>

          <main className="grid-bg min-h-0 flex-1 overflow-y-auto px-6 py-6">
            <div className="mx-auto w-full max-w-[1360px]">
              <Routes>
                <Route path="/" element={<Overview />} />
                <Route path="/launch" element={<Launch />} />
                <Route path="/runs/:id" element={<RunLive />} />
                <Route path="/leads" element={<Leads />} />
                <Route path="/templates" element={<Templates />} />
                <Route path="/settings" element={<Settings />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </div>
          </main>
        </div>
      </div>
    </HealthCtx.Provider>
  );
}

/** One click replaces the manual "start Chrome, then start the server" steps. */
function ConnectButton({ compact = false }: { compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const health = useHealth();
  // Treat a live CDP probe as "already connected" so the button doesn't look
  // like the user still has to do something.
  const connected = Boolean(health?.browser?.connected);

  async function connect() {
    setBusy(true);
    setNote(null);
    try {
      const r = await api.launchBrowser();
      if (!r.ok) {
        setNote({ tone: "bad", text: r.message });
        return;
      }
      const s = await api.loginState();
      setNote(
        s.logged_in
          ? { tone: "ok", text: s.handle ? `Connected as @${s.handle}` : "Connected" }
          : { tone: "bad", text: "Sign in to Instagram in the window that opened." },
      );
    } catch (e) {
      setNote({ tone: "bad", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-1.5">
      <button
        className={cn(
          connected ? "btn-ghost w-full justify-center" : "btn-primary w-full justify-center",
          compact && "!px-2.5 !py-1.5 !text-[12px]",
        )}
        disabled={busy}
        onClick={connect}
        title={
          connected
            ? "The agent's browser is running — click to re-verify the Instagram session"
            : "Open the browser and connect your Instagram session"
        }
      >
        {busy ? <Spinner /> : <Icons.browser className={compact ? "h-3.5 w-3.5" : "h-4 w-4"} />}
        {busy ? "Connecting…" : connected ? "Browser connected" : "Connect browser"}
      </button>
      {note && (
        <p
          className={cn(
            "px-0.5 text-[10.5px] leading-relaxed",
            note.tone === "ok" ? "text-ok" : "text-bad/90",
          )}
        >
          {note.text}
        </p>
      )}
    </div>
  );
}

function LivePill({ health }: { health: Health | null }) {
  const active = health?.run.active;
  const runId = health?.run.run_id;
  if (active) {
    return (
      <Link
        to={runId ? `/runs/${runId}` : "/"}
        className="chip border-ok/30 bg-ok/10 text-ok hover:bg-ok/15"
      >
        <Dot tone="ok" pulse /> Run #{runId}
      </Link>
    );
  }
  return (
    <span className="chip border-ink-600 bg-ink-800 text-muted-dim">
      <Dot tone="muted" /> Idle
    </span>
  );
}

function Sidebar({ health }: { health: Health | null }) {
  return (
    <aside className="hidden w-[236px] shrink-0 flex-col border-r hairline bg-ink-850/70 px-3 py-4 md:flex">
      <Link to="/" className="mb-6 flex items-center gap-2.5 px-2">
        <span className="relative flex h-8 w-8 items-center justify-center rounded-[10px] bg-gradient-to-br from-accent to-[#8A5CFF] text-white shadow-glow">
          <Icons.target className="h-4 w-4" />
        </span>
        <span>
          <span className="block text-[13.5px] font-semibold leading-tight tracking-tight">
            Outreach Control
          </span>
          <span className="block text-[10.5px] uppercase tracking-[0.12em] text-muted-dim">
            instagram outreach
          </span>
        </span>
      </Link>

      <nav className="space-y-0.5">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              cn(
                "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition",
                isActive
                  ? "bg-ink-700/80 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.05)]"
                  : "text-muted hover:bg-ink-750/60 hover:text-[#D6DAE6]",
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon
                  className={cn(
                    "h-[17px] w-[17px] transition",
                    isActive ? "text-accent-soft" : "text-muted-dim group-hover:text-muted",
                  )}
                />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="mt-4 rounded-xl border hairline bg-ink-800/70 p-2.5">
        <ConnectButton />
      </div>

      <div className="mt-auto space-y-2 pt-6">
        <Link
          to="/settings"
          className="flex items-center gap-2 rounded-xl border hairline bg-ink-800/70 px-3 py-2.5 text-[12px] text-muted transition hover:border-ink-500 hover:text-[#D6DAE6]"
        >
          <Icons.settings className="h-[15px] w-[15px] text-muted-dim" />
          Settings
          <span className="ml-auto">
            <Dot tone={health?.guardrails.kill_switch ? "bad" : health ? "ok" : "muted"} />
          </span>
        </Link>
      </div>
    </aside>
  );
}

export { Spinner, fmt };
