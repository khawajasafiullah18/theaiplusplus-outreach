"""Probe how Instagram exposes an active Story, across Chrome/UA variations.

You said you also cannot see whether an account has a story, so this script
answers that empirically on your own logged-in session:

  * It prints the real Chrome version and the UA the page reports.
  * It looks for every known story marker on a profile: JSON payload flags,
    a story ring on the header avatar, and the /stories/<user>/ viewer.
  * It repeats the check under different user agents (desktop Chrome, an older
    Chrome UA, and an Android webview UA) so you can see whether the marker is
    version/UA dependent or simply not rendered for accounts you don't follow.

Usage:
    .\\.venv\\Scripts\\python.exe scripts/probe_story.py [username ...]

If no usernames are given, a small built-in list is used. This only reads pages;
it never sends a DM.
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
from apps.api.db import init_db  # noqa: E402

# Desktop Chrome current, a deliberately old Chrome UA, and Android webview.
USER_AGENTS = [
    ("chrome-latest (as reported)", None),
    ("chrome-114-desktop",
     "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"),
    ("android-webview",
     "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36"),
]

DEFAULT_TARGETS = ["instagram", "natgeo"]


async def probe(client: InstagramClient, username: str) -> dict:
    """Collect every story marker we know about for one profile."""
    html = await client.page.content()
    keys = {}
    for key in InstagramClient.STORY_JSON_KEYS:
        import re

        m = re.search(rf'"{key}"\s*:\s*(true|false)', html)
        if m:
            keys[key] = m.group(1)

    dom = await client.page.evaluate(InstagramClient.AVATAR_STORY_JS)
    viewer = await client._probe_story_viewer(username)
    return {"json_keys": keys, "dom": dom, "viewer": viewer}


async def main() -> None:
    init_db()
    usernames = sys.argv[1:] or DEFAULT_TARGETS

    async with BrowserSession(settings.cdp_url, settings.artifacts_dir,
                              "story-probe") as session:
        client = InstagramClient(session)

        try:
            version = await session.page.context.browser.version
        except Exception:  # noqa: BLE001
            version = "unknown"
        ua = await session.page.evaluate("() => navigator.userAgent")
        print(f"Chrome build : {version}")
        print(f"Default UA   : {ua}\n")

        for label, ua_override in USER_AGENTS:
            print("=" * 72)
            print(f"UA profile: {label}")
            if ua_override:
                try:
                    await session.page.set_extra_http_headers({"User-Agent": ua_override})
                except Exception as exc:  # noqa: BLE001
                    print(f"  could not set UA: {exc}")
            for username in usernames:
                try:
                    await session.goto(f"https://www.instagram.com/{username}/")
                    await session.pause(1.5, 2.5)
                    result = await probe(client, username)
                    print(f"\n  @{username}")
                    print(f"    JSON story flags : {result['json_keys'] or 'none'}")
                    dom = result["dom"]
                    if dom.get("ok"):
                        print(f"    avatar ring      : {dom.get('ring')} "
                              f"({dom.get('note') or 'no marker'})")
                    else:
                        print(f"    avatar ring      : unreadable ({dom.get('why')})")
                    print(f"    viewer probe     : {result['viewer']}")
                except Exception as exc:  # noqa: BLE001
                    print(f"\n  @{username}: {type(exc).__name__}: {exc}")
            if ua_override:
                try:
                    await session.page.set_extra_http_headers({})
                except Exception:  # noqa: BLE001
                    pass

    print("\nDone. If every UA profile reports the same (usually 'unknown'), the")
    print("marker is data-driven, not Chrome-version dependent — Instagram does not")
    print("render story rings for accounts this session does not follow.")


if __name__ == "__main__":
    asyncio.run(main())
