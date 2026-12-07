"""Instagram actions over CDP.

Extraction philosophy: prefer structured data Instagram already embeds
(``og:*`` meta tags and the bootstrap JSON in script tags) over CSS paths,
because those survive every redesign. DOM selectors are only used where there
is no structured alternative, and always through the self-healing resolver.
"""
from __future__ import annotations

import json
import re
import time
from html import unescape as html_unescape
from typing import Any
from urllib.parse import urlsplit

from . import selectors as sel
from .session import BrowserSession

BASE = "https://www.instagram.com"

COUNTS = {
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
}

# Path segments that are Instagram routes, never handles.
RESERVED_PATHS = {
    "explore", "reels", "reel", "p", "popular", "stories", "direct", "accounts",
    "about", "legal", "developer", "directory", "web", "tv", "audio", "topics",
    "challenge", "session", "emails", "oauth", "api", "graphql", "static",
    "your_activity", "instagram_lite", "lite", "help", "press", "jobs",
}

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{2,30}$")


def parse_count(raw: str | None) -> int | None:
    if not raw:
        return None
    s = raw.strip().replace(",", "").replace(" ", "")
    m = re.match(r"^([\d.]+)\s*([kmb])?$", s, re.I)
    if not m:
        return None
    try:
        val = float(m.group(1))
    except ValueError:
        return None
    mult = COUNTS.get((m.group(2) or "").lower(), 1)
    return int(val * mult)


def _unescape(raw: str) -> str:
    try:
        return json.loads(f'"{raw}"')
    except Exception:  # noqa: BLE001
        return raw.replace("\\n", "\n").replace('\\"', '"').replace("\\/", "/")


def _grabbed(html: str, pattern: str, limit: int = 1) -> list[str]:
    return [_unescape(m) for m in re.findall(pattern, html)[:limit]]


def _meta(html: str, prop: str) -> str:
    """Read a meta tag by property or name, HTML-unescaped."""
    for attr in ("property", "name"):
        m = re.search(
            rf'<meta[^>]+{attr}="{re.escape(prop)}"[^>]+content="([^"]*)"', html)
        if m:
            return html_unescape(m.group(1))
        m = re.search(
            rf'<meta[^>]+content="([^"]*)"[^>]+{attr}="{re.escape(prop)}"', html)
        if m:
            return html_unescape(m.group(1))
    return ""


