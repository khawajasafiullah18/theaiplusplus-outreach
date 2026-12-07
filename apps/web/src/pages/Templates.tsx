import { useEffect, useMemo, useState } from "react";
import { api, type Icp, type Template } from "../lib/api";
import {
  Badge,
  cn,
  Dot,
  Empty,
  Field,
  Icons,
  Panel,
  PanelHead,
  Spinner,
} from "../ui";

export default function Templates() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [icp, setIcp] = useState<Icp | null>(null);
  const [selected, setSelected] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState({ segment: "", name: "", body: "", weight: 1 });
  const [preview, setPreview] = useState<{ rendered: string; issues: string[] } | null>(null);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  // --- search & pacing (what the pipeline does *around* the scripts) ---
  const [tags, setTags] = useState<string[]>([]);
  const [tagDraft, setTagDraft] = useState("");
  const [pace, setPace] = useState({ min: 8, max: 25 });
  const [savingTargets, setSavingTargets] = useState(false);
  const [targetsMsg, setTargetsMsg] = useState<string | null>(null);

  const load = async () => {
    const [t, i, s] = await Promise.all([api.templates(), api.icp(), api.settings()]);
    setTemplates(t.templates);
    setIcp(i);
    setTags(i.search_hints?.hashtag_patterns ?? []);
    setPace({
      min: Number(s.env.min_delay_minutes ?? 8),
      max: Number(s.env.max_delay_minutes ?? 25),
    });
    if (selected === null && t.templates[0]) select(t.templates[0]);
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const grouped = useMemo(() => {
    const g: Record<string, Template[]> = {};
    for (const t of templates) (g[t.segment] ??= []).push(t);
    return g;
  }, [templates]);

  function select(t: Template) {
    setSelected(t.id);
    setDraft({ segment: t.segment, name: t.name, body: t.body, weight: t.weight });
    setPreview(null);
  }

  function newTemplate() {
    setSelected("new");
    setDraft({
      segment: icp?.icps[0]?.segment ?? "",
      name: "",
      body: "Hey {name} — ",
      weight: 1,
    });
    setPreview(null);
  }

  async function runPreview() {
    const r = await api.previewTemplate(draft.body, "Austin, Texas");
    setPreview(r);
  }

  async function save() {
    if (!draft.name.trim() || !draft.body.trim() || !draft.segment) {
      setMsg("Segment, name and body are required.");
      return;
    }
    setSaving(true);
    try {
      await api.saveTemplate(draft);
      setMsg("Saved.");
      setSelected(null);
      await load();
      const found = (await api.templates()).templates.find(
        (t) => t.segment === draft.segment && t.name === draft.name,
      );
      if (found) select(found);
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setSaving(false);
      setTimeout(() => setMsg(null), 2500);
    }
  }

  async function remove(id: number) {
    await api.deleteTemplate(id);
    setSelected(null);
    await load();
  }

  async function reseed() {
    await api.seedTemplates();
    await load();
    setMsg("Seeded from config/templates.yaml");
    setTimeout(() => setMsg(null), 2500);
  }

  function normalizeTag(raw: string): string {
    const t = raw.trim().replace(/^#+/, "");
    if (!t) return "";
    // Hashtags here are patterns: "{city}realtor" is expanded per run, so the
    // placeholder has to survive the character scrub.
    return t
      .split(/(\{city\})/i)
      .map((part) =>
        part.toLowerCase() === "{city}" ? "{city}" : part.replace(/[^a-zA-Z0-9_]/g, ""),
      )
      .join("")
      .toLowerCase();
  }

  function addTags(raw: string) {
    const parts = raw.split(/[,\s]+/).map(normalizeTag).filter(Boolean);
    if (parts.length === 0) return;
    setTags((prev) => Array.from(new Set([...prev, ...parts])));
    setTagDraft("");
  }

  async function saveTargets() {
    if (!icp) return;
    if (!Number.isFinite(pace.min) || !Number.isFinite(pace.max) ||
        pace.min < 1 || pace.max < pace.min) {
      setTargetsMsg("Pacing needs a minimum of 1 minute, and min cannot exceed max.");
      setTimeout(() => setTargetsMsg(null), 3500);
      return;
    }
    setSavingTargets(true);
    try {
      const next = await api.saveIcp({
        ...icp,
        search_hints: { ...icp.search_hints, hashtag_patterns: tags },
      });
      setIcp(next);
      await api.patchSettings({
        min_delay_minutes: pace.min,
        max_delay_minutes: pace.max,
      });
      setTargetsMsg(`Saved — ${tags.length} hashtags, pacing ${pace.min}–${pace.max} min.`);
    } catch (e) {
      setTargetsMsg((e as Error).message);
    } finally {
      setSavingTargets(false);
      setTimeout(() => setTargetsMsg(null), 3500);
    }
  }

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
      <Panel className="overflow-hidden">
        <PanelHead
          title="Library"
          hint={`${templates.length} scripts across ${Object.keys(grouped).length} segments`}
          icon={<Icons.file />}
          right={
            <div className="flex gap-1.5">
              <button className="btn-ghost !px-2 !py-1 !text-[11px]" onClick={reseed} title="Re-import YAML">
                <Icons.refresh className="h-3 w-3" />
              </button>
              <button className="btn-ghost !px-2 !py-1 !text-[11px]" onClick={newTemplate}>
                <Icons.plus className="h-3 w-3" /> New
              </button>
            </div>
          }
        />

        {templates.length === 0 && (
          <Empty title="No templates" />
        )}

        <div className="max-h-[640px] overflow-y-auto">
          {Object.entries(grouped).map(([segment, items]) => (
            <div key={segment}>
              <div className="sticky top-0 z-10 flex items-center gap-2 border-b hairline bg-ink-850/95 px-4 py-2 backdrop-blur">
                <Dot tone="accent" />
                <span className="text-[11px] font-medium uppercase tracking-[0.07em] text-muted">
                  {segment.replace(/_/g, " ")}
                </span>
                <span className="ml-auto font-mono text-[10px] text-muted-dim">{items.length}</span>
              </div>
              <ul className="divide-y divide-ink-600/40">
                {items.map((t) => (
                  <li key={t.id}>
                    <button
                      onClick={() => select(t)}
                      className={cn(
                        "w-full px-4 py-2.5 text-left transition hover:bg-ink-750/50",
                        selected === t.id && "bg-accent/[0.07] shadow-[inset_2px_0_0_#6E8BFF]",
                      )}
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-[12.5px] font-medium text-[#DFE3EC]">{t.name}</span>
                        <Badge tone="muted" className="ml-auto">
                          w{t.weight}
                        </Badge>
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-[11px] leading-relaxed text-muted-dim">
                        {t.body.replace(/\s+/g, " ")}
                      </p>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Panel>

      <div className="space-y-4">
        <Panel>
          <PanelHead
            title={selected === "new" ? "New template" : "Edit template"}
            icon={<Icons.message />}
            right={
              selected && selected !== "new" ? (
                <button className="btn-danger !px-2 !py-1 !text-[11px]" onClick={() => remove(selected)}>
                  <Icons.trash className="h-3 w-3" /> Delete
                </button>
              ) : null
            }
          />
          <div className="space-y-3.5 p-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Segment">
                <select
                  className="input"
                  value={draft.segment}
                  onChange={(e) => setDraft({ ...draft, segment: e.target.value })}
                >
                  {(icp?.icps ?? []).map((s) => (
                    <option key={s.segment} value={s.segment}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Weight">
                <input
                  type="number"
                  min={1}
                  max={10}
                  className="input"
                  value={draft.weight}
                  onChange={(e) => setDraft({ ...draft, weight: Number(e.target.value) })}
                />
              </Field>
            </div>

            <Field label="Name">
              <input
                className="input"
                placeholder="Freelancer — time saver"
                value={draft.name}
                onChange={(e) => setDraft({ ...draft, name: e.target.value })}
              />
            </Field>

            <Field label="Body">
              <textarea
                className="input min-h-[170px] resize-y font-mono text-[12.5px] leading-relaxed"
                value={draft.body}
                onChange={(e) => setDraft({ ...draft, body: e.target.value })}
              />
            </Field>

            <div className="flex flex-wrap items-center gap-2">
              <button className="btn-primary" onClick={save} disabled={saving}>
                {saving ? <Spinner /> : <Icons.check className="h-3.5 w-3.5" />} Save
              </button>
              <button className="btn-ghost" onClick={runPreview}>
                <Icons.sparkle className="h-3.5 w-3.5" /> Sanity check
              </button>
              {msg && <span className="text-[11.5px] text-muted-dim">{msg}</span>}
            </div>
          </div>
        </Panel>

        <Panel>
          <PanelHead title="Preview" icon={<Icons.camera />} />
          <div className="p-4">
            <div className="rounded-xl border border-ink-600/70 bg-[#0d0f14] p-3.5">
              <div className="mb-2 flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF] text-[10px] font-bold text-white">
                  D
                </span>
                <span className="text-[12px] font-medium text-[#D6DAE6]">you</span>
              </div>
              <p className="whitespace-pre-wrap text-[12.5px] leading-relaxed text-[#C9CEDA]">
                {preview?.rendered ??
                  draft.body
                    .replace(/\{name\}/g, "Swan")
                    .replace(/\{username\}/g, "swansmedia")
                    .replace(/\{city\}/g, "Austin, Texas")}
              </p>
            </div>

            {preview && (
              <div className="mt-3">
                {preview.issues.length === 0 ? (
                  <Badge tone="ok">
                    <Icons.check className="h-3 w-3" /> passes all checks
                  </Badge>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {preview.issues.map((i) => (
                      <Badge key={i} tone="warn">
                        <Icons.alert className="h-3 w-3" /> {i}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </Panel>

        {/* Where leads come from, and how long the pipeline rests between them. */}
        <Panel>
          <PanelHead
            title="Hashtags & pacing"
            hint="what the run searches + the human gap between leads"
            icon={<Icons.target />}
          />
          <div className="space-y-4 p-4">
            <div>
              <div className="flex items-center justify-between">
                <span className="label">Target hashtags</span>
                <span className="font-mono text-[10.5px] text-muted-dim">
                  {tags.length} {tags.length === 1 ? "tag" : "tags"}
                </span>
              </div>

              <div className="mt-2 flex min-h-[34px] flex-wrap gap-1.5 rounded-lg border hairline bg-ink-900/60 p-2">
                {tags.map((t) => (
                  <span
                    key={t}
                    className="inline-flex items-center gap-1 rounded-full border border-accent/25 bg-accent/10 py-0.5 pl-2 pr-1 text-[11px] font-medium text-accent-soft"
                  >
                    #{t}
                    <button
                      type="button"
                      onClick={() => setTags((prev) => prev.filter((x) => x !== t))}
                      className="grid h-4 w-4 place-items-center rounded-full text-accent-soft/60 transition hover:bg-warn/15 hover:text-warn"
                      title={`Remove #${t}`}
                    >
                      <Icons.x className="h-2.5 w-2.5" />
                    </button>
                  </span>
                ))}
                {tags.length === 0 && (
                  <span className="px-1 py-0.5 text-[11.5px] text-muted-dim">
                    No hashtags yet — the run falls back to city guesses.
                  </span>
                )}
              </div>

              <div className="mt-2 flex gap-1.5">
                <input
                  className="input"
                  placeholder="{city}realtor, austinhairstylist, #dentist"
                  value={tagDraft}
                  onChange={(e) => setTagDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === "," || e.key === " ") {
                      e.preventDefault();
                      addTags(tagDraft);
                    }
                  }}
                />
                <button
                  type="button"
                  className="btn-ghost !px-2.5"
                  onClick={() => addTags(tagDraft)}
                  title="Add hashtags"
                >
                  <Icons.plus className="h-3.5 w-3.5" />
                </button>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-muted-dim">
                Add several — comma or space separated. Use{" "}
                <span className="font-mono text-accent-soft">{"{city}"}</span> to have
                the city filled in per run. The crawler spreads its posts across all
                of them.
              </p>
            </div>

            <div className="border-t hairline pt-3.5">
              <div className="flex items-center justify-between">
                <span className="label">Human pacing between leads</span>
                <span className="font-mono text-[10.5px] text-muted-dim">
                  {pace.min}–{pace.max} min
                </span>
              </div>

              <div className="mt-2 flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={240}
                  className="input w-20 text-center font-mono"
                  value={pace.min}
                  onChange={(e) => setPace({ ...pace, min: Number(e.target.value) })}
                />
                <span className="text-[11.5px] text-muted-dim">to</span>
                <input
                  type="number"
                  min={1}
                  max={240}
                  className="input w-20 text-center font-mono"
                  value={pace.max}
                  onChange={(e) => setPace({ ...pace, max: Number(e.target.value) })}
                />
                <span className="text-[11.5px] text-muted-dim">minutes</span>
              </div>

              <div className="mt-2 flex items-center gap-1.5 rounded-lg border border-warn/20 bg-warn/[0.06] px-2.5 py-1.5">
                <span className="grid h-3 w-3 shrink-0 place-items-center text-[8px] font-bold text-warn">
                  II
                </span>
                <span className="text-[11px] leading-relaxed text-[#C9CEDA]">
                  Every pause is randomized inside this range — the live pipeline
                  shows it as <span className="text-warn">held · human pacing</span>.
                </span>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-muted-dim">
                Longer gaps look human and protect the account. Shorter gaps finish
                a batch faster.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t hairline pt-3.5">
              <button className="btn-primary" onClick={saveTargets} disabled={savingTargets}>
                {savingTargets ? <Spinner /> : <Icons.check className="h-3.5 w-3.5" />} Save
              </button>
              <span className="text-[11.5px] text-muted-dim">
                {targetsMsg ?? "Applies to the next run."}
              </span>
            </div>
          </div>
        </Panel>
      </div>
    </div>
  );
}
