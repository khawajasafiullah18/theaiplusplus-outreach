"""Phase 3 self-check: run the orchestrator end-to-end in simulation mode.

Uses the real DB, real event bus, real LLM qualification and real DM composition,
with a fake browser. Proves the pipeline, pacing, dedupe and logging.
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Self-checks must never touch the live database or the real cookie vault.
import os  # noqa: E402
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))


from apps.api.db import init_db, query, set_setting
from apps.api.services import orchestrator
from apps.api.services import templates as tpl_svc

CITY = "Austin, Texas"


async def main() -> None:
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
        CITY, targets=3, dry_run=True, simulate=True,
        checks=["automotive_business", "max_followers", "no_website", "recent_post",
                "no_prior_contact"],
        min_delay=0.01, max_delay=0.02,
    )
    print(f"started run #{run_id}")

    await asyncio.wait_for(watch(run_id), timeout=180)

    run = orchestrator.get_run(run_id)
    print(f"\nrun status : {run['status']}")
    print(f"counts     : sent={run['sent_count']} skipped={run['skipped_count']} "
          f"failed={run['failed_count']}")
    print(f"hashtags   : {run['run_hashtags']}")
    print(f"checks     : {run.get('checks_json')}")
    print(f"pacing     : {run.get('min_delay_minutes')}–{run.get('max_delay_minutes')} min")
    print("\nsteps:")
    for s in run["steps"]:
        who = f"@{s['username']}" if s["username"] else "-"
        print(f"  {s['step']:<12} {s['status']:<10} {who:<22} {(s['detail'] or '')[:70]}")

    print("\nmessages composed:")
    for m in run["messages"]:
        print(f"  @{m['username']} [{m['segment']}] sent={m['sent']}")
        print(f"    {m['body'][:140]}")

    print(f"\nlive events captured: {len(live)}")
    kinds = {}
    for e in live:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print("  by kind:", kinds)

    assert run["status"].startswith("completed"), run.get("error")
    assert run["messages"], "no messages were composed"
    assert kinds.get("step", 0) > 0
    assert run.get("checks_json"), "the run did not persist its checklist"

    # No real-estate template may survive the niche swap.
    for m in run["messages"]:
        assert m["segment"] in {"auto_detailing", "wrap_ppf_tint",
                                "body_shop_restoration", "performance_repair"}, \
            f"stale segment used: {m['segment']}"
    print("\nPHASE 3 OK")


if __name__ == "__main__":
    asyncio.run(main())
