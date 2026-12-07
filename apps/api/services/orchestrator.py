"""Run orchestrator — the end-to-end pipeline.

city in -> hashtags -> posts -> authors -> dedupe -> profile -> qualify ->
inbox check -> compose DM -> send (or dry-run) -> log -> paced wait -> next.

Safety is structural:
  * one run at a time (module-level lock)
  * daily cap + active hours checked before every send
  * randomized inter-lead delay, interruptible by abort/pause
  * dry_run sends nothing
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
from typing import Any

from ..browser.instagram import InstagramClient
from ..browser.session import BrowserSession, BrowserUnavailable
from ..config import settings
from ..db import execute, now_iso, query, query_one, runtime_config
from . import events, icp as icp_svc, leads as lead_svc, qualify as q_svc
from . import checks as check_svc
from . import templates as tpl_svc

log = logging.getLogger(__name__)

_active_run: int | None = None
_run_task: asyncio.Task | None = None
_abort = asyncio.Event()
_pause = asyncio.Event()
_lock = asyncio.Lock()


class RunBusy(RuntimeError):
    pass


def current_run_id() -> int | None:
    return _active_run


def _create_run(city: str, dry_run: bool, targets: int, checks: list[str] | None = None,
                min_delay: float | None = None, max_delay: float | None = None) -> int:
    return execute(
        "INSERT INTO runs(city, dry_run, targets, status, checks_json, "
        "min_delay_minutes, max_delay_minutes, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (city, int(dry_run), targets, "pending",
         json.dumps(checks) if checks is not None else None,
         min_delay, max_delay, now_iso()),
    )


def _set_run(run_id: int, **fields: Any) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE runs SET {sets} WHERE id=?", (*fields.values(), run_id))


def _iso_in(seconds: float) -> str:
    """ISO timestamp `seconds` from now, for pacing countdowns."""
    from datetime import datetime, timedelta, timezone

    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _step(run_id: int, step: str, status: str, *, username: str = "",
          detail: str = "", lead_id: int | None = None,
          screenshot: str = "") -> None:
    execute(
        "INSERT INTO run_steps(run_id, lead_id, username, step, status, detail, "
        "screenshot, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (run_id, lead_id, username, step, status, detail[:2000], screenshot, now_iso()),
    )
    events.bus.publish({
        "kind": "step", "step": step, "status": status, "username": username,
        "detail": detail[:400], "screenshot": screenshot,
    }, run_id)


async def _interruptible_sleep(seconds: int) -> str:
    """Sleep in slices so abort/pause react quickly. Returns 'ok'|'abort'."""
    remaining = float(seconds)
    while remaining > 0:
        if _abort.is_set():
            return "abort"
        if _pause.is_set():
            events.bus.publish({"kind": "status", "message": "paused"})
            while _pause.is_set() and not _abort.is_set():
                await asyncio.sleep(0.5)
            if _abort.is_set():
                return "abort"
            events.bus.publish({"kind": "status", "message": "resumed"})
        slice_s = min(2.0, remaining)
        await asyncio.sleep(slice_s)
        remaining -= slice_s
    return "abort" if _abort.is_set() else "ok"


class Orchestrator:
    def __init__(self, run_id: int, city: str, targets: int, dry_run: bool,
                 simulate: bool = False, checks: list[str] | None = None,
                 min_delay: float | None = None, max_delay: float | None = None):
        self.run_id = run_id
        self.city = city
        self.targets = targets
        self.dry_run = dry_run
        self.simulate = simulate
        self.cfg = runtime_config()
        self.icp = icp_svc.load_icp()
        # Per-run choices (Launch page) win over the stored settings.
        self.checks = checks
        self.min_delay = min_delay
        self.max_delay = max_delay
        self._sent = 0
        self._skipped = 0
        self._failed = 0
        self.scanned: set[str] = set()
        # Template names already used in this run — keeps bodies from repeating.
        self.used_templates: set[str] = set()

    # Counters persist on every change so the dashboard's progress bar and
    # live metrics move while the run is still in flight (not only at the end).
    @property
    def sent(self) -> int:
        return self._sent

    @sent.setter
    def sent(self, value: int) -> None:
        self._sent = value
        self._persist_counters()

    @property
    def skipped(self) -> int:
        return self._skipped

    @skipped.setter
    def skipped(self, value: int) -> None:
        self._skipped = value
        self._persist_counters()

    @property
    def failed(self) -> int:
        return self._failed

    @failed.setter
    def failed(self, value: int) -> None:
        self._failed = value
        self._persist_counters()

    def _persist_counters(self) -> None:
        try:
            _set_run(self.run_id, sent_count=self._sent,
                     skipped_count=self._skipped, failed_count=self._failed)
        except Exception:  # noqa: BLE001 - never let a metrics write kill a run
            pass

    async def _wait_between_leads(self) -> bool:
        """Returns False if the run should stop.

        The pause is published to the run row (`pacing_until`) as well as to the
        event bus, so the dashboard can say "paused for human pacing" with a
        live countdown even after a page refresh — without it the pipeline rail
        looked stuck mid-pipeline for the whole 8–25 minute gap.
        """
        if self.dry_run:
            seconds = 1.0
            label = "Dry run — no pacing delay."
        elif self.simulate:
            seconds = random.uniform(2, 4)
            label = "Preview run — short pacing delay."
        else:
            lo = float(self.min_delay if self.min_delay is not None
                       else self.cfg.get("min_delay_minutes", 8))
            hi = float(self.max_delay if self.max_delay is not None
                       else self.cfg.get("max_delay_minutes", 25))
            if hi < lo:
                lo, hi = hi, lo
            # Triangular bias keeps gaps from clustering at the extremes.
            seconds = random.triangular(lo, hi, (lo + hi) / 2) * 60
            label = f"Human pacing — waiting {seconds / 60:.1f} min before the next lead."

        until = _iso_in(seconds)
        self._set_pacing(until, seconds)
        events.bus.emit(
            self.run_id, "wait", label,
            data={"seconds": int(seconds), "until": until},
        )
        try:
            return await _interruptible_sleep(int(seconds)) == "ok"
        finally:
            self._set_pacing(None, None)

    def _set_pacing(self, until: str | None, secs: float | None) -> None:
        """Record (or clear) the pacing pause on the run row.

        Presentation state must never kill a run, so the write is guarded — but
        a swallowed failure used to mean the dashboard silently lost the whole
        "paused for human pacing" state and looked stuck on a pipeline stage.
        Log the first failure per run so that can never go unnoticed again.
        """
        try:
            _set_run(self.run_id, pacing_until=until, pacing_secs=secs)
        except Exception as exc:  # noqa: BLE001 - presentation state must never kill a run
            if not getattr(self, "_pacing_warned", False):
                self._pacing_warned = True
                log.warning(
                    "run %s: could not persist pacing state (%s) — the dashboard "
                    "will not be able to show the human pacing pause",
                    self.run_id, exc)
        events.bus.publish({"kind": "pacing", "until": until, "seconds": secs},
                           self.run_id)

    async def run(self) -> None:
        _set_run(self.run_id, status="running", started_at=now_iso())
        events.bus.emit(self.run_id, "run_started",
                        f"Run started for {self.city} (dry_run={self.dry_run}, target={self.targets})")

        if self.cfg.get("kill_switch"):
            self._fail("Kill switch is engaged — refusing to start.")
            return

        try:
            hashtags = await q_svc.plan_hashtags(self.city, self.icp)
        except Exception as exc:  # noqa: BLE001
            self._fail(f"Hashtag planning failed: {exc}")
            return

        _set_run(self.run_id, run_hashtags=",".join(hashtags))
        events.bus.emit(self.run_id, "hashtags",
                        f"Planned hashtags: {', '.join('#' + h for h in hashtags[:5])}",
                        data={"hashtags": hashtags})

        try:
            if self.simulate:
                from .simulator import SimulatedInstagram

                ig = SimulatedInstagram(self.city)
                state = await ig.login_state()
                _step(self.run_id, "login_check", "ok",
                      detail="Simulated session (no browser attached).")
                events.bus.emit(self.run_id, "logged_in",
                                "Simulation mode — no real browser, no real DMs.")
                await self._pipeline(ig)
            else:
                async with BrowserSession(settings.cdp_url, settings.artifacts_dir,
                                          self.run_id) as session:
                    ig = InstagramClient(session)
                    report = getattr(session, "cookie_report", {}) or {}
                    if report.get("applied"):
                        events.bus.emit(
                            self.run_id, "cookies",
                            f"Applied {report['applied']} imported cookies to the browser.",
                            data=report,
                        )
                    elif report.get("error"):
                        events.bus.emit(self.run_id, "cookies",
                                        f"Cookie import failed: {report['error']}",
                                        level="warn")
                    state = await ig.login_state()
                    _step(self.run_id, "login_check", "ok" if state["logged_in"] else "failed",
                          detail=f"handle={state.get('handle')} url={state.get('url')}",
                          screenshot=await session.shot("login-check"))
                    if not state["logged_in"]:
                        self._fail(
                            "Not logged into Instagram. Log in inside the Chrome window "
                            "the agent opened, or import session cookies from "
                            "Settings → Instagram session, then start the run again."
                        )
                        return
                    events.bus.emit(self.run_id, "logged_in",
                                    f"Instagram session OK ({state.get('handle') or 'handle hidden'})")

                    await self._pipeline(ig)

        except BrowserUnavailable as exc:
            self._fail(str(exc))
            return
        except asyncio.CancelledError:
            _set_run(self.run_id, status="aborted", finished_at=now_iso(),
                     pacing_until=None, pacing_secs=None)
            events.bus.emit(self.run_id, "aborted", "Run aborted by operator.", level="warn")
            raise
        except Exception as exc:  # noqa: BLE001
            self._fail(f"{type(exc).__name__}: {exc}")
            return

        status = "completed" if self.sent >= self.targets else "completed_partial"
        _set_run(self.run_id, status=status, finished_at=now_iso(),
                 sent_count=self.sent, skipped_count=self.skipped,
                 failed_count=self.failed, pacing_until=None, pacing_secs=None)
        events.bus.emit(
            self.run_id, "run_finished",
            f"Run {status}: {self.sent} contacted, {self.skipped} skipped, {self.failed} failed.",
            data={"sent": self.sent, "skipped": self.skipped, "failed": self.failed},
        )

    async def _pipeline(self, ig: InstagramClient) -> None:
        """Discover candidates, then contact them best-first.

        Two phases on purpose: every account is qualified and scored *before*
        any DM goes out, so the run always messages the hottest leads first
        instead of whatever the hashtag feed happened to surface first.
        """
        candidates = await self._discover(ig)
        await self._contact(ig, candidates)

    async def _discover(self, ig: InstagramClient) -> list[dict[str, Any]]:
        max_scan = max(self.targets * 8, 12)
        # Over-collect a little so a lead that turns out to have a prior thread
        # does not leave the run short of its target.
        goal = max(self.targets * 2, self.targets + 3)
        scanned_posts = 0
        found: list[dict[str, Any]] = []

        row = query_one("SELECT run_hashtags FROM runs WHERE id=?", (self.run_id,))
        hashtags = (dict(row).get("run_hashtags") if row else "") or ""
        for tag in [t for t in hashtags.split(",") if t]:
            if len(found) >= goal or _abort.is_set():
                break

            _step(self.run_id, "search", "started", detail=f"#{tag}")
            try:
                posts = await ig.search_hashtag(
                    tag, int(self.cfg.get("max_posts_per_hashtag", 30)))
            except Exception as exc:  # noqa: BLE001
                _step(self.run_id, "search", "failed", detail=f"#{tag}: {exc}")
                self.failed += 1
                continue
            _step(self.run_id, "search", "ok", detail=f"#{tag}: {len(posts)} posts found")
            if not posts:
                continue

            for post_url in posts:
                if len(found) >= goal or _abort.is_set():
                    break
                if scanned_posts >= max_scan:
                    events.bus.emit(self.run_id, "scan_cap",
                                    f"Scanned {scanned_posts} posts, stopping the crawl.")
                    return found
                scanned_posts += 1

                try:
                    author = await ig.post_author(post_url)
                except Exception as exc:  # noqa: BLE001
                    _step(self.run_id, "author", "failed", detail=f"{post_url}: {exc}")
                    continue

                username = author["username"]
                if username in self.scanned:
                    continue
                self.scanned.add(username)

                cooldown = int(self.cfg.get("seen_cooldown_days", 30))
                prior_contact = lead_svc.seen_recently(username, cooldown)
                if prior_contact and "no_prior_contact" in (self.checks or
                                                            check_svc.DEFAULT_CHECKS):
                    self.skipped += 1
                    _step(self.run_id, "dedupe", "skipped", username=username,
                          detail="Contacted within the cooldown window.")
                    continue
                if lead_svc.was_disqualified(username):
                    self.skipped += 1
                    _step(self.run_id, "dedupe", "skipped", username=username,
                          detail="Already disqualified in a previous run.")
                    continue

                lead_id = lead_svc.upsert_lead(author, city=self.city, hashtag=tag,
                                               post_url=post_url)

                selected = self.checks or check_svc.DEFAULT_CHECKS
                # Story bands only count when the session can actually prove a
                # story (opt-in viewer navigation). Otherwise every perfect lead
                # would be stuck below HOT.
                story_capable = bool(settings.story_probe_viewer)
                try:
                    profile = await ig.profile(
                        username, detect_story="active_story" in selected,
                        probe_story_viewer=bool(settings.story_probe_viewer))
                except PermissionError as exc:
                    self._fail(f"Login wall hit while scraping: {exc}")
                    return found
                except Exception as exc:  # noqa: BLE001
                    _step(self.run_id, "profile", "failed", username=username, detail=str(exc))
                    self.failed += 1
                    continue

                # Story detection rides along with the profile read (one DOM
                # eval, no extra navigation), but record the verdict so the
                # run page can show what the probe actually decided.
                if "active_story" in selected:
                    _step(self.run_id, "story",
                          str(profile.get("story_state") or "unknown"),
                          username=username,
                          detail=str(profile.get("story_evidence") or "")[:180])

                # Comment-reply evidence costs an extra post visit, so pay it
                # only when the check is selected *and* the account already
                # clears the free hard checks — no point opening a post for a
                # shop we are about to reject anyway.
                if "replies_comments" in selected:
                    hard = [c for c in selected if c not in check_svc.SOFT_CHECKS]
                    pre = check_svc.evaluate_checklist(
                        profile, hard, prior_contact=prior_contact)
                else:
                    pre = {"qualified": False}
                if pre["qualified"]:
                    try:
                        rr = await ig.replies_to_comments(username, post_url)
                        profile["replies_comments"] = (
                            True if rr["state"] == "yes"
                            else False if rr["state"] == "no" else None
                        )
                        profile["replies_evidence"] = rr.get("evidence", "")
                        _step(self.run_id, "comments", rr["state"], username=username,
                              detail=rr.get("evidence", "")[:180])
                    except Exception as exc:  # noqa: BLE001
                        profile["replies_comments"] = None
                        profile["replies_evidence"] = f"comment scan failed: {exc}"

                # Profile pages stopped exposing recent captions in the SSR
                # payload, so feed the caption of the post we found them on.
                if not profile.get("recent_captions") and author.get("caption"):
                    profile["recent_captions"] = author["caption"]
                profile["post_url"] = post_url

                # Persist the scraped profile onto the lead row so the dashboard
                # shows real followers/bio instead of blanks.
                lead_svc.upsert_lead(profile, city=self.city, hashtag=tag,
                                    post_url=post_url)

                _step(self.run_id, "profile", "ok", username=username,
                      detail=f"{profile.get('followers')} followers | "
                             f"{(profile.get('bio') or '')[:80]}",
                      lead_id=lead_id, screenshot=await ig.s.shot(f"profile-{username}"))

                verdict = await q_svc.evaluate_profile(
                    profile, self.checks, prior_contact=prior_contact, icp=self.icp,
                    story_capable=story_capable)
                lead_svc.save_evaluation(lead_id, verdict)
                _step(self.run_id, "qualify", verdict["qualification"], username=username,
                      detail=f"{verdict['reason']} (score {verdict['score'].get('score', 0)})",
                      lead_id=lead_id)

                if verdict["qualification"] != "qualified":
                    self.skipped += 1
                    continue

                found.append({
                    "lead_id": lead_id,
                    "username": username,
                    "profile": profile,
                    "verdict": verdict,
                    "lead_priority": verdict.get("priority"),
                    "lead_score": int(verdict.get("score", {}).get("score") or 0),
                })

        found.sort(key=check_svc.sort_key)
        if found:
            order = ", ".join(f"{c['username']}({c['lead_priority']})" for c in found)
            events.bus.emit(self.run_id, "candidates",
                            f"Qualified {len(found)} candidate(s): {order}", data={
                                "count": len(found),
                                "order": [c["username"] for c in found],
                            })
        return found

    async def _contact(self, ig: InstagramClient,
                       candidates: list[dict[str, Any]]) -> None:
        # Already sorted HOT -> HIGH -> MEDIUM -> LOW by the discovery phase.
        for cand in candidates:
            if self.sent >= self.targets or _abort.is_set():
                return

            lead_id = cand["lead_id"]
            username = cand["username"]
            profile = cand["profile"]
            verdict = cand["verdict"]

            # --- inbox check ---
            try:
                thread = await ig.open_thread(username)
            except Exception as exc:  # noqa: BLE001
                _step(self.run_id, "inbox", "failed", username=username, detail=str(exc))
                self.failed += 1
                lead_svc.set_status(lead_id, "failed")
                continue

            if not thread.get("opened", True):
                detail = "Could not open the DM thread."
                if thread.get("errors"):
                    detail = "Could not open the DM thread — " + "; ".join(
                        thread["errors"])[:400]
                _step(self.run_id, "inbox", "failed", username=username,
                      detail=detail, lead_id=lead_id,
                      screenshot=thread.get("screenshot", ""))
                self.failed += 1
                lead_svc.set_status(lead_id, "failed")
                continue

            _step(self.run_id, "inbox",
                  "prior" if thread.get("has_prior") else "clean", username=username,
                  detail=(f"{len(thread.get('existing_messages') or [])} existing messages"
                          if thread.get("has_prior")
                          else "empty thread (no prior messages found)"),
                  lead_id=lead_id, screenshot=thread.get("screenshot", ""))

            if thread.get("has_prior"):
                self.skipped += 1
                lead_svc.set_status(lead_id, "contacted_prior")
                continue

            # Fail safe: we could not prove the thread is empty, so we do not
            # risk messaging someone we already have a conversation with.
            # Only the live browser can report "undeterminate"; anything else
            # that omits the field is trusted.
            if thread.get("determinate", True) is False:
                self.skipped += 1
                lead_svc.set_status(lead_id, "skipped")
                leftover = (thread.get("pane_leftover") or "").strip()
                _step(self.run_id, "inbox", "unsure", username=username,
                      detail="Could not confirm the thread was empty "
                             "(no empty-state marker, no readable messages) — "
                             "skipping instead of risking a double DM."
                             + (f" Pane text: {leftover[:160]}" if leftover else ""),
                      lead_id=lead_id, screenshot=thread.get("screenshot", ""))
                continue

            # The daily quota was validated when the run started, so a run
            # always finishes the leads it was given. Kill switch is the
            # only guardrail that can still stop it mid-flight.
            if not self.dry_run and self.cfg.get("kill_switch"):
                events.bus.emit(
                    self.run_id, "guard",
                    "Kill switch engaged mid-run — stopping after this lead.",
                    level="warn")
                lead_svc.set_status(lead_id, "skipped")
                return

            dm = q_svc.compose_dm(profile, self.icp, self.city, verdict["segment"],
                                  avoid=self.used_templates)
            self.used_templates.add(dm["template_name"])
            _step(self.run_id, "compose", "ok", username=username,
                  detail=f"{dm['template_name']}: {dm['body'][:120]}", lead_id=lead_id)

            try:
                result = await ig.send_dm(username, dm["body"], dry_run=self.dry_run,
                                          thread=thread)
            except Exception as exc:  # noqa: BLE001
                _step(self.run_id, "send", "failed", username=username, detail=str(exc))
                self.failed += 1
                lead_svc.set_status(lead_id, "failed")
                continue

            if result.get("sent"):
                self.sent += 1
                # A send never flags a lead: it only opens the reply window.
                lead_svc.set_outreach(lead_id, "awaiting_reply")
                _step(self.run_id, "send", "sent", username=username,
                      detail=dm["body"][:200], lead_id=lead_id,
                      screenshot=result.get("screenshot", ""))
                execute(
                    "INSERT INTO messages(run_id, lead_id, username, segment, body, "
                    "sent, sent_at, created_at) VALUES(?,?,?,?,?,1,?,?)",
                    (self.run_id, lead_id, username, dm["segment"], dm["body"],
                     now_iso(), now_iso()),
                )
                if not await self._wait_between_leads():
                    return
            else:
                reason = result.get("reason", "unknown")
                if reason == "rate_limited":
                    self.failed += 1
                    lead_svc.set_status(lead_id, "skipped")
                    _set_run(self.run_id, sent_count=self.sent, skipped_count=self.skipped,
                             failed_count=self.failed)
                    events.bus.emit(
                        self.run_id, "rate_limited",
                        "Instagram is rate-limiting this account. Run stopped to protect it — "
                        "wait a few hours before retrying.",
                        level="error",
                    )
                    return
                lead_svc.set_status(lead_id, "skipped")
                if reason == "dry_run":
                    self.sent += 1
                    lead_svc.set_status(lead_id, "drafted")
                    _step(self.run_id, "send", "dry_run", username=username,
                          detail=f"WOULD SEND: {dm['body'][:200]}", lead_id=lead_id,
                          screenshot=result.get("screenshot", ""))
                    execute(
                        "INSERT INTO messages(run_id, lead_id, username, segment, body, "
                        "sent, created_at) VALUES(?,?,?,?,?,0,?)",
                        (self.run_id, lead_id, username, dm["segment"], dm["body"],
                         now_iso()),
                    )
                    if not await self._wait_between_leads():
                        return
                else:
                    self.failed += 1
                    lead_svc.set_status(lead_id, "failed")
                    _step(self.run_id, "send", "blocked", username=username,
                          detail=f"{reason}: {str(result.get('detail') or result)[:220]}",
                          lead_id=lead_id, screenshot=result.get("screenshot", ""))

    def _fail(self, message: str) -> None:
        _set_run(self.run_id, status="failed", error=message[:1000],
                 finished_at=now_iso(), pacing_until=None, pacing_secs=None)
        events.bus.emit(self.run_id, "run_failed", message, level="error")


# --- public control surface --------------------------------------------------
async def start_run(city: str, targets: int | None = None,
                    dry_run: bool | None = None, simulate: bool = False,
                    checks: list[str] | None = None,
                    min_delay: float | None = None,
                    max_delay: float | None = None) -> int:
    global _active_run, _run_task
    async with _lock:
        if _run_task and not _run_task.done():
            raise RunBusy(f"Run #{_active_run} is still active. Abort it first.")

        cfg = runtime_config()
        targets = int(targets or cfg.get("targets_per_run", 3))
        dry_run = cfg.get("dry_run", True) if dry_run is None else dry_run
        # Targets are validated against the daily quota before the run starts
        # (see guardrails.check_run_start); a started run then finishes them.
        targets = max(1, min(targets, 50))

        run_id = _create_run(city, dry_run, targets, checks, min_delay, max_delay)
        _active_run = run_id
        _abort.clear()
        _pause.clear()

        orch = Orchestrator(run_id, city, targets, bool(dry_run), simulate=simulate,
                            checks=checks, min_delay=min_delay, max_delay=max_delay)
        _run_task = asyncio.create_task(orch.run(), name=f"run-{run_id}")
        events.bus.publish({"kind": "run_queued", "message": f"Run #{run_id} queued for {city}"},
                           run_id)
        return run_id


async def abort_run(run_id: int | None = None) -> bool:
    global _active_run
    if _run_task is None or _run_task.done():
        return False
    _abort.set()
    _pause.clear()
    try:
        _run_task.cancel()
    except Exception:  # noqa: BLE001
        pass
    _active_run = None
    return True


def pause_run() -> bool:
    if _run_task is None or _run_task.done():
        return False
    _pause.set()
    return True


def resume_run() -> bool:
    if _run_task is None or _run_task.done():
        return False
    _pause.clear()
    return True


def is_running() -> bool:
    return _run_task is not None and not _run_task.done()


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    rows = query("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in rows]


def get_run(run_id: int) -> dict[str, Any] | None:
    row = query_one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not row:
        return None
    run = dict(row)
    run["steps"] = [dict(r) for r in query(
        "SELECT * FROM run_steps WHERE run_id=? ORDER BY id", (run_id,))]
    run["messages"] = [dict(r) for r in query(
        "SELECT * FROM messages WHERE run_id=? ORDER BY id", (run_id,))]
    return run
