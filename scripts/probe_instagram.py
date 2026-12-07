"""Live probe: what does Instagram actually return for a tag feed?

    python scripts/probe_instagram.py austinrealestatephotography --limit 8
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.api.browser.instagram import InstagramClient  # noqa: E402
from apps.api.browser.session import BrowserSession  # noqa: E402
from apps.api.config import settings  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("hashtag")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--profiles", type=int, default=2)
    args = ap.parse_args()

    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "probe") as s:
        ig = InstagramClient(s)
        print("cookies:", s.cookie_report)
        print("login  :", await ig.login_state())

        posts = await ig.search_hashtag(args.hashtag, args.limit)
        print(f"\n{len(posts)} posts found")
        for p in posts[:args.limit]:
            print("  ", p)

        print("\nauthors:")
        seen: list[str] = []
        for p in posts[:args.limit]:
            try:
                a = await ig.post_author(p)
                print(f"  {p.rsplit('/', 2)[-2]:<14} -> @{a['username']:<28} "
                      f"{(a['caption'] or '')[:40]!r}")
                if a["username"] not in seen:
                    seen.append(a["username"])
            except Exception as exc:  # noqa: BLE001
                print(f"  {p} -> FAILED {type(exc).__name__}: {exc}")

        print(f"\nunique authors: {len(seen)} -> {seen}")

        for u in seen[:args.profiles]:
            print(f"\nprofile @{u}:")
            try:
                pr = await ig.profile(u)
                for k in ("full_name", "followers", "posts", "is_private",
                          "is_verified", "category"):
                    print(f"   {k:<12} {pr.get(k)!r}")
                print(f"   bio          {(pr.get('bio') or '')[:90]!r}")
                print(f"   captions     {(pr.get('recent_captions') or '')[:90]!r}")
            except Exception as exc:  # noqa: BLE001
                print(f"   FAILED {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
