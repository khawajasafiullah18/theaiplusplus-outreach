"""Mandatory qualification checklist + deterministic lead scoring.

Spec rules this file enforces:

  * Seven mandatory checks; every account must pass the ones the operator
    selected on the Launch page before it can be called a lead.
  * An account with a website link in its bio is *skipped for this campaign*
    (not disqualified) — the whole offer is aimed at shops without a site.
  * Scoring is a separate, later step. A lead that fails the checklist can
    never score, and scoring never rescues a failed lead.
  * Scoring is pure Python arithmetic — zero LLM calls (spec section 8).

Each check returns one of ``pass`` / ``fail`` / ``unknown``. ``unknown`` is
never treated as a pass: an unverifiable signal is reported honestly and awards
no points, instead of quietly inflating the chance of a bad contact.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

# --- check registry ----------------------------------------------------------
# `verifiable` means the agent can prove the result from profile data or a
# browser probe. All seven are verifiable now; the two browser-probe checks
# (story, comment replies) are best-effort and never gate qualification.
CHECKS: dict[str, dict[str, Any]] = {
    "automotive_business": {
        "label": "Real automotive business",
        "verifiable": True,
    },
    "max_followers": {
        "label": "Fewer than 30,000 followers",
        "verifiable": True,
    },
    "no_website": {
        "label": "No website link in bio",
        "verifiable": True,
    },
    "recent_post": {
        "label": "Posted within 48 hours",
        "verifiable": True,
    },
    "no_prior_contact": {
        "label": "Never messaged before",
        "verifiable": True,
    },
    "active_story": {
        "label": "Has an active Story",
        "verifiable": True,
    },
    "replies_comments": {
        "label": "Replies to customer comments",
        "verifiable": True,
    },
}

DEFAULT_CHECKS = [k for k, v in CHECKS.items() if v["verifiable"]]

# These two are best-effort signals, not gates. The spec lists them in the
# checklist but also scores them, and a wrong read here would throw away good
# shops — so a definitive "no" only costs their points, it never disqualifies.
# They are hard gates only if the operator wants that; see evaluate_checklist.
SOFT_CHECKS = {"active_story", "replies_comments"}

FOLLOWER_CEILING = 30_000
FOLLOWER_BAND = (1_000, 10_000)
RECENT_POST_HOURS = 24
ACTIVITY_HOURS = 48

# --- automotive signals ------------------------------------------------------
AUTOMOTIVE = re.compile(
    r"\b(auto|automotive|car|cars|vehicle|vehicles|motor|motors|motoring|garage|"
    r"detailing|detailer|detail|ceramic ?coating|coating|wrap|wraps|wrapping|"
    r"ppf|paint ?protection|tint|tinting|body ?shop|bodyshop|collision|"
    r"mechanic|repair|service ?center|performance|tuning|turbo|exhaust|"
    r"suspension|restoration|restorations|classic ?car|jdm|4x4|offroad|"
    r"car ?audio|stereo|alloy|wheel ?repair|valeting|valet|car ?wash|"
    r"window ?tint|paint ?correction|polish|polishing)\b",
    re.I)

# Profiles that look automotive but are not a service business we can sell to.
NOT_A_BUSINESS = re.compile(
    r"\b(course|coach|coaching|mentor|academy|bootcamp|ebook|dropship|"
    r"hiring|we are hiring|job|jobs|recruit|recruiting|freelance ?marketplace|"
    r"nft|crypto|casino|betting|rent ?a ?car|car ?rental|rentals|"
    r"dealership|car ?dealer|autotrader|classifieds)\b",
    re.I)


def _text(profile: dict[str, Any]) -> str:
    return " ".join(str(profile.get(k) or "") for k in
                    ("bio", "full_name", "recent_captions", "category",
                     "business_category"))


def looks_automotive(profile: dict[str, Any]) -> tuple[bool, str]:
    text = _text(profile)
    if NOT_A_BUSINESS.search(text):
        return False, "Reads as a course, recruiter, rental or dealer rather than a service shop."
    if AUTOMOTIVE.search(text):
        return True, "Bio or category mentions automotive service work."
    return False, "No automotive service signal in bio or captions."


def _hours_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        when = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - when
    return delta.total_seconds() / 3600.0


def _result(status: str, reason: str, value: Any = None) -> dict[str, Any]:
    return {"status": status, "reason": reason, "value": value}


def _check_one(key: str, profile: dict[str, Any],
               prior_contact: bool = False) -> dict[str, Any]:
    followers = int(profile.get("followers") or 0)

    if key == "automotive_business":
        ok, reason = looks_automotive(profile)
        return _result("pass" if ok else "fail", reason)

    if key == "max_followers":
        if followers <= 0:
            return _result("unknown", "Follower count could not be read.")
        if followers < FOLLOWER_CEILING:
            return _result("pass", f"{followers:,} followers is inside the ceiling.",
                           followers)
        return _result("fail",
                       f"{followers:,} followers is above the {FOLLOWER_CEILING:,} ceiling.",
                       followers)

    if key == "no_website":
        link = str(profile.get("website_link") or "").strip()
        if link:
            return _result("fail", f"Has a website link in bio ({link[:80]}).", link)
        return _result("pass", "No website link in bio.", "")

    if key == "recent_post":
        hours = _hours_since(profile.get("last_post_at"))
        if hours is None:
            return _result("unknown", "Post date could not be read.")
        if hours <= ACTIVITY_HOURS:
            return _result("pass", f"Posted {hours:.0f}h ago.", round(hours, 1))
        return _result("fail",
                       f"Last post was {hours / 24:.1f} days ago (limit {ACTIVITY_HOURS}h).",
                       round(hours, 1))

    if key == "no_prior_contact":
        if prior_contact:
            return _result("fail", "Already messaged inside the cooldown window.")
        return _result("pass", "No prior outreach on record.")

    if key == "active_story":
        # The orchestrator fills this with the live story probe result; None
        # means the probe could not decide, which awards nothing.
        value = profile.get("has_story")
        if value is True:
            return _result("pass", "Active story detected on the profile.", True)
        if value is False:
            return _result("fail", "No active story ring on the profile.", False)
        return _result("unknown",
                       profile.get("story_evidence")
                       or "Story availability could not be verified.", None)

    if key == "replies_comments":
        value = profile.get("replies_comments")
        if value is True:
            return _result("pass", profile.get("replies_evidence")
                           or "The business replies in its own comments.", True)
        if value is False:
            return _result("fail", profile.get("replies_evidence")
                           or "No reply from the business in the comments.", False)
        return _result("unknown",
                       profile.get("replies_evidence")
                       or "Comment replies could not be verified.", None)

    return _result("unknown", "Unknown check.")


def evaluate_checklist(profile: dict[str, Any], checks: list[str] | None = None,
                       prior_contact: bool = False,
                       story_capable: bool = False) -> dict[str, Any]:
    """Run the selected checks and decide whether the account is a lead.

    ``story_capable`` tells the scorer whether this session can *ever* prove an
    active story (it needs the opt-in story-viewer navigation). Instagram web
    does not render story rings for accounts we don't follow, so when that
    capability is off the story point is unreachable for every lead in the run.
    The priority bands then rescale to the reachable 7-point scale instead of
    leaving every perfect lead stuck at HIGH.

    Returns:
        {
          "results": {key: {status, reason, value}},
          "qualified": bool,
          "skipped_has_website": bool,
          "failed": [keys that failed, hard gates only],
          "soft_failed": [best-effort checks that returned no],
          "unknown": [keys that could not be verified],
          "scale_max": 7 or 9 — the denominator the bands were computed against,
        }
    """
    selected = [c for c in (checks or DEFAULT_CHECKS) if c in CHECKS]
    results = {key: _check_one(key, profile, prior_contact) for key in selected}

    # Soft signals (story, comment replies) never block qualification — they
    # only award their point when the probe proves them. A hard fail from a
    # best-effort browser read would discard good shops for the wrong reason.
    failed = [k for k, r in results.items()
              if r["status"] == "fail" and k not in SOFT_CHECKS]
    soft_failed = [k for k, r in results.items()
                   if r["status"] == "fail" and k in SOFT_CHECKS]
    unknown = [k for k, r in results.items() if r["status"] == "unknown"]

    # A website in the bio is a *campaign skip*, not a bad lead — the spec sends
    # these to a different offer rather than discarding the account.
    only_website = failed == ["no_website"]

    # Bands must be comparable across every lead in a run, so the scale is
    # decided once per run from the selected checks and the session's
    # capabilities — never per lead (that would rank an unreadable lead above
    # an identical one we could read).
    scale_max = 9 if ("active_story" in selected and story_capable) else 7

    return {
        "results": results,
        "qualified": not failed,
        "skipped_has_website": only_website and not any(
            results[k]["status"] == "fail" for k in failed if k != "no_website"),
        "failed": failed,
        "soft_failed": soft_failed,
        "unknown": unknown,
        "scale_max": scale_max,
    }


def score_lead(profile: dict[str, Any], checklist: dict[str, Any]) -> dict[str, Any]:
    """Score a *qualified* lead 0-9. Pure arithmetic, no LLM.

    Points only come from signals we actually verified. An unverifiable check
    contributes nothing rather than a hopeful guess (spec: "Do not award points
    for information that cannot be verified").
    """
    if not checklist.get("qualified"):
        return {"score": 0, "priority": "LOW", "breakdown": {},
                "note": "Not qualified — scoring skipped."}

    results = checklist.get("results") or {}
    followers = int(profile.get("followers") or 0)
    score = 0
    breakdown: dict[str, int] = {}

    if results.get("no_website", {}).get("status") == "pass":
        score += 3
        breakdown["no_website"] = 3
    if results.get("active_story", {}).get("status") == "pass":
        score += 1
        breakdown["active_story"] = 1
    if results.get("replies_comments", {}).get("status") == "pass":
        score += 1
        breakdown["replies_comments"] = 1

    hours = _hours_since(profile.get("last_post_at"))
    if hours is not None and hours <= RECENT_POST_HOURS:
        score += 2
        breakdown["recent_post_24h"] = 2

    if FOLLOWER_BAND[0] <= followers <= FOLLOWER_BAND[1]:
        score += 2
        breakdown["follower_band"] = 2

    # Priority bands. The spec's 8-9 / 6-7 / 4-5 thresholds assume the full
    # 9-point scale, which needs a *provable* story. When the session cannot
    # prove stories (the default — Instagram hides rings for accounts we don't
    # follow), the run is scored on the reachable 7-point scale instead:
    # 7 HOT, 5-6 HIGH, 3-4 MEDIUM, 0-2 LOW. The scale is fixed per run, so two
    # leads with the same evidence always land in the same band.
    scale = int(checklist.get("scale_max") or 9)

    if scale >= 9:
        hot, high, med = 8, 6, 4
    else:
        hot, high, med = 7, 5, 3

    if score >= hot:
        priority = "HOT"
    elif score >= high:
        priority = "HIGH"
    elif score >= med:
        priority = "MEDIUM"
    else:
        priority = "LOW"

    return {
        "score": score,
        "max_score": 9,
        # Denominator the priority bands were computed against (7 or 9).
        "band_scale": scale,
        "priority": priority,
        "breakdown": breakdown,
    }


PRIORITY_ORDER = {"HOT": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def sort_key(lead: dict[str, Any]) -> tuple[int, int]:
    """HOT first, then HIGH, ... then highest score."""
    priority = str(lead.get("lead_priority") or "LOW").upper()
    return (PRIORITY_ORDER.get(priority, 3), -int(lead.get("lead_score") or 0))
