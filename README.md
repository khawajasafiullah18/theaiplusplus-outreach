# Outreach Control

A local, self-hosted Instagram cold-outreach agent with a real dashboard.

You give it a city. It plans hashtags, crawls the tag feed, qualifies every author
against your ICP, checks whether you already have a DM thread with them, composes a
message from your template library, and sends it — paced like a human, capped by hard
guardrails that are enforced in code rather than in a prompt.

Everything runs on your machine. It drives **your own logged-in Chrome** over CDP, so
there is no bot profile, no cloud browser, and no third-party service seeing your
session.

---

## Why it is built this way

The original inspiration was a video about "Browser Harness" — a thin, self-healing
layer that lets an LLM drive Chrome and write missing tools on the fly. This project
keeps the useful half of that idea without the fragility:

| Their approach | Here |
| --- | --- |
| Hard-coded CSS paths per action | **Selector registry** with ordered strategies (role / aria / text / css), cached after first success |
| Agent improvises when the DOM changes | **Structured-data first**: `og:*` meta tags and Instagram's embedded JSON are parsed before any DOM selector is tried |
| Fails silently | `SelectorMiss` dumps a DOM snapshot to `data/artifacts/<run>/` so you can repair the map |
| Random waits, no ceiling | Guardrails module: daily cap, active-hours window, randomized inter-lead delay, kill switch, rate-limit detection |
| Unverified sends | Pre-send sanity check compares what got typed against the intended body, and aborts on mismatch |

---

## Stack

- **API** — Python 3.11, FastAPI, SQLite (WAL), Playwright over CDP
- **Brain** — DeepSeek (`deepseek-chat`) through an OpenAI-compatible adapter, so you can
  swap in OpenAI, OpenRouter, Groq, Together, or a local vLLM/Ollama endpoint by changing
  two env vars
- **UI** — React 18, Vite, TypeScript, Tailwind
- **Transport** — SSE for the live run log

---

## Quick start

```powershell
# 1. install everything
.\scripts\setup.ps1

# 2. put your key in .env
#    DEEPSEEK_API_KEY=sk-...

# 3. launch Chrome with remote debugging, then log into Instagram once
.\scripts\launch-chrome.ps1
.\.venv\Scripts\python.exe scripts\smoke_browser.py     # verify the session

# 3b. — or skip the manual login entirely and import session cookies
#      Settings → "Instagram session cookies" → paste → Import & verify

# 4. run it
.\scripts\start.ps1                                      # http://127.0.0.1:8000
```

**Or just double-click `Start Outreach.cmd` in the project folder.** It frees the
app's port (stopping whatever was holding it), serves the dashboard on that port,
and opens the browser — no terminal typing. It reads `API_PORT` from `.env`
(default 8000); override with flags, e.g. `Start Outreach.cmd -Port 8100` or
`Start Outreach.cmd -Rebuild` to rebuild the UI first.

Dev mode with hot reload: `.\scripts\dev.ps1` (API on :8000, UI on :5173).

### Try it without touching Instagram

On the Launch page, enable **Preview with sample data**. That runs the real pipeline —
real LLM qualification, real DM composition, real persistence and events — against a
simulated browser. Perfect for tuning your ICP and templates before spending a single
real DM.

Headless equivalent:

```powershell
.\.venv\Scripts\python.exe scripts\run_agent.py "Austin, Texas" --simulate
.\.venv\Scripts\python.exe scripts\run_agent.py "Austin, Texas" --targets 2        # dry run
.\.venv\Scripts\python.exe scripts\run_agent.py "Austin, Texas" --targets 2 --live # real
```

---

## Importing a session (cookies instead of logging in)

**Settings → Instagram session cookies.** Paste the export straight into the box — no
file upload, no manual Chrome login:

