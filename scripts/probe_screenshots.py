"""Test BrowserSession.shot() (Playwright + CDP fallback) on live Instagram."""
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
    handle = sys.argv[1] if len(sys.argv) > 1 else "tygostudio"
    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "probe-shot2") as s:
        ig = InstagramClient(s)

        await s.goto(f"https://www.instagram.com/{handle}/")
        await s.pause(1.5, 2.5)

        p = await s.shot("profile")
        print("profile shot :", p or "FAILED",
              f"({Path(p).stat().st_size // 1024} KB)" if p else "")

        thread = await ig.open_thread(handle)
        print("thread opened:", thread["opened"], thread["url"])

        p2 = await s.shot("thread")
        print("thread shot  :", p2 or "FAILED",
              f"({Path(p2).stat().st_size // 1024} KB)" if p2 else "")

        body = await s.page.inner_text("body")
        print(f"\nbody text ({len(body)} chars):")
        print("  ", repr(body[:400]))

        print("\n--- what is actually on this page ---")
        for sel_desc, expr in (
            ("main innerText len", "() => document.querySelector('main')?.innerText.length ?? -1"),
            ("img count", "() => document.images.length"),
            ("div count", "() => document.querySelectorAll('div').length"),
            ("contenteditable", "() => document.querySelectorAll(\"div[contenteditable='true']\").length"),
            ("[role=row]", "() => document.querySelectorAll(\"[role='row']\").length"),
        ):
            try:
                print(f"  {sel_desc:<20} {await s.page.evaluate(expr)}")
            except Exception as exc:  # noqa: BLE001
                print(f"  {sel_desc:<20} ERR {exc}")


if __name__ == "__main__":
    asyncio.run(main())
