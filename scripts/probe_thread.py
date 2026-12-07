"""Open a DM thread for one or more handles and report exactly what happened.

    python scripts/probe_thread.py austinrephotos frankgarnicaphotography
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.api.browser.instagram import InstagramClient  # noqa: E402
from apps.api.browser.session import BrowserSession  # noqa: E402
from apps.api.config import settings  # noqa: E402


async def main() -> None:
    handles = sys.argv[1:] or ["bordeauphoto"]
    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "probe-thread") as s:
        ig = InstagramClient(s)
        for handle in handles:
            print(f"\n=== @{handle} ===")
            try:
                res = await ig.open_thread(handle)
                print("  opened   :", res["opened"])
                print("  url      :", res["url"])
                print("  errors   :", res["errors"])
                print("  messages :", res["existing_messages"])
                print("  has_prior:", res["has_prior"])
                print("  empty_st :", res.get("empty_state"))
                print("  determin :", res.get("determinate"))
                print("  shot     :", res.get("screenshot") or "FAILED")
                box = await ig._wait_for_composer(timeout_s=8)
                print("  composer :", "found" if box else "MISSING")
                await s.shot(f"probe-composer-{handle}")
            except Exception as exc:  # noqa: BLE001
                print(f"  FAILED {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    asyncio.run(main())
