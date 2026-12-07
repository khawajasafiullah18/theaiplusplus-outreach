"""Nail down the /direct/new/ -> composer flow.

    python scripts/probe_new_dm.py somehandle
"""
from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.api.browser.session import BrowserSession  # noqa: E402
from apps.api.config import settings  # noqa: E402

DUMP = """
() => {
  const rows = [];
  document.querySelectorAll("div[role='option'], div[role='listbox'] *, button, div[role='button'], input").forEach((el) => {
    const t = (el.innerText || "").trim();
    const aria = el.getAttribute("aria-label") || "";
    const name = el.getAttribute("name") || "";
    const ph = el.getAttribute("placeholder") || "";
    if (!t && !aria && !name && !ph) return;
    rows.push({tag: el.tagName, role: el.getAttribute("role"), name, ph, aria,
               text: t.replace(/\\n/g, " ").slice(0, 60)});
  });
  return rows.slice(0, 30);
}
"""


async def main() -> None:
    username = sys.argv[1] if len(sys.argv) > 1 else "bordeauphoto"
    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "probe-newdm") as s:
        page = s.page
        await s.goto("https://www.instagram.com/direct/new/")
        await s.pause(2.5, 3.5)
        print("URL:", page.url)

        box = page.locator("input[name='searchInput'], input[placeholder='Search']").first
        await box.focus()
        await page.keyboard.type(username, delay=90)
        print("typed:", username)
        await s.pause(2.5, 3.5)

        print("\n-- DOM after search --")
        for row in await page.evaluate(DUMP):
            print("  ", row)

        await s.shot("probe-newdm-search")

        # A "Turn On notifications" dialog likes to appear and swallow clicks.
        for label in ("Not Now", "Cancel", "Close"):
            try:
                await page.get_by_role("button", name=label, exact=True).first.click(timeout=1500)
                print(f"dismissed '{label}'")
            except Exception:  # noqa: BLE001
                pass

        await s.pause(1.0, 2.0)

        # result rows are div[role='button'] whose text carries the handle
        clicked = False
        cand = page.get_by_role("button").filter(
            has_text=re.compile(rf"\b{re.escape(username)}\b")).first
        try:
            await cand.click(force=True, timeout=8000)
            clicked = True
            print("\nclicked result row")
        except Exception as exc:  # noqa: BLE001
            print("  row click failed:", type(exc).__name__)

        await s.pause(1.5, 2.5)
        print("URL after select:", page.url)

        for label in ("Chat", "Send message", "Next"):
            try:
                await page.get_by_role("button", name=label, exact=True).first.click(
                    force=True, timeout=4000)
                print(f"clicked '{label}'")
                break
            except Exception:  # noqa: BLE001
                pass

        await s.pause(3.0, 4.5)
        print("URL final:", page.url)
        n = await page.locator("div[contenteditable='true']").count()
        print("contenteditable count:", n)
        if n:
            info = await page.eval_on_selector_all(
                "div[contenteditable='true']",
                "els => els.map(e => [e.getAttribute('role'), e.getAttribute('aria-label'), (e.innerText||'').slice(0,20)])")
            print("  ", info)
            await page.locator("div[contenteditable='true']").last.focus()
            await page.keyboard.type("probe typing test")
            await s.pause(0.8, 1.2)
            await s.shot("probe-newdm-typed")
            await page.keyboard.press("Control+A")
            await page.keyboard.press("Backspace")
        await s.shot("probe-newdm-final")


if __name__ == "__main__":
    asyncio.run(main())
