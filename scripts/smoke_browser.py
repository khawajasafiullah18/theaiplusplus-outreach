"""Phase 0 smoke test: attach to Chrome over CDP and prove the Instagram
session is live. Saves a screenshot to data/artifacts/smoke/.

Usage:
    python scripts/smoke_browser.py
"""
from __future__ import annotations

import asyncio
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from apps.api.config import settings  # noqa: E402


async def main() -> int:
    from playwright.async_api import async_playwright

    out_dir = settings.artifacts_dir / "smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    shot = out_dir / f"smoke_{datetime.now():%Y%m%d_%H%M%S}.png"

    print(f"CDP endpoint : {settings.cdp_url}")
    print(f"Connecting   : ...")

    try:
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(settings.cdp_url)
            ctx = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = ctx.pages[0] if ctx.pages else await ctx.new_page()

            await page.goto(
                "https://www.instagram.com/",
                wait_until="domcontentloaded",
                timeout=45_000,
            )
            await page.wait_for_timeout(2500)

            handle = None
            for sel in (
                'a[href^="/"][role="link"] img[alt*="profile picture"]',
                'img[alt*="profile picture"]',
                'svg[aria-label="Home"]',
            ):
                try:
                    loc = page.locator(sel).first
                    if await loc.count():
                        handle = await loc.get_attribute("alt") or "(found)"
                        break
                except Exception:
                    continue

            logged_in = handle is not None
            body = (await page.inner_text("body"))[:300].replace("\n", " ")
            if not logged_in:
                logged_in = "Log in" not in body and "Sign up" not in body

            await page.screenshot(path=str(shot), full_page=False)

            print(f"Page title   : {await page.title()}")
            print(f"Logged in    : {logged_in}")
            print(f"Account hint : {handle}")
            print(f"Screenshot   : {shot}")
            print(f"Open tabs    : {len(ctx.pages)}")

            await browser.close()  # detach only; do not kill the user's Chrome

            if not logged_in:
                print("\nNOT logged in. Log into Instagram in the Chrome window, then re-run.")
                return 1
            print("\nOK — browser bridge is working.")
            return 0

    except Exception as exc:
        print(f"\nFAILED: {type(exc).__name__}: {exc}")
        print("Is Chrome running with --remote-debugging-port=9222 ?")
        print("Run: .\\scripts\\launch-chrome.ps1")
        return 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
