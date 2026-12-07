"""Phase 5 self-check: story + comment-reply signals and band rescaling.

Proves that:
  * a best-effort "no" from the story/comment probes never disqualifies a shop;
  * a proven signal awards its point and lifts the lead's band;
  * an unproven signal awards nothing and the bands rescale so a perfect lead is
    still HOT (7 reachable -> 7 HOT, 5-6 HIGH, 3-4 MEDIUM, 0-2 LOW);
  * the orchestrator only pays the extra comment page load when the operator
    selected that check, and persists what it found.
"""
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck_phase5.db"))

from apps.api.db import init_db, query  # noqa: E402
from apps.api.services import checks as check_svc  # noqa: E402
from apps.api.services import orchestrator  # noqa: E402
from apps.api.services import templates as tpl_svc  # noqa: E402
from apps.api.db import set_setting  # noqa: E402

ALL_CHECKS = ["automotive_business", "max_followers", "no_website", "recent_post",
              "no_prior_contact", "active_story", "replies_comments"]

BASE = {
    "username": "signal_shop",
    "bio": "Ceramic coating, paint correction and full details",
    "full_name": "Signal Detail Co",
    "followers": 4200,
    "last_post_at": None,
}


def _iso_hours_ago(hours: float) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def check_soft_rules() -> None:
    profile = dict(BASE, last_post_at=_iso_hours_ago(3))

    # Default session cannot prove stories, so the run is scored on the
    # reachable 7-point scale: 7 HOT, 5-6 HIGH, 3-4 MEDIUM, 0-2 LOW. Both probes
    # saying "no" must still qualify and must land at 7/7 = HOT.
    verdict = check_svc.evaluate_checklist(
        dict(profile, has_story=False, replies_comments=False), ALL_CHECKS)
    assert verdict["qualified"], verdict
    assert verdict["failed"] == [], verdict["failed"]
    assert set(verdict["soft_failed"]) == {"active_story", "replies_comments"}, verdict
    assert verdict["scale_max"] == 7, verdict["scale_max"]
    score = check_svc.score_lead(dict(profile, has_story=False, replies_comments=False),
                                 verdict)
    assert score["score"] == 7 and score["priority"] == "HOT", score
    assert score["band_scale"] == 7, score
    print(f"[OK] soft 'no' keeps qualification, score {score['score']} -> {score['priority']}")

    # Story proven: +1 on top of the 7-point base, still HOT and ranked first.
    story = check_svc.evaluate_checklist(
        dict(profile, has_story=True, replies_comments=False), ALL_CHECKS)
    s = check_svc.score_lead(dict(profile, has_story=True, replies_comments=False), story)
    assert s["score"] == 8 and s["priority"] == "HOT", s
    assert s["band_scale"] == 7, s
    print(f"[OK] story +1, score {s['score']} -> {s['priority']} (scale {s['band_scale']})")

    # Both proven: the full 9 points, still HOT.
    both = check_svc.evaluate_checklist(
        dict(profile, has_story=True, replies_comments=True), ALL_CHECKS)
    b = check_svc.score_lead(dict(profile, has_story=True, replies_comments=True), both)
    assert b["score"] == 9 and b["priority"] == "HOT", b
    assert b["band_scale"] == 7, b
    print(f"[OK] both signals, score {b['score']} -> {b['priority']} (scale {b['band_scale']})")

    # Unknown signals award nothing, but with a 7-point run scale the maxed
    # hard checks are still enough for HOT.
    unknown = check_svc.evaluate_checklist(profile, ALL_CHECKS)
    u = check_svc.score_lead(profile, unknown)
    assert u["score"] == 7 and "active_story" not in u["breakdown"], u
    assert u["priority"] == "HOT" and u["band_scale"] == 7, u
    print(f"[OK] unknown signals award nothing, score {u['score']} -> {u['priority']}")

    # Checks not selected: still the 7-point scale.
    hard_only = check_svc.evaluate_checklist(profile, check_svc.DEFAULT_CHECKS[:5])
    r = check_svc.score_lead(profile, hard_only)
    assert r["score"] == 7 and r["priority"] == "HOT", r
    assert r["band_scale"] == 7, r
    print(f"[OK] unchecked soft checks stay on the 7-point scale, score {r['score']}")

    # Opt into story verification (STORY_PROBE_VIEWER=true): the run switches
    # to the spec's 9-point bands, so the same 7-point lead is HIGH — the bar a
    # maxed lead must clear is now 8.
    capable = check_svc.evaluate_checklist(
        dict(profile, has_story=False, replies_comments=False), ALL_CHECKS,
        story_capable=True)
    assert capable["scale_max"] == 9, capable["scale_max"]
    c = check_svc.score_lead(dict(profile, has_story=False, replies_comments=False),
                             capable)
    assert c["score"] == 7 and c["priority"] == "HIGH", c
    assert c["band_scale"] == 9, c
    # ... and a story-proven lead clears it.
    cap_story = check_svc.evaluate_checklist(
        dict(profile, has_story=True, replies_comments=False), ALL_CHECKS,
        story_capable=True)
    cs = check_svc.score_lead(dict(profile, has_story=True, replies_comments=False),
                              cap_story)
    assert cs["score"] == 8 and cs["priority"] == "HOT", cs
    print("[OK] story verification enabled -> spec 9-point bands")

    # The scale is per run, never per lead: two leads with the same evidence
    # must land in the same band no matter what the probe returned.
    a = check_svc.evaluate_checklist(dict(profile, has_story=None), ALL_CHECKS)
    d = check_svc.evaluate_checklist(
        dict(profile, has_story=False, replies_comments=False), ALL_CHECKS)
    assert a["scale_max"] == d["scale_max"] == 7
    print("[OK] band scale is run-wide, so equal evidence cannot invert")

    # A disqualified lead can never score, even with every soft signal on.
    bad = check_svc.evaluate_checklist(
        dict(profile, followers=95000, has_story=True, replies_comments=True),
        ALL_CHECKS)
    assert not bad["qualified"]
    assert check_svc.score_lead(profile, bad)["score"] == 0
    print("[OK] disqualified lead still scores 0")