def _valid_username(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().strip("/").lstrip("@")
    if not USERNAME_RE.match(v):
        return None
    if v.lower() in RESERVED_PATHS:
        return None
    return v.lower()


def _username_from_og_url(url: str) -> str | None:
    """`https://www.instagram.com/<handle>/reel/<code>/` — handle is segment 0."""
    try:
        segments = [s for s in urlsplit(url).path.split("/") if s]
    except Exception:  # noqa: BLE001
        return None
    return _valid_username(segments[0]) if segments else None


# --- pure parsers (unit-testable without a browser) -------------------------
def parse_post_html(html: str, post_url: str = "") -> dict[str, Any]:
    """Extract the *post author*.

    Order matters. Instagram's og:title no longer starts with the handle
    (it is now "<display name> on Instagram: …"), so og:url — which is always
    ``/<handle>/reel/<code>/`` — is the primary source.
    """
    username: str | None = None

    og_url = _meta(html, "og:url")
    if og_url:
        username = _username_from_og_url(og_url)

    if not username:
        for prop in ("og:title", "twitter:title"):
            val = _meta(html, prop)
            if not val:
                continue
            # "Austin Photographer | Melissa Bordeau Mark (@bordeauphoto) • Instagram reel"
            m = re.search(r"\(@([A-Za-z0-9._]{2,30})\)", val)
            if m:
                username = _valid_username(m.group(1))
                break
            # legacy: "handle on Instagram: ..."
            m = re.match(r"^@?([A-Za-z0-9._]{2,30})\s+on Instagram", val)
            if m:
                username = _valid_username(m.group(1))
                break

    if not username:
        desc = _meta(html, "og:description")
        # "59 likes, 17 comments - bordeauphoto on July 9, 2026: "…""
        m = re.search(
            r"-\s*@?([A-Za-z0-9._]{2,30})\s+on\s+\w+\s+\d{1,2},\s+\d{4}", desc)
        if m:
            username = _valid_username(m.group(1))

    if not username:
        for m in re.finditer(r'"username":"([A-Za-z0-9._]{2,30})"', html):
            cand = _valid_username(m.group(1))
            if cand:
                username = cand
                break

    caption = ""
    for pattern in (
        r'"caption":\{"text":"((?:[^"\\]|\\.)*)"',
        r'"edge_media_to_caption":\{"edges":\[\{"node":\{"text":"((?:[^"\\]|\\.)*)"',
    ):
        got = _grabbed(html, pattern)
        if got:
            caption = got[0]
            break
    if not caption:
        desc = _meta(html, "og:description")
        m = re.search(r"on\s+\w+\s+\d{1,2},\s+\d{4}:\s*\"(.*)$", desc)
        if m:
            caption = m.group(1)
    if not caption:
        title = _meta(html, "og:title")
        m = re.search(r'on Instagram:\s*"?(.*)$', title)
        if m:
            caption = m.group(1).strip().rstrip('"')

    if not username:
        raise RuntimeError(f"Could not determine author for {post_url or 'post'}")

    return {"username": username, "caption": caption.strip()[:400],
            "post_url": post_url}


def parse_profile_html(html: str, username: str) -> dict[str, Any]:
    og_url = _meta(html, "og:url")
    resolved = (_username_from_og_url(og_url) if og_url else None) \
        or _valid_username(username) or username.lstrip("@").lower()

    # og:title: "Austin Photographer | Melissa Bordeau Mark (@bordeauphoto) • Instagram photos…"
    title = _meta(html, "og:title")
    full_name = re.sub(r"\s*•\s*Instagram.*$", "", title).strip()
    full_name = re.sub(r"\s*\(@[^)]+\)\s*$", "", full_name).strip()

    bio = ""
    # NOTE: never read the first "biography":"…" in the payload — Instagram puts
    # the *logged-in viewer's* own account first in the bootstrap JSON, so that
    # would label every lead with the operator's bio. Use the meta description,
    # and let the caller override with the rendered header (authoritative).
    for prop in ("description", "og:description"):
        desc = _meta(html, prop)
        if not desc:
            continue
        m = re.search(r'on Instagram:\s*"(.*)$', desc)
        if m:
            bio = m.group(1)
            break
    if "See Instagram photos" in bio and len(bio) < 120:
        bio = ""

    followers = None
    m = re.search(r"([\d.,]+[KMB]?)\s+[Ff]ollowers", html)
    if m:
        followers = parse_count(m.group(1))

    posts = None
    m = re.search(r"([\d.,]+[KMB]?)\s+[Pp]osts", html)
    if m:
        posts = parse_count(m.group(1))

    if followers is None:
        m = re.search(r'"edge_followed_by":\{"count":(\d+)\}', html)
        if m:
            followers = int(m.group(1))
    if posts is None:
        m = re.search(r'"edge_owner_to_timeline_media":\{"count":(\d+)', html)
        if m:
            posts = int(m.group(1))

    captions = _grabbed(html, r'"edge_media_to_caption":\{"edges":\[\{"node":\{"text":"((?:[^"\\]|\\.)*)"', limit=5)
    if not captions:
        captions = _grabbed(html, r'"caption":\{"text":"((?:[^"\\]|\\.)*)"', limit=5)

    category = ""
    got = _grabbed(html, r'"category_name":"((?:[^"\\]|\\.)*)"')
    if got:
        category = got[0]

    # --- website link in bio (spec: the whole campaign is for shops without one)
    website_link = ""
    for pattern in (
        r'"external_url":"((?:[^"\\]|\\.)*)"',
        r'"external_url":\s*"((?:[^"\\]|\\.)*)"',
    ):
        got = _grabbed(html, pattern)
        if got:
            website_link = _unescape(got[0])
            break
    if not website_link:
        # Fall back to a link the operator typed into the bio text.
        bio_text = bio or ""
        m = re.search(r"(?:https?://)?(?:www\.)?"
                      r"([a-z0-9][a-z0-9-]{1,60}\.(?:com|net|org|co|io|biz|shop|store|us|uk|ca|de|"
                      r"site|online|studio|design|agency|link|bio))(?:/\S*)?", bio_text, re.I)
        if m and not re.search(r"instagram\.com|facebook\.com|linktr\.ee|tiktok\.com",
                               m.group(0), re.I):
            website_link = m.group(0).strip()

    # --- most recent post timestamp (activity signal + scoring)
    last_post_at = ""
    ts = _grabbed(html, r'"taken_at_timestamp":\s*(\d{9,12})')
    if not ts:
        ts = _grabbed(html, r'"taken_at":\s*(\d{9,12})')
    if ts:
        try:
            from datetime import datetime, timezone

            last_post_at = datetime.fromtimestamp(
                int(ts[0]), tz=timezone.utc).isoformat(timespec="seconds")
        except (ValueError, OSError):
            last_post_at = ""

    return {
        "username": resolved,
        "full_name": full_name,
        "profile_url": f"{BASE}/{resolved}/",
        "bio": bio[:1200],
        "followers": followers,
        "posts": posts,
        "is_private": bool(re.search(r'"is_private":\s*true', html)),
        "is_verified": bool(re.search(r'"is_verified":\s*true', html)),
        "category": category,
        "website_link": website_link[:300],
        "last_post_at": last_post_at,
        "recent_captions": " | ".join(captions)[:900],
    }


class InstagramClient:
    def __init__(self, session: BrowserSession):
        self.s = session
        self.page = session.page

    # --- auth ---------------------------------------------------------------
    async def login_state(self) -> dict[str, Any]:
        await self.s.goto(f"{BASE}/")
        body = (await self.page.inner_text("body"))[:1500]
        logged_in = bool(
            await self.page.locator(
                'svg[aria-label="Home"], a[href="/direct/inbox/"], '
                'svg[aria-label="New post"]'
            ).count()
        )
        if "/accounts/login" in self.page.url:
            logged_in = False
        return {
            "logged_in": logged_in,
            "handle": await self.s.current_handle(),
            "url": self.page.url,
            "body_hint": body[:180],
        }

    # --- discovery ----------------------------------------------------------
    async def search_hashtag(self, tag: str, limit: int = 30) -> list[str]:
        tag = tag.lstrip("#")
        await self.s.goto(f"{BASE}/explore/tags/{tag}/")
        await self.s.pause(1.5, 3.0)

        if "/accounts/login" in self.page.url:
            raise PermissionError("Instagram served the login wall — session is not authenticated.")

        found: list[str] = []
        seen: set[str] = set()
        stagnant = 0

        for _ in range(6):
            hrefs = await self.page.eval_on_selector_all(
                "a[href*='/p/'], a[href*='/reel/']",
                "els => els.map(e => e.getAttribute('href'))",
            )
            before = len(found)
            for h in hrefs or []:
                if not h:
                    continue
                m = re.match(r"^/(p|reel)/([A-Za-z0-9_-]+)/?", h)
                if not m:
                    continue
                url = f"{BASE}/{m.group(1)}/{m.group(2)}/"
                if url in seen:
                    continue
                seen.add(url)
                found.append(url)
            if len(found) == before:
                stagnant += 1
                if stagnant >= 2:
                    break
            if len(found) >= limit:
                break
            await self.page.mouse.wheel(0, 2200)
            await self.s.pause(1.0, 2.2)

        return found[:limit]

    async def post_author(self, post_url: str) -> dict[str, Any]:
        await self.s.goto(post_url)
        await self.s.pause(1.0, 2.0)
        html = await self.page.content()
        if "/accounts/login" in self.page.url:
            raise PermissionError("Instagram served the login wall.")
        return parse_post_html(html, post_url)

    # --- profile ------------------------------------------------------------
    BIO_JS = """
    () => {
      const clean = (s) => (s || "").replace(/\\u00a0/g, " ").trim();
      const header = document.querySelector("header");
      if (!header) return "";
      const lines = clean(header.innerText).split("\\n").map(clean).filter(Boolean);
      const statRe = /^[\\d.,]+[KMB]?\\s+(posts|followers|following)$/i;
      const stopRe = /^(follow|following|message|more|see translation|verified|edit profile|professional dashboard)$/i;
      let start = lines.findIndex((l) => statRe.test(l));
      if (start < 0) start = 0;
      const out = [];
      for (const line of lines.slice(start + 1)) {
        if (statRe.test(line)) continue;
        if (stopRe.test(line)) break;
        if (/^https?:\\/\\//i.test(line)) break;
        if (/^[\\w.-]+\\.[a-z]{2,}(\\/|$)/i.test(line) && !line.includes(" ")) continue;
        out.push(line);
        if (out.length >= 10) break;
      }
      return out.join("\\n").slice(0, 1200);
    }
    """

    async def _dom_bio(self) -> str:
        try:
            return (await self.page.evaluate(self.BIO_JS)) or ""
        except Exception:  # noqa: BLE001
            return ""

    async def profile(self, username: str, *, detect_story: bool = True,
                      probe_story_viewer: bool = False) -> dict[str, Any]:
        username = username.lstrip("@").lower()
        await self.s.goto(f"{BASE}/{username}/")
        await self.s.pause(1.2, 2.4)
        if "/accounts/login" in self.page.url:
            raise PermissionError("Instagram served the login wall.")
        html = await self.page.content()
        data = parse_profile_html(html, username)

        # The rendered header is the only place Instagram reliably exposes the
        # target's bio — the JSON copy belongs to whoever is logged in.
        dom = await self._dom_bio()
        if dom:
            data["bio"] = dom

        if detect_story:
            story = await self.story_signal(username, probe_viewer=probe_story_viewer)
            data["has_story"] = (
                True if story["state"] == "yes"
                else False if story["state"] == "no"
                else None
            )
            data["story_state"] = story["state"]
            data["story_evidence"] = story["evidence"]
        return data

    # --- active story -------------------------------------------------------
    # Instagram has no single documented marker for "this account has an active
    # story". Three independent strategies are tried in order of reliability;
    # if none is conclusive the result is "unknown", which awards no points and
    # never pretends a story exists.
    STORY_JSON_KEYS = ("has_active_story", "is_active_story", "has_story",
                       "has_unseen_story", "show_story_ring")

    # Find the avatar in the *profile header* and look for a story ring. The
    # ring is rendered as a canvas/overlay sibling of the avatar image; a
    # logged-in viewer's own ring lives in the nav rail, which this ignores.
    AVATAR_STORY_JS = """
    () => {
      const header = document.querySelector("header section") || document.querySelector("header");
      if (!header) return { ok: false, why: "no header" };
      const imgs = Array.from(header.querySelectorAll("img"));
      const avatar = imgs.find(i => (i.alt || "").toLowerCase().includes("profile picture"))
                  || imgs[0];
      if (!avatar) return { ok: false, why: "no avatar" };
      let node = avatar;
      let ring = false;
      let note = "";
      for (let i = 0; i < 4 && node; i++) {
        if (node.querySelector && node.querySelector("canvas")) { ring = true; note = "canvas in avatar ancestor " + i; break; }
        const lbl = (node.getAttribute && (node.getAttribute("aria-label") || "")) || "";
        if (/story/i.test(lbl)) { ring = true; note = "aria-label story"; break; }
        if (node.className && /story/i.test(String(node.className))) { ring = true; note = "story class"; break; }
        node = node.parentElement;
      }
      return { ok: true, avatar: true, ring, note,
               headerText: (header.innerText || "").slice(0, 400) };
    }
    """

    async def story_signal(self, username: str, *, probe_viewer: bool = False) -> dict[str, Any]:
        """Return ``{state: yes|no|unknown, evidence, strategy}`` for a profile.

        Strategy order:
          1. Embedded JSON flags (authoritative when present).
          2. The header avatar story ring (visual truth when the client renders it).
          3. Optional viewer probe — only when explicitly requested, because it
             costs a navigation and often 404s for accounts we do not follow.
        """
        html = ""
        try:
            html = await self.page.content()
        except Exception:  # noqa: BLE001
            html = ""

        for key in self.STORY_JSON_KEYS:
            m = re.search(rf'"{key}"\s*:\s*(true|false)', html)
            if m:
                yes = m.group(1) == "true"
                return {"state": "yes" if yes else "no",
                        "evidence": f"JSON {key}={m.group(1)}", "strategy": "json"}

        try:
            dom = await self.page.evaluate(self.AVATAR_STORY_JS)
        except Exception:  # noqa: BLE001
            dom = {"ok": False, "why": "evaluate failed"}

        if dom.get("ok") and dom.get("avatar"):
            if dom.get("ring"):
                return {"state": "yes", "evidence": f"DOM ring ({dom.get('note')})",
                        "strategy": "dom"}
            # A missing ring is *not* proof of no story: Instagram web does not
            # render story rings for accounts the session does not follow, which
            # is why the same profile looks story-less in the browser too. Say
            # "unknown" instead of claiming a false negative.
            return {"state": "unknown",
                    "evidence": "no ring rendered (Instagram web may not expose it)",
                    "strategy": "dom"}

        if probe_viewer:
            state = await self._probe_story_viewer(username)
            if state:
                return state

        return {"state": "unknown",
                "evidence": f"no story signal ({dom.get('why') or 'no marker'})",
                "strategy": "none"}

    async def _probe_story_viewer(self, username: str) -> dict[str, Any] | None:
        """Open the story viewer and see whether it actually loads a story.

        A real story shows progress bars over media; a missing one either 404s,
        redirects to the profile, or shows a "story unavailable" empty state.
        """
        try:
            await self.s.goto(f"{BASE}/stories/{username}/")
            await self.s.pause(1.5, 2.5)
            url = self.page.url
            if "/stories/" not in url:
                return {"state": "no", "evidence": f"redirected to {url[:80]}",
                        "strategy": "viewer"}
            info = await self.page.evaluate("""
            () => {
              const body = (document.body.innerText || '').toLowerCase();
              const unavailable = /story (is )?(no longer )?unavailable|this story is unavailable|story isn't available/.test(body);
              const bars = document.querySelectorAll("div[role='progressbar'], [aria-label*='progress' i]").length;
              const paused = document.querySelectorAll("div[role='dialog']").length > 0;
              return { unavailable, bars, paused };
            }
            """)
            if info.get("unavailable"):
                return {"state": "no", "evidence": "story viewer says unavailable",
                        "strategy": "viewer"}
            if info.get("paused") and info.get("bars", 0) > 0:
                return {"state": "yes", "evidence": "story progress bars rendered",
                        "strategy": "viewer"}
            if info.get("paused"):
                return {"state": "yes", "evidence": "story dialog opened",
                        "strategy": "viewer"}
            return {"state": "no", "evidence": "no story dialog", "strategy": "viewer"}
        except Exception as exc:  # noqa: BLE001
            return {"state": "unknown", "evidence": f"viewer failed: {exc}",
                    "strategy": "viewer"}

    # --- replies to customer comments ---------------------------------------
    COMMENT_AUTHORS_JS = """
    (business) => {
      // Comments live under the post's <ul>; the caption is not in a comment li.
      const roots = Array.from(document.querySelectorAll("ul")).filter(
        ul => ul.querySelector("li a[href^='/'"));
      if (!roots.length) return { ok: false, why: "no comment list" };
      const authors = [];
      let items = 0;
      for (const ul of roots) {
        for (const li of ul.querySelectorAll("li")) {
          const link = li.querySelector("a[href^='/']");
          if (!link) continue;
          const h = (link.getAttribute("href") || "").split("/").filter(Boolean)[0];
          if (!h) continue;
          const text = (li.innerText || "").trim();
          if (text.length < 1) continue;
          items++;
          authors.push(h.toLowerCase());
        }
      }
      const uniq = Array.from(new Set(authors));
      const target = (business || "").toLowerCase();
      const hits = authors.filter(a => a === target).length;
      return { ok: items > 0, items, uniq: uniq.slice(0, 60), hits,
               why: items > 0 ? "" : "comment list empty" };
    }
    """

    async def replies_to_comments(self, username: str,
                                  post_url: str | None = None) -> dict[str, Any]:
        """Verify whether the business replies inside its own comment threads.

        Costs one post visit. Returns ``{state: yes|no|unknown, evidence}``:
          * yes — the business handle appears as a comment author (a reply)
          * no  — comments were readable and the business never replied
          * unknown — the post or comment list could not be read
        """
        username = username.lstrip("@").lower()
        opened = False
        try:
            if post_url:
                await self.s.goto(post_url)
                opened = True
            else:
                link = await sel.try_resolve(self.s, "post_link")
                if link is not None:
                    href = await link.get_attribute("href") or ""
                    if href:
                        await self.s.goto("https://www.instagram.com" + href
                                          if href.startswith("/") else href)
                        opened = True
            if not opened:
                return {"state": "unknown", "evidence": "could not open a post"}
            await self.s.pause(1.5, 2.5)
            if "/accounts/login" in self.page.url:
                return {"state": "unknown", "evidence": "login wall on post"}

            # Expand "view more comments" up to a few times.
            for _ in range(3):
                try:
                    clicked = await self.page.evaluate("""
                    () => {
                      const btns = Array.from(document.querySelectorAll("button, div[role='button']"));
                      const t = btns.find(b => /view (more|all) comments|load more comments/i.test(b.innerText || ""));
                      if (t) { t.click(); return true; }
                      return false;
                    }
                    """)
                except Exception:  # noqa: BLE001
                    clicked = False
                if not clicked:
                    break
                await self.s.pause(0.8, 1.4)

            info = await self.page.evaluate(self.COMMENT_AUTHORS_JS, username)
        except Exception as exc:  # noqa: BLE001
            return {"state": "unknown", "evidence": f"comment scan failed: {exc}"}

        if not info.get("ok"):
            return {"state": "unknown",
                    "evidence": info.get("why") or "comment list not readable"}
        if info.get("hits", 0) > 0:
            return {"state": "yes",
                    "evidence": f"@{username} replied in comments "
                                f"({info['hits']} of {info['items']} comments)"}
        return {"state": "no",
                "evidence": f"{info['items']} comments read, @{username} never replied"}

    # --- inbox --------------------------------------------------------------
    SEARCH_BOX = "input[name='searchInput'], input[placeholder='Search']"

    # Chrome strings that show up in a DM pane and must never count as a
    # previous message (otherwise every fresh thread looks "already contacted").
    UI_NOISE = {
        "message", "messages", "send", "send message", "reply", "type a message",
        "your message", "enter", "search", "new message", "no messages",
        "no messages yet", "say hi", "seen", "delivered", "react", "share",
        "not now", "turn on", "photo", "voice clip", "attach", "like", "more",
        "message...", "requests", "chats", "your note", "drop a song…",
        "drop a song...", "view profile", "details", "info", "add", "notes",
    }

    # Instagram states this explicitly when a conversation has no messages.
    # It is a *positive* signal, which makes it far more trustworthy than
    # inferring emptiness from a text-node count of zero.
    EMPTY_THREAD_PHRASES = (
        "chats will appear here after you send or receive a message",
        "chats and calls will appear here",
        "messages will appear here after you send or receive a message",
        "no messages yet",
        "say hi to",
        "your messages and calls are end-to-end encrypted",
    )

    # Climb from the composer to the conversation pane. Instagram nests the
    # thread pane as an ancestor of the composer while the inbox sidebar is a
    # *sibling*, so this never picks up another conversation's preview text.
    # Whatever survives chrome-stripping is prior message content.
    EMPTY_PANE_JS = """
    (username) => {
      const ce = document.querySelector("div[contenteditable='true']");
      if (!ce) return { ok: false, why: "no composer" };
      const main = document.querySelector("div[role='main']") || document.body;
      const mw = main.getBoundingClientRect().width || window.innerWidth;
      const minH = Math.min(320, Math.max(220, window.innerHeight * 0.35));
      let pane = null;
      let el = ce;
      // The pane is ~12 levels above the composer. Climb until an ancestor is
      // tall enough to be the conversation pane; the first such ancestor is the
      // pane itself (one level higher starts including the inbox sidebar).
      for (let i = 0; i < 20 && el; i++) {
        const r = el.getBoundingClientRect();
        if (r.height >= minH && r.width >= Math.min(280, mw * 0.45)) { pane = el; break; }
        el = el.parentElement;
      }
      if (!pane) return { ok: false, why: "no pane" };
      const chrome = new Set([
        "view profile", "message...", "message…", "message", "instagram",
        "send", "like", "your note", "details", "info", "reply", "react",
        "share", "seen", "delivered", "search", "new message", "notes",
        "drop a song…", "drop a song...",
      ]);
      const u = (username || "").replace(/^@/, "").toLowerCase();
      const norm = (s) => s.replace(/\\s*·\\s*Instagram$/i, "").trim();
      const lines = (pane.innerText || "").split("\\n")
        .map((s) => norm(s.trim()))
        .filter(Boolean)
        .filter((s) => !chrome.has(s.toLowerCase()))
        .filter((s) => s.toLowerCase() !== u)
        .filter((s) => !/^\\d+\\s*[smhdw]$/i.test(s))
        .filter((s) => !/^(yesterday|today)$/i.test(s));
      return { ok: true, leftover: lines.join("\\n").slice(0, 1200), lines: lines.length };
    }
    """

    async def _dismiss_dialogs(self) -> None:
        """Notification prompts steal pointer events from the DM search box."""
        for label in ("Not Now", "Not now", "Cancel", "Dismiss"):
            try:
                btn = self.page.get_by_role("button", name=label, exact=True).first
                if await btn.count() and await btn.is_visible():
                    await btn.click(timeout=1200)
                    await self.s.pause(0.3, 0.7)
            except Exception:  # noqa: BLE001
                continue

    # Pick the smallest role=button whose own text lines include the handle, then
    # click it from inside the page. Playwright clicks get intercepted by the
    # modal's animation wrapper; a synthetic click goes straight to React.
    CLICK_RESULT_JS = """
    (target) => {
      const rows = [...document.querySelectorAll("div[role='button'], div[role='option']")];
      const matches = rows.filter((r) => {
        const lines = (r.innerText || "").split("\\n").map((s) => s.trim());
        return lines.includes(target);
      });
      matches.sort((a, b) => (a.innerText || "").length - (b.innerText || "").length);
      const row = matches[0];
      if (!row) return null;
      row.scrollIntoView({ block: "center" });
      row.click();
      return (row.innerText || "").trim().replace(/\\n/g, " / ").slice(0, 80);
    }
    """

    async def _open_via_new_dm(self, username: str) -> bool:
        """The only flow that works on the current desktop layout.

        Instagram no longer renders a per-profile "Message" button for accounts
        you've never messaged, but ``/direct/new/`` searches by handle and
        navigates straight into the thread.
        """
        await self.s.goto(f"{BASE}/direct/new/")
        await self.s.pause(2.0, 3.0)
        await self._dismiss_dialogs()

        box = self.page.locator(self.SEARCH_BOX).first
        if not await box.count():
            raise RuntimeError(f"DM search box missing (url={self.page.url})")

        await box.focus()
        await self.page.keyboard.type(username, delay=80)
        await self.s.pause(2.0, 3.0)
        await self._dismiss_dialogs()

        picked = await self.page.evaluate(self.CLICK_RESULT_JS, username)
        if not picked:
            # Second pass: the list may still be rendering.
            await self.s.pause(1.5, 2.5)
            picked = await self.page.evaluate(self.CLICK_RESULT_JS, username)
        if not picked:
            seen = await self.page.evaluate(
                "() => [...document.querySelectorAll(\"div[role='button']\")]"
                ".map(e => (e.innerText||'').trim().replace(/\\n/g,' ')).filter(Boolean).slice(0,10)")
            raise RuntimeError(
                f"No search result matched @{username}; saw {seen}")

        for _ in range(20):
            if "/direct/t/" in self.page.url:
                return True
            await self.page.wait_for_timeout(500)
        return "/direct/t/" in self.page.url

        await self.s.pause(1.5, 2.5)
        for _ in range(20):
            if "/direct/t/" in self.page.url:
                return True
            await self.page.wait_for_timeout(500)
        return "/direct/t/" in self.page.url

    async def _open_via_profile(self, username: str) -> bool:
        await self.s.goto(f"{BASE}/{username}/")
        await self.s.pause(1.5, 2.5)
        await self.s.shot(f"profile-{username}")

        link = self.page.locator("a[href^='/direct/t/']").first
        if await link.count():
            await link.click(force=True, timeout=6000)
            return True

        for loc in (
            self.page.locator("div[role='button']").filter(
                has_text=re.compile(r"^Message$")).first,
            self.page.get_by_role("button", name="Message", exact=True).first,
        ):
            try:
                if await loc.count():
                    await loc.click(force=True, timeout=5000)
                    await self.s.pause(1.5, 2.5)
                    if "/direct/" in self.page.url:
                        return True
                    if await self.page.locator("div[contenteditable='true']").count():
                        return True
            except Exception:  # noqa: BLE001
                continue
        return False

    async def _read_thread(self) -> list[str]:
        raw: list[str] = []
        loc = await sel.try_resolve_all(self.s, "dm_thread_messages")
        if loc is not None:
            try:
                raw = await loc.all_inner_texts()
            except Exception:  # noqa: BLE001
                raw = []

        # Broader pass: some thread layouts wrap messages in rows without a
        # dir="auto" node. Cheap, and a false positive only makes us skip.
        if not [t for t in raw if (t or "").strip()]:
            try:
                raw = await self.page.eval_on_selector_all(
                    "div[role='main'] div[role='row']",
                    "els => els.map(e => (e.innerText || '').trim())")
            except Exception:  # noqa: BLE001
                raw = []

        out: list[str] = []
        for text in raw:
            t = (text or "").strip()
            if not t or t.lower() in self.UI_NOISE:
                continue
            # Header/empty-state lines would otherwise read as a prior message.
            if any(p in t.lower() for p in self.EMPTY_THREAD_PHRASES):
                continue
            if t.endswith("· Instagram") or t.endswith(" on Instagram"):
                continue
            out.append(t)
        return out[:40]

    async def _thread_state(self, username: str = "") -> dict[str, Any]:
        """Read the conversation pane and say how sure we are about it.

        ``determinate`` is the important field. ``has_prior`` is only meaningful
        when we could actually tell: an explicit empty-state marker, real message
        text, or a *structurally empty* conversation pane. When none of those
        hold we return ``determinate=False`` and the orchestrator skips the lead
        — a missed lead is cheap, a double DM to an existing conversation is not.
        """
        try:
            body = (await self.page.inner_text("body"))[:6000]
        except Exception:  # noqa: BLE001
            body = ""
        empty_state = any(p in body.lower() for p in self.EMPTY_THREAD_PHRASES)
        messages = await self._read_thread()

        # The composer's ancestor chain isolates the conversation pane from the
        # inbox sidebar (which is a sibling, never an ancestor). If that pane
        # holds nothing but header chrome, the thread is provably empty.
        pane: dict[str, Any] = {}
        try:
            pane = await self.page.evaluate(self.EMPTY_PANE_JS, username or "") or {}
        except Exception:  # noqa: BLE001
            pane = {}

        leftover = pane.get("leftover") if pane.get("ok") else None
        pane_empty = isinstance(leftover, str) and len(leftover.strip()) <= 2

        return {
            "messages": messages,
            "empty_state": empty_state,
            "determinate": empty_state or bool(messages) or pane_empty,
            "pane_leftover": leftover,
        }

    async def open_thread(self, username: str) -> dict[str, Any]:
        """Open (or start) the DM thread for a username. Returns existing messages."""
        username = username.lstrip("@").lower()

        opened = False
        errors: list[str] = []
        try:
            opened = await self._open_via_new_dm(username)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"new_dm: {type(exc).__name__}: {exc}")
            opened = False
        if not opened:
            try:
                opened = await self._open_via_profile(username)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"profile: {type(exc).__name__}: {exc}")
                opened = False

        if opened:
            # Give the conversation pane time to hydrate before reading it.
            for _ in range(20):
                if await self.page.locator("div[contenteditable='true']").count():
                    break
                await self.page.wait_for_timeout(500)
            await self.page.wait_for_timeout(600)
            await self._dismiss_dialogs()

        # Poll for a positive signal (empty-state marker or real messages).
        # Instagram hydrates the thread over a few seconds; sampling once was
        # producing false "indeterminate" results and skipping good leads.
        state = {"messages": [], "empty_state": False, "determinate": False}
        if opened:
            for _ in range(12):
                state = await self._thread_state(username)
                if state["determinate"]:
                    break
                await self._dismiss_dialogs()
                await self.page.wait_for_timeout(500)
        messages = state["messages"]

        return {
            "username": username,
            "url": self.page.url,
            "opened": opened,
            "errors": errors,
            "existing_messages": messages,
            "has_prior": len(messages) > 0,
            "empty_state": state["empty_state"],
            "determinate": state["determinate"],
            "pane_leftover": state.get("pane_leftover"),
            "screenshot": await self.s.shot(f"thread-{username}"),
        }

    # --- safety signals -----------------------------------------------------
    async def detect_rate_limit(self) -> bool:
        """Instagram shows a handful of phrases when it throttles or blocks you."""
        try:
            body = (await self.page.inner_text("body"))[:4000].lower()
        except Exception:  # noqa: BLE001
            return False
        signals = (
            "action blocked",
            "try again later",
            "we limit how often",
            "temporarily blocked",
            "please wait a few minutes",
            "you've been temporarily",
        )
        return any(s in body for s in signals)

    # --- send ---------------------------------------------------------------
    async def _wait_for_composer(self, timeout_s: float = 12.0) -> Any | None:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            loc = await sel.try_resolve(self.s, "dm_textbox", timeout_ms=1200)
            if loc is not None:
                try:
                    if await loc.is_visible():
                        return loc
                except Exception:  # noqa: BLE001
                    pass
            await self.page.wait_for_timeout(400)
        return None

    async def _clear_composer(self) -> None:
        try:
            for _ in range(3):
                await self.page.keyboard.press("Control+A")
                await self.page.keyboard.press("Backspace")
                await self.page.wait_for_timeout(120)
        except Exception:  # noqa: BLE001
            pass

    async def send_dm(self, username: str, body: str, *, dry_run: bool = True,
                      thread: dict[str, Any] | None = None) -> dict[str, Any]:
        username = username.lstrip("@").lower()
        thread = thread or await self.open_thread(username)

        if thread.get("has_prior"):
            return {"sent": False, "reason": "prior_conversation",
                    "screenshot": thread.get("screenshot", "")}
        if thread.get("opened") is False:
            return {"sent": False, "reason": "thread_not_opened",
                    "screenshot": thread.get("screenshot", "")}

        box = await self._wait_for_composer()
        if box is None:
            shot = await self.s.shot(f"no-composer-{username}")
            return {
                "sent": False,
                "reason": "composer_not_found",
                "detail": f"URL was {self.page.url} — Instagram did not render a message box.",
                "screenshot": shot,
            }

        await box.click(force=True)
        await self.s.pause(0.4, 0.9)
        await self.s.human_type(box, body)

        typed = ""
        try:
            typed = (await box.inner_text()).strip()
        except Exception:  # noqa: BLE001
            pass

        sanity_mismatch = bool(typed) and typed.replace("\n", "") != body.replace("\n", "")
        shot_before = await self.s.shot(f"composed-{username}")

        if dry_run:
            # Leave no text behind in a live composer — clear it so nothing can be
            # sent by accident after the run.
            await self._clear_composer()
            return {
                "sent": False,
                "reason": "dry_run",
                "typed": typed or body,
                "screenshot": shot_before,
                "sanity_mismatch": sanity_mismatch,
            }

        if sanity_mismatch:
            # Do not fire a wrong message. Clear and report.
            await self._clear_composer()
            await self.s.shot(f"aborted-mismatch-{username}")
            return {"sent": False, "reason": "sanity_mismatch",
                    "typed": typed, "expected": body,
                    "screenshot": shot_before}

        await self.s.pause(0.5, 1.4)
        await self.page.keyboard.press("Enter")
        await self.s.pause(1.5, 2.5)
        shot_after = await self.s.shot(f"sent-{username}")

        if await self.detect_rate_limit():
            return {"sent": False, "reason": "rate_limited",
                    "typed": typed, "screenshot": shot_after}

        confirmed = False
        texts = await self._read_thread()
        if texts:
            confirmed = body[:40].lower() in " ".join(texts).lower()

        return {
            "sent": True,
            "confirmed": confirmed,
            "typed": typed,
            "screenshot": shot_after,
            "url": self.page.url,
        }
