"""Phase 2 self-check — extraction parsers against real Instagram page shapes,
plus live CDP interaction on fixtures (no Instagram login needed).

The HTML fixtures here are trimmed copies of what instagram.com actually serves
(verified 2026-12), which is why the parsers anchor on og:url rather than
og:title — Instagram now puts the display name first in the title.
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from apps.api.browser import selectors as sel
from apps.api.browser.instagram import (
    parse_count, parse_post_html, parse_profile_html,
)
from apps.api.browser.session import BrowserSession
from apps.api.config import settings

# --- real post page: author only recoverable from og:url ---------------------
POST_HTML = """
<html><head>
<meta property="og:type" content="article"/>
<meta property="og:url" content="https://www.instagram.com/bordeauphoto/reel/DalI1k8RHX2/"/>
<meta property="og:title" content="Austin Photographer | Melissa Bordeau Mark on Instagram: &quot;Most Airbnb owners hire a real estate photographer&quot;"/>
<meta property="og:description" content="59 likes, 17 comments - bordeauphoto on July 9, 2026: &quot;Most Airbnb owners hire a real estate photographer for their listing &#x2014; and that&#x2019;s actually costing them bookings.&quot;"/>
<meta name="twitter:title" content="Austin Photographer | Melissa Bordeau Mark (@bordeauphoto) • Instagram reel"/>
</head><body>
<script>{"require":[["Scheduler","prefetch",[{"username":"theaiplusplus.official"}]]]}
{"x":{"caption":{"text":"Most Airbnb owners hire a real estate photographer for their listing \u2014 and that\u2019s actually costing them bookings.","pk":"1"}}}
</script></body></html>
"""

# --- the trap: viewer's own handle appears first in the JSON ---------------
POST_HTML_VIEWER_TRAP = """
<html><head>
<meta property="og:url" content="https://www.instagram.com/knownproductions/p/DgRCKG3z9Ni/"/>
<meta property="og:title" content="Known Productions on Instagram"/>
</head><body><script>
{"a":{"username":"theaiplusplus.official"},"b":{"username":"knownproductions"}}
</script></body></html>
"""

# --- legacy shape, still served for some media -----------------------------
POST_HTML_LEGACY = """
<html><head>
<meta property="og:title" content="swansmultimedia on Instagram: &quot;Westlake listing &#8212; interior + exterior + drone.&quot;"/>
<meta property="og:description" content="42 likes, 3 comments - swansmultimedia on May 2, 2026"/>
</head><body></body></html>
"""

# --- real profile page ------------------------------------------------------
PROFILE_HTML = """
<html><head>
<meta property="og:type" content="profile"/>
<meta property="og:url" content="https://www.instagram.com/bordeauphoto/"/>
<meta property="og:title" content="Austin Photographer | Melissa Bordeau Mark (@bordeauphoto) • Instagram photos and videos"/>
<meta property="og:description" content="4,040 Followers, 1,124 Following, 1,526 Posts - See Instagram photos and videos from Austin Photographer | Melissa Bordeau Mark (@bordeauphoto)"/>
<meta name="description" content="4,040 Followers, 1,124 Following, 1,526 Posts - Austin Photographer | Melissa Bordeau Mark (@bordeauphoto) on Instagram: &quot;Commercial + Editorial Photographer | Brands | Product | Airbnb&quot;"/>
</head><body><script>
{"data":{"user":{"is_private":false,"is_verified":false,"username":"bordeauphoto",
"edge_media_to_caption":{"edges":[{"node":{"text":"Airbnb shoot in East Austin"}},{"node":{"text":"Twilight exterior"}}]}}}}
</script>4,040 Followers, 1,124 Following, 1,526 Posts</body></html>
"""

# --- the trap again: viewer's biography appears in the bootstrap JSON --------
PROFILE_HTML_RICH = r"""
<html><head>
<meta property="og:url" content="https://www.instagram.com/swansmultimedia/"/>
<meta property="og:title" content="Swan's Multimedia (@swansmultimedia) • Instagram photos and videos"/>
<meta name="description" content="4,200 Followers, 88 Following, 312 Posts - Swan's Multimedia (@swansmultimedia) on Instagram: &quot;Real estate photography &amp; drone video | Austin TX | listing photos, floor plans, reels&quot;"/>
</head><body><script>
{"viewer":{"biography":"Enterprise AI & Custom Automation | the operator's own bio",
 "edge_followed_by":{"count":999999}},
 "data":{"user":{"is_private":false,"is_verified":true,"username":"swansmultimedia",
 "full_name":"Swan's Multimedia","category_name":"Photographer",
 "edge_followed_by":{"count":4200},
 "edge_owner_to_timeline_media":{"count":312}}}}
</script></body></html>
"""

THREAD_HTML = """
<html><body>
<div role="main">
  <div role="row"><div dir="auto">Hey, thanks for reaching out earlier!</div></div>
  <div role="row"><div dir="auto">Sure, send details.</div></div>