| Accepted format | Where it comes from |
| --- | --- |
| JSON array (`expirationDate`, `hostOnly`, `sameSite: "no_restriction"`) | Cookie-Editor / EditThisCookie |
| JSON array (`expires`, `sameSite: "None"`) | Playwright / Puppeteer |
| Netscape `cookies.txt` (tab separated, `#HttpOnly_` prefix) | `yt-dlp`, curl jars |
| Raw `Cookie: name=value; …` header | devtools network tab |

**Validate** parses and checks the blob without touching anything. **Import & verify**
stores it, pushes it into the live Chrome context with `context.add_cookies()`, then
navigates to Instagram and reports which handle actually logged in — with a screenshot as
proof.

Guardrails built into the import:

- `sessionid` is **required**; without it the import is refused
- cookies for non-`instagram.com` domains are refused (no accidental keyring wipe)
- an already-expired `sessionid` is refused with the expiry date
- `sameSite: "no_restriction"` is normalised to `None` and forced `Secure`, which is what
  Playwright and Chrome both demand
- missing recommended cookies (`csrftoken`, `ds_user_id`, `mid`, `datr`, `ig_did`, `rur`)
  produce warnings rather than a hard failure
- duplicate name+domain+path collapse, last one wins — exactly like a browser

Stored at `data/cookies.json`, `chmod 600`, gitignored, and **redacted everywhere in the
UI** (`322…sw (78 chars)`). The vault is applied automatically at the start of every run,
so an imported session outranks whatever the Chrome profile happens to be holding.
Delete it from the same panel when you're done.

> Cookies are bearer credentials: whoever holds `sessionid` is that account. Rotate the
> account's password (which invalidates sessions) after testing on a borrowed machine.

---

## Configuration

### `config/icp.yaml` — what you sell and who you sell it to

- `product` — name, one-liner, offer, proof, CTA, tone, forbidden phrases
- `icps[]` — one entry per segment, each with `must_have`, `nice_to_have`, `disqualifiers`
- `search_hints` — hashtag patterns (`{city}` is substituted), follower bounds

Editable from **Settings → Offer & ICP**, which writes this same file.

### `config/templates.yaml` — the DM library

Each entry has `segment`, `name`, `body`, `weight`. Multiple templates per segment is
normal; `weight` controls how often each is picked. Placeholders: `{name}`, `{username}`,
`{city}`.

Editable from **Templates**, with a live preview and a sanity checker (length, links,
leftover placeholders, forbidden phrases, whitespace).

### `.env` — runtime knobs

| Variable | Default | Meaning |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | — | Your key |
| `LLM_BASE_URL` | `https://api.deepseek.com` | Any OpenAI-compatible endpoint |
| `LLM_MODEL` | `deepseek-chat` | Model id |
| `CDP_URL` | `http://127.0.0.1:9222` | Chrome debugging endpoint |
| `DAILY_DM_CAP` | `15` | Hard daily ceiling |
| `MIN_DELAY_MINUTES` / `MAX_DELAY_MINUTES` | `8` / `25` | Randomized gap between leads |
| `ACTIVE_HOURS_START` / `ACTIVE_HOURS_END` | `9` / `21` | Local-time send window |
| `DRY_RUN` | `true` | Master switch; start here |

All guardrail values are also overridable at runtime from **Settings** and are stored in
SQLite, so the UI wins over `.env`.

---

## How a run works

```
city ──▶ plan_hashtags ──▶ iterate tag feeds ──▶ post author
                                                    │
                              ┌─────────────────────┘
                              ▼
                       dedupe (SQLite, cooldown window)
                              ▼
                        profile scrape (og: + embedded JSON)
                              ▼
                     qualify (LLM, evidence + confidence)
                              ▼
                       inbox check (prior thread? → skip)
                              ▼
                    compose (weighted template, sanity check)
                              ▼
              guardrails (kill switch → active hours → daily cap)
                              ▼
                      send (human typing cadence) │ dry run
                              ▼
                log message + step + screenshot ──▶ SSE ──▶ dashboard
                              ▼
                    randomized 8–25 min wait ──▶ next lead
```

Every step is written to `run_steps` with optional screenshots and DOM snapshots under
`data/artifacts/<run_id>/`.