async def run_pipeline() -> None:
    init_db()
    tpl_svc.seed_templates()
    set_setting("dry_run", True)

    live = []

    async def watch(run_id: int) -> None:
        q = orchestrator.events.bus.subscribe(run_id)
        try:
            while True:
                item = await asyncio.wait_for(q.get(), timeout=90)
                live.append(item)
                if item["kind"] in {"run_finished", "run_failed", "aborted"}:
                    return
        except asyncio.TimeoutError:
            return
        finally:
            orchestrator.events.bus.unsubscribe(q)

    run_id = await orchestrator.start_run(
        "Austin, Texas", targets=3, dry_run=True, simulate=True,
        checks=ALL_CHECKS, min_delay=0.01, max_delay=0.02)
    print(f"\nstarted run #{run_id} with all 7 checks")
    await asyncio.wait_for(watch(run_id), timeout=180)

    run = orchestrator.get_run(run_id)
    assert run["status"].startswith("completed"), (run.get("error"), run)

    story_steps = [s for s in run["steps"] if s["step"] == "comments"]
    assert story_steps, "comment scan never ran with the check selected"
    print(f"[OK] comment scan ran {len(story_steps)}x when selected")

    lead = None
    for s in run["steps"]:
        if s["step"] == "qualify" and s["status"] == "qualified" and s["lead_id"]:
            row = query("SELECT * FROM leads WHERE id=?", (s["lead_id"],))[0]
            if row["has_story"] is not None:
                lead = row
                break
    assert lead, "no qualified lead persisted a story signal"
    print(f"[OK] @{lead['username']} persisted has_story={lead['has_story']} "
          f"replies_comments={lead['replies_comments']} "
          f"score={lead['lead_score']} ({lead['lead_priority']})")

    # A run that does not select the soft checks must not pay the comment visit.
    run2 = await orchestrator.start_run(
        "Austin, Texas", targets=2, dry_run=True, simulate=True,
        checks=["automotive_business", "max_followers", "no_website", "recent_post",
                "no_prior_contact"],
        min_delay=0.01, max_delay=0.02)
    await asyncio.wait_for(watch(run2), timeout=180)
    run2b = orchestrator.get_run(run2)
    assert run2b["status"].startswith("completed"), run2b.get("error")
    assert not [s for s in run2b["steps"] if s["step"] == "comments"], \
        "comment scan ran even though the check was not selected"
    print("[OK] no comment scan when the check is unchecked")

    print("\nPHASE 5 OK")


async def main() -> None:
    check_soft_rules()
    await run_pipeline()


if __name__ == "__main__":
    asyncio.run(main())
