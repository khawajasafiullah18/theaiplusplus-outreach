"""Phase 1+2 self-check: checklist engine, deterministic scoring, DM composition.

No browser and no live database — everything runs against fixtures so the
qualification rules can be verified deterministically.
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Self-checks must never touch the live database or the real cookie vault.
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))

from apps.api import llm  # noqa: E402
from apps.api.db import init_db  # noqa: E402
from apps.api.services import checks as check_svc  # noqa: E402
from apps.api.services import icp as icp_svc  # noqa: E402
from apps.api.services import leads as lead_svc  # noqa: E402
from apps.api.services import qualify as q_svc  # noqa: E402
from apps.api.services import templates as tpl_svc  # noqa: E402

NOW = datetime.now(timezone.utc)
CHECKS = ["automotive_business", "max_followers", "no_website", "recent_post",
          "no_prior_contact"]

SAMPLES = [
    {
        "username": "atxdetailco",
        "full_name": "ATX Detail Co",
        "bio": "Ceramic coating, paint correction and full details | Austin TX",
        "category": "Automotive Service",
        "followers": 4200, "posts": 312, "is_private": False,
        "last_post_at": (NOW - timedelta(hours=5)).isoformat(timespec="seconds"),
        "website_link": "",
        "recent_captions": "Two-stage paint correction on a Golf R",
        "expect": "qualified",
    },
    {
        "username": "kcalvin",
        "full_name": "K. Calvin",
        "bio": "Just a guy. Coffee, dogs, and the gym.",
        "category": "",
        "followers": 380, "posts": 44, "is_private": False,
        "last_post_at": (NOW - timedelta(hours=2)).isoformat(timespec="seconds"),
        "website_link": "",
        "recent_captions": "Sunday vibes.",
        "expect": "disqualified",
    },
    {
        "username": "hugecarsales",
        "full_name": "Huge Car Sales",
        "bio": "Detailing and wraps. Car dealership group.",
        "category": "Automotive",
        "followers": 95000, "posts": 900, "is_private": False,
        "last_post_at": (NOW - timedelta(hours=6)).isoformat(timespec="seconds"),
        "website_link": "",
        "recent_captions": "Wrap install",
        "expect": "disqualified",
    },
    {
        "username": "shopwithsite",
        "full_name": "Shop With Site",
        "bio": "Performance tuning and exhaust work in Austin.",
        "category": "Automotive Service",
        "followers": 5400, "posts": 210, "is_private": False,
        "last_post_at": (NOW - timedelta(hours=7)).isoformat(timespec="seconds"),
        "website_link": "https://shopwithsite.com",
        "recent_captions": "Turbo kit install",
        "expect": "skipped_has_website",
    },
    {
        "username": "stale_body_shop",
        "full_name": "Stale Body Shop",
        "bio": "Collision repair and classic restorations.",
        "category": "Automotive Service",
        "followers": 3000, "posts": 88, "is_private": False,
        "last_post_at": (NOW - timedelta(days=30)).isoformat(timespec="seconds"),
        "website_link": "",
        "recent_captions": "Panel repair",
        "expect": "disqualified",
    },
]


async def main() -> None:
    init_db()
    conf = icp_svc.load_icp()
    print(f"product  : {conf['product']['name']} — {conf['product']['one_liner'][:60]}")
    print(f"segments : {[s['segment'] for s in conf['icps']]}")
    sync = tpl_svc.sync_templates()
    print(f"templates: {len(tpl_svc.list_templates())} stored "
          f"(seeded {sync['seeded']}, retired {len(sync['retired'])})")
    print(f"llm key  : {'present' if llm.available() else 'MISSING (not needed for scoring)'}")

    failures = 0
    for s in SAMPLES:
        v = await q_svc.evaluate_profile(s, CHECKS, icp=conf)
        ok = v["qualification"] == s["expect"]
        failures += 0 if ok else 1
        print(f"\n@{s['username']}  [{'OK' if ok else 'FAIL'}] expect {s['expect']} "
              f"-> {v['qualification']}")
        print(f"  score: {v['score'].get('score', 0)} ({v['score'].get('priority')}) "
              f"{v['score'].get('breakdown')}")
        print(f"  reason: {v['reason']}")
        if v["qualification"] == "disqualified":
            assert v["score"]["score"] == 0, "a disqualified lead scored points!"
        if v["qualification"] == "qualified":
            dm = q_svc.compose_dm(s, conf, "Austin, Texas", v["segment"])
            print(f"  template: {dm['template_name']}")
            print(f"  body    : {dm['body'][:150]}...")
            print(f"  issues  : {dm['issues'] or 'none'}")

    # Story/comment replies are unverifiable today: they must never pass by luck.
    story = check_svc.evaluate_checklist(SAMPLES[0], ["active_story", "replies_comments"])
    assert all(r["status"] == "unknown" for r in story["results"].values()), \
        "unverifiable checks must return unknown"
    print("\nunverifiable checks -> unknown: OK")

    # Greeting guard: business names must never leak into the opener.
    for name, banned in (("ATX Detail Co", "ATX"), ("Bodyworks ATX", "Bodyworks")):
        got = q_svc.greeting_name({"full_name": name})
        assert banned.lower() not in got.lower(), f"greeting leaked {banned}: {got}"
    print("greeting guard: OK")

    print("\ntracking:")
    for s in SAMPLES:
        lid = lead_svc.upsert_lead(s, city="Austin, Texas", hashtag="cardetailing")
        v = await q_svc.evaluate_profile(s, CHECKS, icp=conf)
        lead_svc.save_evaluation(lid, v)
        print(f"  @{s['username']} -> lead #{lid} [{v['qualification']} "
              f"score {v['score'].get('score', 0)}]")
    print("  stats:", lead_svc.stats())

    print("\nPHASE 1+2 " + ("OK" if not failures else f"{failures} FAILURE(S)"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
