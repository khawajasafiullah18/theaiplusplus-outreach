import { useEffect, useState } from "react";
import { useHealth } from "../App";
import CookieVault from "../components/CookieVault";
import { api, artifactUrl, type Icp } from "../lib/api";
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

type NumKey =
  | "daily_dm_cap"
  | "min_delay_minutes"
  | "max_delay_minutes"
  | "targets_per_run"
  | "max_posts_per_hashtag"
  | "seen_cooldown_days";

const NUM_FIELDS: { key: NumKey; label: string; hint: string; step?: number }[] = [
  { key: "daily_dm_cap", label: "Daily DM cap", hint: "Max DMs per day — a run is validated against it at start." },
  { key: "min_delay_minutes", label: "Min delay (min)", hint: "Default lower bound. Runs can override it on Launch." },
  { key: "max_delay_minutes", label: "Max delay (min)", hint: "Default upper bound. Runs can override it on Launch." },
  { key: "targets_per_run", label: "Default leads / run", hint: "Pre-filled on the launch page." },
  { key: "max_posts_per_hashtag", label: "Posts per hashtag", hint: "Scan depth before moving on." },
  { key: "seen_cooldown_days", label: "Dedupe cooldown (days)", hint: "Don't re-contact before this." },
];

export default function Settings() {
  const health = useHealth();
  const [form, setForm] = useState<Record<string, unknown> | null>(null);
  const [icp, setIcp] = useState<Icp | null>(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [session, setSession] = useState<{ ok: boolean; text: string; shot?: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [s, i] = await Promise.all([api.settings(), api.icp()]);
        setForm({ ...s.env });
        setIcp(i);
      } catch (e) {
        setMsg((e as Error).message);
      }
    })();
  }, []);

  const num = (k: string) => Number(form?.[k] ?? 0);
  const bool = (k: string) => Boolean(form?.[k]);

  async function saveSettings() {
    if (!form) return;
    setSaving(true);
    setMsg(null);
    try {
      const keys = [
        ...NUM_FIELDS.map((f) => f.key),
        "dry_run",
        "kill_switch",
        "llm_model",
      ];
      const values: Record<string, unknown> = {};
      keys.forEach((k) => (values[k] = form[k]));
      const r = await api.patchSettings(values);
      setForm({ ...r.env });
      setMsg("Settings saved.");
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setSaving(false);
      setTimeout(() => setMsg(null), 2600);
    }
  }

  async function saveIcp() {
    if (!icp) return;
    setSaving(true);
    try {
      await api.saveIcp(icp);
      setMsg("Offer + ICP saved to config/icp.yaml.");
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setSaving(false);
      setTimeout(() => setMsg(null), 2600);
    }
  }

  async function checkSession() {
    setBusy("session");
    try {
      const r = await api.loginState();
      setSession({
        ok: r.logged_in,
        text: r.logged_in
          ? `Signed in${r.handle ? ` as @${r.handle}` : ""}`
          : r.error ?? "Not signed in",
        shot: r.screenshot,
      });
    } finally {
      setBusy(null);
    }
  }

  async function resetSelectors() {
    setBusy("sel");
    try {
      await api.resetSelectors();
      setMsg("Cache cleared — the next run re-reads the page.");
    } finally {
      setBusy(null);
      setTimeout(() => setMsg(null), 2600);
    }
  }

  async function purge() {
    setBusy("purge");
    try {
      const r = await fetch("/api/system/purge-disqualified", { method: "POST" }).then((x) =>
        x.json(),
      );
      setMsg(`Removed ${r.deleted} disqualified leads.`);
    } finally {
      setBusy(null);
      setTimeout(() => setMsg(null), 2600);
    }
  }

  if (!form) {
    return (
      <div className="flex items-center gap-2 p-8 text-[12.5px] text-muted-dim">
        <Spinner /> Loading settings…
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      {/* guardrails */}
      <Panel>
        <PanelHead
          title="Guardrails"
          icon={<Icons.shield />}
          right={
            <button className="btn-primary !px-2.5 !py-1.5 text-[12px]" onClick={saveSettings} disabled={saving}>
              {saving ? <Spinner className="h-3.5 w-3.5" /> : <Icons.check className="h-3.5 w-3.5" />}
              Save
            </button>
          }
        />
        <div className="space-y-3 p-4">
          <div className="grid grid-cols-2 gap-3">
            {NUM_FIELDS.map((f) => (
              <Field key={f.key} label={f.label} hint={f.hint}>
                <input
                  type="number"
                  className="input"
                  value={num(f.key)}
                  onChange={(e) => setForm({ ...form, [f.key]: Number(e.target.value) })}
                />
              </Field>
            ))}
          </div>

          <Toggle
            label="Dry run"
            desc="Compose and log everything but never press send."
            checked={bool("dry_run")}
            onChange={(v) => setForm({ ...form, dry_run: v })}
          />
          <Toggle
            tone="bad"
            label="Kill switch"
            desc="Immediately blocks all live runs. Simulation still works."
            checked={bool("kill_switch")}
            onChange={(v) => setForm({ ...form, kill_switch: v })}
          />

          <div className="rounded-xl border hairline bg-ink-850/60 p-3">
            <p className="label mb-2">Current window</p>
            <p className="text-[12px] leading-relaxed text-muted">
              Max <span className="text-[#DFE3EC]">{num("daily_dm_cap")}</span> per day,
              waiting{" "}
              <span className="text-[#DFE3EC]">
                {num("min_delay_minutes")}–{num("max_delay_minutes")} min
              </span>{" "}
              between leads by default. A run that starts always finishes its
              leads; the daily cap is checked once when you launch it.
            </p>
          </div>
        </div>
      </Panel>

      {/* stack */}
      <div className="space-y-4">
        <Panel>
          <PanelHead title="Connection" icon={<Icons.zap />} />
          <div className="divide-y divide-ink-600/40">
            <Row label="Engine">
              <Badge tone={health?.llm.configured ? "ok" : "bad"}>
                <Dot tone={health?.llm.configured ? "ok" : "bad"} />
                {health?.llm.configured ? "ready" : "offline"}
              </Badge>
            </Row>
            <Row label="Browser">
              <Badge tone={health?.browser.connected ? "ok" : "muted"}>
                {health?.browser.connected ? "connected" : "not connected"}
              </Badge>
            </Row>
            <Row label="Instagram session">
              <div className="flex items-center gap-2">
                {session ? (
                  <Badge tone={session.ok ? "ok" : "bad"}>{session.text}</Badge>
                ) : (
                  <span className="text-[11.5px] text-muted-dim">not checked</span>
                )}
                <button className="btn-ghost !px-2 !py-1 !text-[11px]" onClick={checkSession}>
                  {busy === "session" ? <Spinner className="h-3 w-3" /> : <Icons.camera className="h-3 w-3" />}
                  Check
                </button>
              </div>
            </Row>
            <Row label="Selector cache">
              <button className="btn-ghost !px-2 !py-1 !text-[11px]" onClick={resetSelectors}>
                {busy === "sel" ? <Spinner className="h-3 w-3" /> : <Icons.refresh className="h-3 w-3" />}
                Reset
              </button>
            </Row>
            <Row label="Database">
              <Badge tone="muted">{health ? "local · ok" : "offline"}</Badge>
            </Row>
          </div>
          {session?.shot && (
            <div className="border-t hairline p-3">
              <img
                src={artifactUrl(session.shot)}
                alt="Instagram session"
                className="max-h-52 w-full rounded-lg border border-ink-600 object-cover object-top"
              />
            </div>
          )}
        </Panel>

        <Panel>
          <PanelHead title="Maintenance" icon={<Icons.trash />} />
          <div className="space-y-2 p-4">
            <button className="btn-ghost w-full justify-start" onClick={purge} disabled={busy === "purge"}>
              {busy === "purge" ? <Spinner className="h-3.5 w-3.5" /> : <Icons.trash className="h-3.5 w-3.5" />}
              Purge disqualified leads
            </button>
            <a href="/api/export/leads.csv" className="btn-ghost w-full justify-start">
              <Icons.download className="h-3.5 w-3.5" /> Export leads CSV
            </a>
          </div>
        </Panel>
      </div>

      <div className="xl:col-span-2">
        <CookieVault />
      </div>

      {/* offer + icp */}
      <Panel className="xl:col-span-2">
        <PanelHead
          title="Offer & ICP"
          icon={<Icons.target />}
          right={
            <button className="btn-primary !px-2.5 !py-1.5 text-[12px]" onClick={saveIcp} disabled={saving}>
              {saving ? <Spinner className="h-3.5 w-3.5" /> : <Icons.check className="h-3.5 w-3.5" />}
              Save ICP
            </button>
          }
        />
        {icp && (
          <div className="space-y-4 p-4">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              <Field label="Product name">
                <input
                  className="input"
                  value={icp.product.name}
                  onChange={(e) => setIcp({ ...icp, product: { ...icp.product, name: e.target.value } })}
                />
              </Field>
              <Field label="One-liner">
                <input
                  className="input"
                  value={icp.product.one_liner}
                  onChange={(e) =>
                    setIcp({ ...icp, product: { ...icp.product, one_liner: e.target.value } })
                  }
                />
              </Field>
              <Field label="Offer">
                <textarea
                  className="input min-h-[74px]"
                  value={icp.product.offer}
                  onChange={(e) => setIcp({ ...icp, product: { ...icp.product, offer: e.target.value } })}
                />
              </Field>
              <Field label="Proof">
                <textarea
                  className="input min-h-[74px]"
                  value={icp.product.proof}
                  onChange={(e) => setIcp({ ...icp, product: { ...icp.product, proof: e.target.value } })}
                />
              </Field>
              <Field label="Call to action">
                <input
                  className="input"
                  value={icp.product.cta}
                  onChange={(e) => setIcp({ ...icp, product: { ...icp.product, cta: e.target.value } })}
                />
              </Field>
              <Field label="Tone">
                <input
                  className="input"
                  value={icp.product.tone}
                  onChange={(e) => setIcp({ ...icp, product: { ...icp.product, tone: e.target.value } })}
                />
              </Field>
            </div>

            <Field label="Forbidden phrases">
              <input
                className="input"
                value={icp.product.forbidden.join(", ")}
                onChange={(e) =>
                  setIcp({
                    ...icp,
                    product: {
                      ...icp.product,
                      forbidden: e.target.value.split(",").map((x) => x.trim()).filter(Boolean),
                    },
                  })
                }
              />
            </Field>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
              <Field label="Min followers">
                <input
                  type="number"
                  className="input"
                  value={icp.search_hints.min_followers}
                  onChange={(e) =>
                    setIcp({
                      ...icp,
                      search_hints: { ...icp.search_hints, min_followers: Number(e.target.value) },
                    })
                  }
                />
              </Field>
              <Field label="Max followers">
                <input
                  type="number"
                  className="input"
                  value={icp.search_hints.max_followers}
                  onChange={(e) =>
                    setIcp({
                      ...icp,
                      search_hints: { ...icp.search_hints, max_followers: Number(e.target.value) },
                    })
                  }
                />
              </Field>
              <Field label="Hashtag patterns">
                <input
                  className="input font-mono text-[12px]"
                  value={icp.search_hints.hashtag_patterns.join(", ")}
                  onChange={(e) =>
                    setIcp({
                      ...icp,
                      search_hints: {
                        ...icp.search_hints,
                        hashtag_patterns: e.target.value.split(",").map((x) => x.trim()).filter(Boolean),
                      },
                    })
                  }
                />
              </Field>
              <Field label="Location hint">
                <input
                  className="input"
                  value={icp.search_hints.location_hint}
                  onChange={(e) =>
                    setIcp({
                      ...icp,
                      search_hints: { ...icp.search_hints, location_hint: e.target.value },
                    })
                  }
                />
              </Field>
            </div>

            <div className="space-y-3">
              {icp.icps.map((seg, idx) => (
                <div key={seg.segment} className="rounded-xl border hairline bg-ink-850/50 p-3.5">
                  <div className="mb-2 flex items-center gap-2">
                    <Dot tone="accent" />
                    <span className="font-mono text-[11px] text-muted">{seg.segment}</span>
                    <input
                      className="ml-auto w-56 rounded-lg border border-ink-600 bg-ink-900 px-2 py-1 text-[12px]"
                      value={seg.label}
                      onChange={(e) => {
                        const icps = [...icp.icps];
                        icps[idx] = { ...seg, label: e.target.value };
                        setIcp({ ...icp, icps });
                      }}
                    />
                  </div>
                  <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                    <Field label="Must have (one per line)">
                      <textarea
                        className="input min-h-[78px] text-[12px]"
                        value={seg.must_have.join("\n")}
                        onChange={(e) => {
                          const icps = [...icp.icps];
                          icps[idx] = { ...seg, must_have: e.target.value.split("\n").filter(Boolean) };
                          setIcp({ ...icp, icps });
                        }}
                      />
                    </Field>
                    <Field label="Disqualifiers (one per line)">
                      <textarea
                        className="input min-h-[78px] text-[12px]"
                        value={seg.disqualifiers.join("\n")}
                        onChange={(e) => {
                          const icps = [...icp.icps];
                          icps[idx] = {
                            ...seg,
                            disqualifiers: e.target.value.split("\n").filter(Boolean),
                          };
                          setIcp({ ...icp, icps });
                        }}
                      />
                    </Field>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </Panel>

      {msg && (
        <div className="fixed bottom-5 left-1/2 z-40 -translate-x-1/2">
          <div className={cn("panel flex items-center gap-2 px-4 py-2.5 text-[12.5px]", "animate-fadeUp")}>
            <Icons.check className="h-3.5 w-3.5 text-ok" />
            {msg}
          </div>
        </div>
      )}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2.5">
      <span className="text-[12.5px] text-muted">{label}</span>
      {children}
    </div>
  );
}
