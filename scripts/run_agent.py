"""Headless runner — same engine the dashboard uses, but from a terminal.

    python scripts/run_agent.py "Austin, Texas" --targets 3            # dry run
    python scripts/run_agent.py "Austin, Texas" --targets 2 --live     # real DMs
    python scripts/run_agent.py "Denver" --simulate                    # no browser
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.api.db import init_db, log_event  # noqa: E402
from apps.api.services import orchestrator  # noqa: E402
from apps.api.services import templates as tpl_svc  # noqa: E402


async def tail(run_id: int, stop: asyncio.Event) -> None:
    q = orchestrator.events.bus.subscribe(run_id)
    try:
        while not stop.is_set():
            try:
                e = await asyncio.wait_for(q.get(), timeout=5)
            except asyncio.TimeoutError:
                continue
            if e["kind"] == "step":
                who = f"@{e['username']} " if e.get("username") else ""
                print(f"  [{e.get('step',''):<10}] {e.get('status',''):<9} {who}{e.get('detail','')[:90]}")
            elif e["kind"] in {"run_started", "run_finished", "run_failed", "hashtags",
                               "logged_in", "wait", "guard", "rate_limited", "aborted"}:
                print(f"* {e.get('message','')}")
    finally:
        orchestrator.events.bus.unsubscribe(q)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("city", help='e.g. "Austin, Texas"')
    ap.add_argument("--targets", type=int, default=3)
    ap.add_argument("--live", action="store_true", help="actually send DMs (default: dry run)")
    ap.add_argument("--simulate", action="store_true", help="no browser at all")
    args = ap.parse_args()

    init_db()
    tpl_svc.seed_templates()

    dry_run = not args.live
    log_event("cli", f"run requested for {args.city} (dry_run={dry_run}, simulate={args.simulate})")
    print(f"city={args.city} targets={args.targets} dry_run={dry_run} simulate={args.simulate}")

    run_id = await orchestrator.start_run(
        args.city, targets=args.targets, dry_run=dry_run, simulate=args.simulate)
    print(f"run #{run_id} started\n")

    stop = asyncio.Event()
    t = asyncio.create_task(tail(run_id, stop))
    while orchestrator.is_running():
        await asyncio.sleep(1)
    stop.set()
    await t

    run = orchestrator.get_run(run_id)
    print(f"\nstatus : {run['status']}")
    if run.get("error"):
        print(f"error  : {run['error']}")
    print(f"counts : sent={run['sent_count']} skipped={run['skipped_count']} failed={run['failed_count']}")
    return 0 if run["status"].startswith("completed") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
