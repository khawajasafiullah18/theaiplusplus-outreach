"""Simulated Instagram client.

Lets the whole product be exercised — and demoed — without a logged-in browser.
Qualification and DM composition are still the real ones (real LLM calls), so
what you see in the UI is genuine pipeline behaviour, only the page is fake.
"""
from __future__ import annotations

import random
from typing import Any

CITIES_HANDLES = {
    "austin": [
        ("atxdetailco", "ATX Detail Co", "Ceramic coating, paint correction and full details | Austin TX | bookings via DM", 4200, 312,
         "Two-stage paint correction on a black Golf R | Ceramic coating done on a new Cayenne"),
        ("frankstonedetail", "Frankstone Detailing", "Mobile detailing & interior restoration. Serving Austin, Round Rock, Cedar Park.", 15800, 640,
         "Full interior deep clean | Maintenance wash on a Tacoma"),
        ("knownwraps", "Known Wraps", "Vinyl wraps, PPF and window tint | Austin | colour change specialists", 2600, 190,
         "Satin black wrap finished | Full front PPF on a Model 3"),
        ("hdautoshop", "HD Auto Works", "Performance builds, tuning, exhaust and suspension. Austin's JDM garage.", 23400, 1100,
         "Turbo kit install | Dyno day results for the shop Evo"),
        ("kcalvin", "K. Calvin", "Just a guy. Coffee, dogs, gym.", 380, 44,
         "Morning coffee | Gym session | Dog walk"),
        ("austinfoodie", "Austin Foodie", "Tacos, BBQ, and rooftops.", 41000, 900,
         "Taco spot downtown | Brisket plate | Rooftop sunset"),
        ("bodyworksatx", "Bodyworks ATX", "Collision repair, paint and classic restorations. Free estimates via DM.", 8100, 421,
         "Panel repair and paint match | Classic Beetle resto progress"),
    ],
    "default": [
        ("premierdetailing", "Premier Detailing", "Detailing, ceramic coatings and paint correction. Mobile service, 48h turnaround.", 8100, 421,
         "Ceramic coating on a daily | Paint correction before/after"),
        ("citylinewraps", "Cityline Wraps", "Wrap, PPF and tint installation shop. Colour changes and full front PPF.", 3400, 260,
         "Colour change wrap | Front PPF install"),
        ("precisionautoworks", "Precision Auto Works", "Performance garage — tuning, turbo kits, exhaust, suspension and service.", 19200, 780,
         "Turbo build on the shop car | Exhaust fabrication"),
        ("superseth", "Seth", "Coffee and cars, personal page.", 610, 39,
         "Coffee | Weekend drive"),
    ],
}


class _S:
    """Stand-in for BrowserSession.shot used by the pipeline."""

    async def shot(self, label: str, full_page: bool = False) -> str:
        return ""


class SimulatedInstagram:
    def __init__(self, city: str, run_dir_note: str = ""):
        self.city = city
        self.s = _S()
        self._profiles = self._build()
        self.random = random.Random(hash(city) & 0xFFFF)

    def _build(self) -> list[dict[str, Any]]:
        from datetime import datetime, timedelta, timezone
        import re

        key = (self.city or "").split(",")[0].strip().lower()
        rows = CITIES_HANDLES.get(key) or CITIES_HANDLES["default"]
        now = datetime.now(timezone.utc)
        out = []
        for i, (username, full_name, bio, followers, posts, captions) in enumerate(rows):
            # Only real shops carry an automotive business category; a personal
            # page should not pass the automotive check because of a label.
            category = ("Automotive Service"
                        if re.search(r"detail|wrap|ppf|tint|auto|garage|body|restor|"
                                     r"performance|collision|coating|paint", bio, re.I)
                        else "")
            out.append({
                "username": username,
                "full_name": full_name,
                "profile_url": f"https://www.instagram.com/{username}/",
                "bio": bio,
                "followers": followers,
                "posts": posts,
                "is_private": False,
                "is_verified": False,
                "category": category,
                # Stagger post ages so the activity check still sees variety,
                # but keep them inside the 48h window the checklist enforces.
                "last_post_at": (now - timedelta(hours=3 + i * 5)).isoformat(timespec="seconds"),
                "website_link": "https://hdautoshop.com" if "hda" in username else "",
                "recent_captions": captions,
            })
        return out

    async def login_state(self) -> dict[str, Any]:
        return {"logged_in": True, "handle": "demo_account", "url": "simulated://instagram",
                "body_hint": "simulated session"}

    async def search_hashtag(self, tag: str, limit: int = 30) -> list[str]:
        return [f"simulated://{tag}/p/{i}" for i in range(len(self._profiles))]

    async def post_author(self, post_url: str) -> dict[str, Any]:
        idx = int(post_url.rsplit("/", 1)[-1])
        p = self._profiles[idx]
        return {"username": p["username"], "caption": p["recent_captions"],
                "post_url": post_url}

    async def profile(self, username: str, *, detect_story: bool = True,
                      probe_story_viewer: bool = False) -> dict[str, Any]:
        for p in self._profiles:
            if p["username"] == username:
                out = dict(p)
                if detect_story:
                    # Deterministic fixture signal: shops ending in "co" post stories.
                    story = username.endswith("co")
                    out["has_story"] = story
                    out["story_state"] = "yes" if story else "no"
                    out["story_evidence"] = ("fixture: active story ring"
                                             if story else "fixture: no story ring")
                return out
        raise RuntimeError(f"simulated profile missing: {username}")

    async def replies_to_comments(self, username: str,
                                  post_url: str | None = None) -> dict[str, Any]:
        # Deterministic fixture: wrap shops reply to comments, others do not.
        if "wrap" in username:
            return {"state": "yes", "evidence": "fixture: shop replies in comments"}
        return {"state": "no", "evidence": "fixture: shop never replies in comments"}

    async def open_thread(self, username: str) -> dict[str, Any]:
        # Simulate that one handle already has a conversation in the inbox.
        prior = username.startswith("frankstone")
        return {
            "username": username,
            "url": f"simulated://direct/t/{username}",
            "opened": True,
            "errors": [],
            "existing_messages": ["Hey! Saw your message from before."] if prior else [],
            "has_prior": prior,
            "empty_state": not prior,
            "determinate": True,
            "screenshot": "",
        }

    async def send_dm(self, username: str, body: str, *, dry_run: bool = True,
                      thread: dict[str, Any] | None = None) -> dict[str, Any]:
        if dry_run:
            return {"sent": False, "reason": "dry_run", "typed": body, "screenshot": ""}
        return {"sent": True, "confirmed": True, "typed": body, "screenshot": "",
                "url": f"simulated://direct/t/{username}"}