---

## The dashboard

- **Overview** — quota ring, funnel, safety state, recent runs, live event feed
- **Launch** — city, targets, dry-run and simulation toggles, message preview,
  predicted hashtags, target segments, session check
- **Live run** — per-lead pipeline chips with statuses, composed messages, streaming log,
  persisted step ledger, screenshot lightbox, pause/abort
- **Leads** — filterable table, dedupe state, expandable rows with the qualifier's reasoning,
  CSV export
- **Templates** — library grouped by segment, editor, live preview, sanity check
- **Settings** — guardrails, kill switch, model, session check, selector reset, ICP editor
- **Headless runner** — `scripts/run_agent.py`

### Signing in

The dashboard is password-protected, and the gate is in the app rather than in
nginx. Set the account in `.env`:

```bash
python -m apps.api.auth hash 'your-password'   # prints AUTH_PASSWORD_HASH=...
```

```dotenv
AUTH_USERNAME=usama
AUTH_PASSWORD_HASH=pbkdf2_sha256$240000$<salt>$<hash>
AUTH_SESSION_HOURS=168      # how long a login lasts (7 days)
```

Unset it and every login is refused — the app logs a warning at boot rather than
running open. What the gate covers:

| Path | Access |
| --- | --- |
| `/api/health` | public, so CI and uptime monitors keep working |
| `/api/auth/login` | public, rate-limited (nginx **and** in-app lockout) |
| everything else under `/api/` | session required |
| `/artifacts/…` | session required — these screenshots show real DM threads |
| the SPA shell + `/assets/` | public, so the login screen can render |

Sessions are random tokens in an `HttpOnly`, `SameSite=Strict` cookie; the server
stores only their SHA-256, so a copy of `outreach.db` cannot be replayed as a
login. Signing out deletes the row, which revokes the session immediately.
Five wrong passwords from one IP lock that IP out for 15 minutes.

---

## Safety model

**Reads are free, writes are intentional.** A send only happens when all of these pass:

1. `kill_switch` is false
2. current local time is inside the active window
3. today's sent count is below `daily_dm_cap`
4. the inbox check found no prior conversation
5. the lead qualified with evidence
6. the composed body passed the sanity check
7. the typed text matched the intended body (live mode)
8. Instagram is not showing a rate-limit banner

If Instagram does rate-limit you, the run stops immediately rather than pushing through.

**Dry run is the default.** Compose, log, screenshot — send nothing, and clear the
composer afterwards so nothing can be sent by accident.

---

## Operating notes

Instagram ships DOM changes constantly, so the extraction layer is built to notice rather
than to assume. Three things we hit in the current build, and how they're handled:

- **Post author is read from `og:url`, never from the page JSON.** The first `"username":"…"`
  in a post page's bootstrap payload is *the viewer* — reading it attributes every lead to
  your own account. `og:url` is always `/<handle>/reel/<code>/`.
- **Bio always comes from the rendered header.** Same trap: `"biography":"…"` in the SSR
  payload belongs to whoever is logged in. The header is scraped by DOM, with the meta
  description as fallback.
- **Follower counts only exist as text** (`"4,040 Followers"`) — `edge_followed_by` is gone
  from profile pages — so they are parsed with `K`/`M` suffix support.

And for DMs: there is no "Message" button on a profile you've never messaged, so threads are
opened through `/direct/new/` (type the handle, click the matching row, land on
`/direct/t/<id>/`) with the profile button as a fallback. If a flow stops working, run
`scripts/inspect_page.py` against the page and the parsers can be re-anchored in minutes.

**Risk, and how to ramp**

- **This automates actions that Instagram's Terms of Use prohibit.** Automated DMs can get
  your account limited, flagged, or permanently banned. The caps and delays here reduce
  risk; they do not eliminate it. Use an account you can afford to lose, or use the system
  purely as a **lead-research and message-drafting tool** in dry-run mode and send manually.
- Cold-outreach rates are low by nature. A handful of replies per hundred messages is
  normal; the win is that a human no longer spends hours finding and qualifying people.
