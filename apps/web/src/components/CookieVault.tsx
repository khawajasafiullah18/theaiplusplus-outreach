import { useEffect, useState } from "react";
import {
  api,
  artifactUrl,
  type CookieStatus,
  type CookieValidation,
  type CookieVerify,
} from "../lib/api";
import { Badge, cn, Dot, Icons, Panel, PanelHead, Spinner } from "../ui";

const SAMPLE = `[
  { "name": "sessionid", "value": "…", "domain": ".instagram.com", "path": "/", "secure": true }
]`;

export default function CookieVault() {
  const [status, setStatus] = useState<CookieStatus | null>(null);
  const [raw, setRaw] = useState("");
  const [check, setCheck] = useState<CookieValidation | null>(null);
  const [verify, setVerify] = useState<CookieVerify | null>(null);
  const [busy, setBusy] = useState<"validate" | "import" | "clear" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const refresh = async () => {
    try {
      setStatus(await api.cookies());
    } catch (e) {
      setError((e as Error).message);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  async function validate() {
    setBusy("validate");
    setError(null);
    setVerify(null);
    try {
      setCheck(await api.validateCookies(raw));
    } catch (e) {
      setCheck(null);
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function importCookies() {
    setBusy("import");
    setError(null);
    try {
      const r = await api.importCookies(raw);
      setCheck(r);
      setVerify(r.verified);
      setStatus(r.status);
      setRaw("");
      setExpanded(true);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function clear() {
    setBusy("clear");
    try {
      await api.deleteCookies();
      setCheck(null);
      setVerify(null);
      await refresh();
    } finally {
      setBusy(null);
    }
  }

  const sessionOk = status?.has_session && !status.error;

  return (
    <Panel>
      <PanelHead
        title="Instagram session cookies"
        icon={<Icons.shield />}
        right={
          status?.present ? (
            <Badge tone={sessionOk ? "ok" : "warn"}>
              <Dot tone={sessionOk ? "ok" : "warn"} />
              {status.count} stored
            </Badge>
          ) : (
            <Badge tone="muted">
              <Dot tone="muted" /> none
            </Badge>
          )
        }
      />

      <div className="space-y-3.5 p-4">
        {/* current state */}
        {status?.present && (
          <div className="rounded-xl border hairline bg-ink-850/60 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={status.has_session ? "ok" : "bad"}>
                {status.has_session ? "sessionid present" : "no sessionid"}
              </Badge>
              {status.saved_at && (
                <span className="text-[11px] text-muted-dim">
                  imported {new Date(status.saved_at).toLocaleString()}
                </span>
              )}
              {(status.missing_recommended?.length ?? 0) > 0 && (
                <Badge tone="warn">
                  missing {status.missing_recommended!.join(", ")}
                </Badge>
              )}
              <button
                className="btn-ghost ml-auto !px-2 !py-1 !text-[11px]"
                onClick={() => setExpanded((v) => !v)}
              >
                {expanded ? "Hide" : "Show"} cookies
              </button>
              <button
                className="btn-danger !px-2 !py-1 !text-[11px]"
                onClick={clear}
                disabled={busy === "clear"}
              >
                {busy === "clear" ? <Spinner className="h-3 w-3" /> : <Icons.trash className="h-3 w-3" />}
                Clear
              </button>
            </div>

            {expanded && (
              <div className="mt-2.5 overflow-hidden rounded-lg border hairline">
                <table className="w-full text-left text-[11px]">
                  <thead className="bg-ink-800/70 text-[10px] uppercase tracking-[0.07em] text-muted-dim">
                    <tr>
                      <th className="px-2.5 py-1.5 font-medium">Name</th>
                      <th className="px-2.5 py-1.5 font-medium">Value</th>
                      <th className="px-2.5 py-1.5 font-medium">Flags</th>
                      <th className="px-2.5 py-1.5 font-medium">Expires</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ink-600/40">
                    {status.cookies.map((c) => (
                      <tr key={`${c.name}-${c.path}`} className={cn(c.expired && "opacity-45")}>
                        <td className="px-2.5 py-1.5 font-mono text-[10.5px] text-[#D6DAE6]">
                          {c.name}
                        </td>
                        <td className="px-2.5 py-1.5 font-mono text-[10px] text-muted-dim">
                          {c.preview}
                        </td>
                        <td className="px-2.5 py-1.5">
                          <span className="flex gap-1">
                            {c.httpOnly && <Badge tone="muted">http</Badge>}
                            {c.secure && <Badge tone="muted">sec</Badge>}
                            <Badge tone="muted">{c.sameSite}</Badge>
                          </span>
                        </td>
                        <td className="px-2.5 py-1.5 text-[10px] text-muted-dim">
                          {c.expired ? <span className="text-bad">expired</span> : c.expires ?? "session"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* paste box */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="label">Paste cookies</span>
            <span className="text-[10.5px] text-muted-dim">
              JSON · cookies.txt · raw Cookie header
            </span>
          </div>
          <textarea
            className="input min-h-[120px] resize-y font-mono text-[11.5px] leading-relaxed"
            placeholder={SAMPLE}
            value={raw}
            onChange={(e) => {
              setRaw(e.target.value);
              setCheck(null);
              setVerify(null);
              setError(null);
            }}
            spellCheck={false}
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-ghost" onClick={validate} disabled={!raw.trim() || busy !== null}>
            {busy === "validate" ? <Spinner className="h-3.5 w-3.5" /> : <Icons.check className="h-3.5 w-3.5" />}
            Validate
          </button>
          <button
            className="btn-primary"
            onClick={importCookies}
            disabled={!raw.trim() || busy !== null || (check !== null && check.count === 0)}
          >
            {busy === "import" ? <Spinner className="h-3.5 w-3.5" /> : <Icons.download className="h-3.5 w-3.5" />}
            Import & verify
          </button>
          {raw && (
            <button className="btn-ghost !text-[11.5px]" onClick={() => setRaw("")}>
              Clear field
            </button>
          )}
        </div>

        {/* errors */}
        {error && (
          <div className="flex items-start gap-2 rounded-lg border border-bad/25 bg-bad/10 p-2.5">
            <Icons.alert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bad" />
            <p className="break-words text-[11.5px] leading-relaxed text-bad/90">{error}</p>
          </div>
        )}

        {/* validation result */}
        {check && (
          <div className="rounded-xl border border-ok/20 bg-ok/[0.06] p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="ok">
                <Icons.check className="h-3 w-3" /> parsed {check.count} cookies
              </Badge>
              {check.expires_at && (
                <Badge tone="muted">sessionid valid to {check.expires_at}</Badge>
              )}
            </div>
            <p className="mt-1.5 font-mono text-[10.5px] leading-relaxed text-muted-dim">
              {check.names.join(", ")}
            </p>
            {check.warnings.length > 0 && (
              <ul className="mt-2 space-y-1">
                {check.warnings.map((w) => (
                  <li key={w} className="flex items-start gap-1.5 text-[11.5px] text-warn/90">
                    <Icons.alert className="mt-0.5 h-3 w-3 shrink-0" /> {w}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* verification result */}
        {verify && (
          <div
            className={cn(
              "rounded-xl border p-3",
              verify.logged_in
                ? "border-ok/25 bg-ok/[0.07]"
                : verify.checked
                  ? "border-warn/25 bg-warn/[0.07]"
                  : "border-ink-600 bg-ink-850/60",
            )}
          >
            <div className="flex items-center gap-2">
              <Dot tone={verify.logged_in ? "ok" : verify.checked ? "warn" : "muted"} />
              <span className="text-[12.5px] font-medium text-[#DFE3EC]">
                {verify.logged_in
                  ? `Browser session is live${verify.handle ? ` as @${verify.handle}` : ""}`
                  : verify.checked
                    ? "Cookies applied, but Instagram did not report a login"
                    : "Stored, but the browser check could not run"}
              </span>
              {typeof verify.applied === "number" && (
                <Badge tone="muted" className="ml-auto">
                  {verify.applied} applied
                </Badge>
              )}
            </div>
            {verify.error && (
              <p className="mt-1.5 text-[11.5px] leading-relaxed text-muted-dim">{verify.error}</p>
            )}
            {!verify.checked && !verify.error && (
              <p className="mt-1.5 text-[11.5px] leading-relaxed text-muted-dim">
                Start Chrome with remote debugging, then press Check on the session row below.
              </p>
            )}
            {verify.screenshot && (
              <img
                src={artifactUrl(verify.screenshot)}
                alt="verification screenshot"
                className="mt-2.5 max-h-44 w-full rounded-lg border border-ink-600 object-cover object-top"
              />
            )}
          </div>
        )}

        <p className="text-[11px] leading-relaxed text-muted-dim">
          Cookies are written to{" "}
          <code className="rounded bg-ink-800 px-1 py-0.5 font-mono text-[10.5px]">
            data/cookies.json
          </code>{" "}
          (gitignored) and pushed into your Chrome session at the start of every run. Values are
          redacted everywhere in the UI. Importing a session means anyone with that file can act as
          that account — clear it when you are done.
        </p>
      </div>
    </Panel>
  );
}