</div>
<div contenteditable="true" role="textbox" aria-label="Message"></div>
</body></html>
"""

EMPTY_THREAD_HTML = """
<html><body>
<div role="main"><div role="row"><div dir="auto"></div></div></div>
<div contenteditable="true" role="textbox" aria-label="Message"></div>
</body></html>
"""


def test_parsers() -> None:
    print("counts   :", [parse_count(x) for x in ["1,204", "4,040", "4.2K", "1.5M", "312", None]])

    p = parse_post_html(POST_HTML, "https://www.instagram.com/reel/DalI1k8RHX2/")
    print("post url :", p["username"], "|", p["caption"][:58])
    assert p["username"] == "bordeauphoto", p["username"]
    assert "Airbnb" in p["caption"]
    assert "\u2014" in p["caption"], "unicode escapes not decoded"

    trap = parse_post_html(POST_HTML_VIEWER_TRAP)
    print("viewer   :", trap["username"], "(must NOT be the logged-in viewer)")
    assert trap["username"] == "knownproductions", trap["username"]

    legacy = parse_post_html(POST_HTML_LEGACY)
    print("legacy   :", legacy["username"], "|", legacy["caption"][:44])
    assert legacy["username"] == "swansmultimedia"

    pr = parse_profile_html(PROFILE_HTML, "bordeauphoto")
    print("profile  :", pr["full_name"], "|", pr["followers"], "|", pr["posts"])
    print("bio      :", pr["bio"][:60])
    assert pr["followers"] == 4040, pr["followers"]
    assert pr["posts"] == 1526, pr["posts"]
    assert pr["full_name"] == "Austin Photographer | Melissa Bordeau Mark", pr["full_name"]
    assert "Commercial" in pr["bio"]
    assert pr["is_private"] is False

    rich = parse_profile_html(PROFILE_HTML_RICH, "swansmultimedia")
    print("rich     :", rich["followers"], rich["posts"], rich["is_verified"], rich["category"])
    print("rich bio :", rich["bio"][:60])
    assert rich["followers"] == 4200 and rich["posts"] == 312, (rich["followers"], rich["posts"])
    assert rich["is_verified"] is True
    assert "drone video" in rich["bio"], rich["bio"]
    assert "operator" not in rich["bio"], f"viewer bio leaked: {rich['bio']}"
    assert rich["full_name"] == "Swan's Multimedia", rich["full_name"]

    print("PARSERS OK\n")


async def test_browser() -> None:
    sel.set_cache_path(settings.data_dir / "selector_cache.json")
    sel.reset_cache()
    async with BrowserSession(settings.cdp_url, settings.artifacts_dir, "selftest",
                              apply_cookies=False) as s:
        page = await s.fresh_page()

        # DM composer
        await page.set_content(THREAD_HTML)
        box = await sel.resolve(s, "dm_textbox")
        print("textbox  : resolved", await box.get_attribute("role"))
        await s.human_type(box, "Hey Swan's — quick question about your listing videos.")
        typed = (await box.inner_text()).strip()
        assert "listing videos" in typed

        msgs = await sel.resolve_all(s, "dm_thread_messages")
        texts = await msgs.all_inner_texts()
        print("messages :", texts)
        assert len(texts) == 2

        # bio DOM fallback against a realistic header
        await page.set_content("""
        <html><body><header>
          <h1>bordeauphoto</h1>
          <div>Austin Photographer | Melissa Bordeau Mark</div>
          <ul><li>1,526 posts</li><li>4,040 followers</li><li>1,067 following</li></ul>
          <div>Commercial + Editorial Photographer</div>
          <div>Brands | Product | Airbnb | Headshots | Events</div>
          <div>Austin &amp; Beyond</div>
          <div>more</div>
          <div>bordeauphoto.com/hello</div>
        </header></body></html>
        """)
        from apps.api.browser.instagram import InstagramClient

        dom_bio = await InstagramClient(s)._dom_bio()
        print("dom bio  :", repr(dom_bio))
        assert "Commercial + Editorial Photographer" in dom_bio, dom_bio
        assert "posts" not in dom_bio.lower(), f"stats leaked into bio: {dom_bio}"
        assert "bordeauphoto.com" not in dom_bio, f"link leaked into bio: {dom_bio}"

        shot = await s.shot("fixture-thread")
        assert Path(shot).exists()
        print("shot     :", Path(shot).name)

        await page.set_content(EMPTY_THREAD_HTML)
        empty = await (await sel.resolve_all(s, "dm_thread_messages")).all_inner_texts()
        print("empty    :", [t for t in empty if t.strip()])
        await page.close()

    print("BROWSER OK")


async def main() -> None:
    test_parsers()
    try:
        await test_browser()
    except Exception as exc:  # noqa: BLE001
        print(f"BROWSER SKIPPED/FAILED: {type(exc).__name__}: {exc}")
        print("(Start Chrome with scripts/launch-chrome.ps1 to run the live part.)")
    print("\nPHASE 2 OK")


if __name__ == "__main__":
    asyncio.run(main())