- Start at 1 target, watch the screenshots, then 3, then scale. Ramp a fresh account
  slowly — the defaults (15/day, 8–25 min) are deliberately conservative.
- Personalise the first line for real segments. Template-only DMs read like template-only DMs.

---

## Project layout

```
apps/api/
  main.py            FastAPI app, static UI, artifacts mount
  routes.py          REST + SSE surface
  config.py          env + paths
  db.py              SQLite schema, migrations, settings, events
  guardrails.py      cap / hours / delay / kill switch
  llm.py             OpenAI-compatible client with JSON mode + retries
  browser/
    session.py       CDP attach, human typing, screenshots
    selectors.py     self-healing selector registry + cache
    instagram.py     search, post author, profile, inbox, send, rate-limit detect
  services/
    cookies.py       cookie vault: parse/normalise/validate/apply to CDP
    icp.py           config/icp.yaml load + save
    templates.py     template store, render, weighted pick
    qualify.py       hashtag planning, qualification, composition, sanity check
    leads.py         lead repo, dedupe rules, stats
    orchestrator.py  the run engine
    events.py        pub/sub + SSE
    simulator.py     fake Instagram for demo/tests
apps/web/            React dashboard
config/              icp.yaml, templates.yaml
scripts/             setup, start, dev, chrome launcher, smoke test, CLI runner, self-checks
data/                sqlite db, artifacts, exports  (gitignored)
```

### Self-checks

```powershell
.\.venv\Scripts\python.exe scripts\selfcheck_phase0.py   # db, guardrails
.\.venv\Scripts\python.exe scripts\selfcheck_phase1.py   # LLM, classify, compose
.\.venv\Scripts\python.exe scripts\selfcheck_phase2.py   # parsers + live CDP on fixtures
.\.venv\Scripts\python.exe scripts\selfcheck_phase3.py   # full orchestrator, simulated
.\.venv\Scripts\python.exe scripts\selfcheck_phase6.py   # cookie parsing / validation
```

Phase 2 and 3 need Chrome running with CDP (`launch-chrome.ps1`); they do **not** need an
Instagram login.

Live probes against the real site (these do touch Instagram, read-only):

```powershell
.\.venv\Scripts\python.exe scripts\probe_instagram.py cardetailing  # tag feed + profiles
.\.venv\Scripts\python.exe scripts\probe_thread.py somehandle                       # DM thread + composer
.\.venv\Scripts\python.exe scripts\inspect_page.py profile somehandle               # dump what IG serves
```

---

## API reference

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | LLM, browser, guardrails, active run |
| GET/PUT | `/api/settings` | Runtime overrides |
| GET/PUT | `/api/icp` | Offer + ICP config |
| GET/POST | `/api/templates` | List / upsert |
| DELETE | `/api/templates/{id}` | Delete |
| POST | `/api/templates/seed` | Re-import YAML |
| POST | `/api/templates/preview` | Render + sanity check |
| GET | `/api/leads` | Filter by status/segment/search |
| PATCH | `/api/leads/{id}` | Change status |
| GET | `/api/messages` | Composed DMs |
| POST | `/api/runs` | Start (`city`, `targets`, `dry_run`, `simulate`) |
| GET | `/api/runs`, `/api/runs/{id}` | History / detail with steps |
| POST | `/api/runs/{id}/abort|pause|resume` | Control |
| GET | `/api/runs/{id}/events` | SSE stream |
| GET | `/api/activity` | Persisted event log |
| GET | `/api/system/login` | Live session check + screenshot |
| GET | `/api/system/cookies` | Vault status (values redacted) |
| POST | `/api/system/cookies` | Import + verify (`raw` paste, any format) |
| POST | `/api/system/cookies/validate` | Parse + validate only, stores nothing |
| DELETE | `/api/system/cookies` | Clear the vault |
| POST | `/api/system/reset-selectors` | Clear selector cache |
| GET | `/api/export/leads.csv` | CSV export |
