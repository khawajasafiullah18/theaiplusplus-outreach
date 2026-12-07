import { useEffect, useRef, useState } from "react";
import { useAuth } from "../lib/auth";
import { Icons, Spinner, cn } from "../ui";

/**
 * Operator sign-in.
 *
 * Same visual language as the dashboard: ink background, drifting grid, aurora
 * bloom, the accent gradient mark. The animated rings echo the run "orb" so the
 * login reads as the front door of the same product rather than a bolt-on.
 */
export default function Login() {
  const { login, configured } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [reveal, setReveal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [shake, setShake] = useState(false);
  const userRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    userRef.current?.focus();
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);
    try {
      await login(username.trim(), password);
    } catch (err) {
      const message = (err as Error).message || "Sign in failed.";
      setError(message);
      setShake(true);
      window.setTimeout(() => setShake(false), 420);
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-ink-900 px-4 py-10">
      {/* background: drifting grid + soft aurora, same as the app shell */}
      <div className="pointer-events-none absolute inset-0 grid-bg opacity-70" />
      <div className="pointer-events-none absolute -left-40 top-[-10%] h-[520px] w-[520px] rounded-full bg-accent/[0.11] blur-[120px]" />
      <div className="pointer-events-none absolute -right-32 bottom-[-15%] h-[460px] w-[460px] rounded-full bg-ok/[0.06] blur-[120px]" />
      <div className="pointer-events-none absolute right-[18%] top-[12%] h-[320px] w-[320px] rounded-full bg-[#DD2A7B]/[0.05] blur-[110px]" />

      <div className="relative z-10 w-full max-w-[420px] animate-rise">
        {/* mark + wordmark */}
        <div className="mb-7 flex flex-col items-center text-center">
          <div className="relative mb-5 h-[76px] w-[76px]" style={{ perspective: "600px" }}>
            <div className="absolute inset-0 rounded-full bg-accent/30 blur-2xl animate-glowPulse" />
            <div
              className="absolute inset-0 rounded-full border border-accent/25"
              style={{ transform: "rotateX(68deg)", animation: "spinRing 12s linear infinite" }}
            />
            <div
              className="absolute inset-2 rounded-full border border-dashed border-white/10"
              style={{
                transform: "rotateX(68deg) rotateZ(30deg)",
                animation: "counterSpin 16s linear infinite",
              }}
            />
            <div className="absolute inset-0 grid place-items-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-[15px] bg-gradient-to-br from-accent to-[#8A5CFF] text-white shadow-orb">
                <Icons.target className="h-[22px] w-[22px]" />
              </span>
            </div>
          </div>
          <h1 className="bg-gradient-to-r from-[#F3F5FA] to-[#A9B2CC] bg-clip-text text-[24px] font-semibold tracking-tight text-transparent">
            Outreach Control
          </h1>
          <p className="mt-1.5 text-[12.5px] text-muted-dim">
            Instagram outreach · operator sign in
          </p>
        </div>

        {/* card */}
        <form
          onSubmit={submit}
          className={cn(
            "panel relative overflow-hidden p-6 shadow-lift",
            shake && "animate-shake",
          )}
        >
          <div className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-accent/50 to-transparent" />

          {!configured && (
            <div className="mb-4 flex items-start gap-2.5 rounded-xl border border-warn/30 bg-warn/10 p-3 text-[12px] leading-relaxed text-warn">
              <Icons.alert className="mt-px h-4 w-4 shrink-0" />
              <span>
                No password is configured on the server. Set{" "}
                <code className="rounded bg-black/30 px-1 py-0.5 font-mono text-[11px]">
                  AUTH_PASSWORD_HASH
                </code>{" "}
                in <code className="font-mono text-[11px]">.env</code> and restart.
              </span>
            </div>
          )}

          <div className="space-y-4">
            <label className="block">
              <span className="label mb-1.5 block">Username</span>
              <div className="group relative">
                <Icons.user className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-dim transition group-focus-within:text-accent-soft" />
                <input
                  ref={userRef}
                  className="input !pl-9"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder="usama"
                  required
                />
              </div>
            </label>

            <label className="block">
              <span className="label mb-1.5 block">Password</span>
              <div className="group relative">
                <Icons.lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-dim transition group-focus-within:text-accent-soft" />
                <input
                  className="input !px-9"
                  type={reveal ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete="current-password"
                  placeholder="••••••••••••"
                  required
                />
                <button
                  type="button"
                  onClick={() => setReveal((v) => !v)}
                  className="absolute right-2 top-1/2 grid h-7 w-7 -translate-y-1/2 place-items-center rounded-lg text-muted-dim transition hover:bg-ink-700 hover:text-muted"
                  aria-label={reveal ? "Hide password" : "Show password"}
                  tabIndex={-1}
                >
                  {reveal ? (
                    <Icons.eyeOff className="h-4 w-4" />
                  ) : (
                    <Icons.eye className="h-4 w-4" />
                  )}
                </button>
              </div>
            </label>
          </div>

          {error && (
            <p
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-xl border border-bad/30 bg-bad/10 px-3 py-2 text-[12.5px] leading-relaxed text-bad"
            >
              <Icons.alert className="mt-px h-4 w-4 shrink-0" />
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={busy || !username || !password}
            className="btn-primary mt-5 w-full !py-2.5"
          >
            {busy ? (
              <>
                <Spinner /> Signing in…
              </>
            ) : (
              <>
                <Icons.lock className="h-4 w-4" /> Sign in
              </>
            )}
          </button>

          <div className="mt-4 flex items-center gap-2 text-[11px] text-muted-dim">
            <Icons.shield className="h-3.5 w-3.5 shrink-0" />
            <span>
              Session is held in an HttpOnly cookie and expires automatically.
            </span>
          </div>
        </form>

        <p className="mt-6 text-center text-[11px] text-muted-dim/80">
          Dry-run by default · every send needs an explicit opt-in
        </p>
      </div>
    </div>
  );
}
