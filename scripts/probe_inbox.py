"""Verify prior-conversation detection against a real inbox thread."""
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
    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "probe-inbox") as s:
        ig = InstagramClient(s)
        await s.goto("https://www.instagram.com/direct/inbox/")
        await s.pause(2.5, 3.5)

        rows = await s.page.evaluate(
            "() => [...document.querySelectorAll(\"a[href^='/direct/t/']\")]"
            ".map(a => [a.getAttribute('href'), (a.innerText||'').trim().replace(/\\n/g,' | ').slice(0,70)])"
            ".slice(0, 8)")
        print("inbox threads:")
        for href, text in rows:
            print("  ", href, "->", text)

        if not rows:
            print("empty inbox")
            return

        href, text = rows[0]
        print(f"\nopening {href} ({text})")
        await s.goto("https://www.instagram.com" + href)
        await s.pause(2.5, 3.5)
        messages = await ig._read_thread()
        print(f"  _read_thread() -> {len(messages)} messages")
        for m in messages[:6]:
            print("    -", m[:80].replace("\n", " "))
        print("  has_prior would be:", len(messages) > 0)
        await s.shot("probe-inbox-thread")


if __name__ == "__main__":
    asyncio.run(main())
