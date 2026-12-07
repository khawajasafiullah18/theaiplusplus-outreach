"""Dump what a post/profile page actually contains, to fix extraction.

    python scripts/inspect_page.py post https://www.instagram.com/p/XXXX/
    python scripts/inspect_page.py profile somehandle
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


async def main() -> None:
    kind, target = sys.argv[1], sys.argv[2]
    url = target if kind == "post" else f"https://www.instagram.com/{target.lstrip('@')}/"

    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "inspect") as s:
        await s.goto(url)
        await s.pause(2.0, 3.5)
        page = s.page
        print("URL:", page.url)

        print("\n--- meta tags ---")
        metas = await page.eval_on_selector_all(
            "meta[property], meta[name]",
            "els => els.map(e => [e.getAttribute('property') || e.getAttribute('name'), (e.getAttribute('content')||'').slice(0,140)])",
        )
        for k, v in metas:
            if k and any(t in k for t in ("og:", "twitter:", "description", "title")):
                print(f"  {k:<22} {v!r}")

        print("\n--- candidate author links in DOM ---")
        links = await page.eval_on_selector_all(
            "a[href^='/']",
            "els => els.map(e => e.getAttribute('href')).filter(h => h && h.split('/').filter(Boolean).length === 1)",
        )
        uniq = []
        for h in links:
            if h not in uniq:
                uniq.append(h)
        print(f"  {len(uniq)} single-segment links: {uniq[:12]}")

        for sel in ("article header a[href^='/']",
                    "div[role='dialog'] header a[href^='/']",
                    "header a[href^='/']",
                    "main a[href^='/']"):
            try:
                n = await page.locator(sel).count()
                if n:
                    href = await page.locator(sel).first.get_attribute("href")
                    print(f"  {sel:<42} n={n:<3} first={href}")
            except Exception as exc:  # noqa: BLE001
                print(f"  {sel:<42} ERR {exc}")

        print("\n--- username-ish JSON occurrences (first 8) ---")
        html = await page.content()
        for m in list(re.finditer(r'"username":"([A-Za-z0-9._]{2,30})"', html))[:8]:
            print(f"  offset {m.start():<8} {m.group(1)}   …{html[max(0,m.start()-60):m.start()][-60:]!r}")

        print("\n--- follower count patterns ---")
        for pat in (r'"edge_followed_by":\{"count":(\d+)\}',
                    r'"follower_count":(\d+)',
                    r'([\d.,]+[KMB]?)\s+Followers',
                    r'"edge_followed_by":\s*\{"count":\s*(\d+)'):
            found = re.findall(pat, html)[:4]
            print(f"  {pat[:48]:<50} {found}")

        print("\n--- post count patterns ---")
        for pat in (r'"edge_owner_to_timeline_media":\{"count":(\d+)',
                    r'"media_count":(\d+)',
                    r'([\d.,]+[KMB]?)\s+Posts'):
            print(f"  {pat[:48]:<50} {re.findall(pat, html)[:4]}")

        print("\n--- caption patterns ---")
        for pat in (r'"edge_media_to_caption":\{"edges":\[\{"node":\{"text":"((?:[^"\\]|\\.){0,80})',
                    r'"caption":\{"text":"((?:[^"\\]|\\.){0,80})'):
            print(f"  {pat[:48]:<50} {re.findall(pat, html)[:2]}")

        print("\n--- visible text (first 400) ---")
        print((await page.inner_text("body"))[:400].replace("\n", " | "))

        await s.shot(f"inspect-{kind}")


if __name__ == "__main__":
    asyncio.run(main())
