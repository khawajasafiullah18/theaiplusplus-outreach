"""The brain: hashtag planning, ICP qualification, DM composition, sanity checks.

Every function has a deterministic fallback so the whole pipeline runs with zero
API availability — useful for tests and for staying alive when a provider 500s.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from .. import llm
from ..db import log_event
from . import checks
from . import templates as tpl
from .icp import load_icp

# --- keyword heuristics ------------------------------------------------------
# The niche is automotive businesses that may need a website, so the old
# real-estate/media regexes are gone. See services/checks.py for the checklist
# definitions that decide qualification; the LLM is only consulted for ambiguous
# profile text, never for scoring.
AUTOMOTIVE = checks.AUTOMOTIVE
DISQUALIFY = checks.NOT_A_BUSINESS


def _text(profile: dict[str, Any]) -> str:
    return " ".join(str(profile.get(k) or "") for k in
                    ("bio", "full_name", "recent_captions", "category"))


# --- segment assignment ------------------------------------------------------
# Segment ids must match config/icp.yaml. These are matched against bio text so
# a styling shop is not offered detailing copy.
_SEGMENT_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(detail|detailing|ceramic ?coating|paint ?correction|"
                r"polish|valet|wash)\b", re.I), "auto_detailing"),
    (re.compile(r"\b(wrap|wrapping|ppf|paint ?protection|vinyl|tint|tinting)\b", re.I),
     "wrap_ppf_tint"),
    (re.compile(r"\b(body ?shop|collision|paint ?booth|restoration|classic ?car)\b", re.I),
     "body_shop_restoration"),
    (re.compile(r"\b(performance|tuning|turbo|exhaust|suspension|mechanic|"
                r"repair|service ?center|engine)\b", re.I), "performance_repair"),
]

DEFAULT_SEGMENT = "auto_detailing"


def pick_segment(profile: dict[str, Any]) -> str:
    text = _text(profile)
    for pattern, segment in _SEGMENT_RULES:
        if pattern.search(text):
            return segment
    return DEFAULT_SEGMENT


# --- hashtag planning --------------------------------------------------------
async def plan_hashtags(city: str, icp: dict[str, Any] | None = None) -> list[str]:
    icp = icp or load_icp()
    hints = (icp.get("search_hints") or {})
    patterns = hints.get("hashtag_patterns") or ["cardetailing", "carwrapping",
                                                 "ppf", "ceramiccoating"]

    slug_city = re.sub(r"[^a-z0-9]", "", (city or "").lower())
    if not slug_city:
        raise ValueError("City is required")

    fallback = [p.replace("{city}", slug_city) for p in patterns]

    if not llm.available():
        return fallback

    system = (
        "You generate Instagram hashtag search terms for lead sourcing. "
        "Return JSON only: {\"hashtags\": [..]}. "
        "Hashtags must be lowercase alphanumeric only, no spaces, no #, 8-40 chars. "
        "They must be plausible Instagram hashtags that real accounts in this niche "
        "actually tag their posts with, in this specific city."
    )
    segments = ", ".join(i.get("segment", "") for i in (icp.get("icps") or []))
    user = (
        f"City: {city}\nICP segments: {segments}\n"
        f"Starting patterns: {fallback}\n"
        "Produce 4-6 hashtags, ordered most-promising first. Include the city name "
        "variant plus 1-2 niche variants."
    )
    try:
        data = await llm.chat_json(system, user, max_tokens=400)
        tags = [str(t).lower().lstrip("#").strip() for t in data.get("hashtags", [])]
        tags = [t for t in tags if re.fullmatch(r"[a-z0-9]{6,40}", t)]
        if not tags:
            return fallback
        # Operator-configured patterns are the core of the search — the model
        # only fills the remaining slots, so adding a hashtag in the dashboard
        # can never be silently dropped.
        core = list(dict.fromkeys(fallback))[:4]
        merged = list(core)
        for t in tags + fallback:
            if len(merged) >= 6:
                break
            if t not in merged:
                merged.append(t)
        log_event("plan", f"hashtags planned: {', '.join(merged[:6])}")
        return merged[:6]
    except Exception as exc:  # noqa: BLE001
        log_event("plan", f"hashtag planning fell back to patterns: {exc}", level="warn")
        return fallback


# --- qualification -----------------------------------------------------------
def heuristic_qualify(profile: dict[str, Any], icp: dict[str, Any]) -> dict[str, Any]:
    """Cheap pre-filter used to skip obvious non-fits before the checklist.

    This is *not* the final decision — ``evaluate_profile`` runs the real
    checklist. It exists so the scanner does not waste a profile visit on an
    account whose bio already says "course" or whose follower count is far off.
    """
    text = _text(profile)
    followers = int(profile.get("followers") or 0)

    if profile.get("is_private"):
        return {"qualification": "disqualified", "segment": None,
                "reason": "Private account — cannot evaluate or DM safely.",
                "confidence": 0.9, "engine": "heuristic"}

    if DISQUALIFY.search(text):
        return {"qualification": "disqualified", "segment": None,
                "reason": "Reads as a course, recruiter, rental or dealer rather than a service shop.",
                "confidence": 0.7, "engine": "heuristic"}

    if not AUTOMOTIVE.search(text):
        return {"qualification": "unsure", "segment": None,
                "reason": "No automotive service signal in bio or captions.",
                "confidence": 0.4, "engine": "heuristic"}

    return {
        "qualification": "qualified",
        "segment": pick_segment(profile),
        "reason": "Automotive service signal in profile text.",
        "confidence": 0.7,
        "engine": "heuristic",
    }


async def evaluate_profile(profile: dict[str, Any],
                           checks_selected: list[str] | None = None,
                           prior_contact: bool = False,
                           icp: dict[str, Any] | None = None,
                           story_capable: bool = False) -> dict[str, Any]:
    """Run the mandatory checklist, then score — never the other way round.

    Order is deliberate and load-bearing: qualification by checklist first, and
    only a qualified lead is scored. A disqualified lead gets score 0 and no
    priority, so nothing downstream can "rescue" it.
    """
    icp = icp or load_icp()

    if profile.get("is_private"):
        checklist = {
            "results": {}, "qualified": False, "skipped_has_website": False,
            "failed": ["private"], "soft_failed": [], "unknown": [],
        }
        return {
            "qualification": "disqualified",
            "segment": None,
            "reason": "Private account — cannot evaluate or DM safely.",
            "confidence": 0.9,
            "engine": "checklist",
            "checklist": checklist,
            "score": {"score": 0, "priority": "LOW", "breakdown": {},
                      "note": "Not qualified — scoring skipped."},
            "priority": "LOW",
        }

    checklist = checks.evaluate_checklist(profile, checks_selected,
                                          prior_contact=prior_contact,
                                          story_capable=story_capable)

    if checklist["skipped_has_website"]:
        verdict = "skipped_has_website"
        reason = "Website link in bio — skipped for the no-website campaign."
    elif checklist["qualified"]:
        verdict = "qualified"
        reason = "Passed every enforced checklist item."
        # Be explicit when the score is not comparable across leads: an
        # unverified probe awards nothing, so the operator sees why.
        notes = []
        unknown = checklist.get("unknown") or []
        soft = checklist.get("soft_failed") or []
        if unknown:
            notes.append(f"{len(unknown)} signal(s) unverified")
        if soft:
            labels = [checks.CHECKS[k]["label"].lower()
                      for k in soft if k in checks.CHECKS]
            notes.append("no credit for " + " / ".join(labels))
        if notes:
            reason += f" ({'; '.join(notes)})."
    else:
        verdict = "disqualified"
        failed = checklist["failed"]
        reason = "; ".join(
            f"{checks.CHECKS[k]['label']}: {checklist['results'][k]['reason']}"
            for k in failed if k in checks.CHECKS
        ) or "Failed the checklist."

    score = checks.score_lead(profile, checklist) if verdict == "qualified" else {
        "score": 0, "priority": "LOW", "breakdown": {},
        "note": "Not qualified — scoring skipped.",
    }

    return {
        "qualification": verdict,
        "segment": pick_segment(profile) if verdict == "qualified" else None,
        "reason": reason[:400],
        "confidence": 0.9 if verdict == "qualified" else 0.75,
        "engine": "checklist",
        "checklist": checklist,
        "score": score,
        "priority": score.get("priority", "LOW"),
    }


# Backwards-compatible alias for callers/tests that still use the old name.
async def qualify_lead(profile: dict[str, Any], icp: dict[str, Any] | None = None,
                       checks_selected: list[str] | None = None,
                       prior_contact: bool = False) -> dict[str, Any]:
    return await evaluate_profile(profile, checks_selected, prior_contact, icp)



# --- message composition -----------------------------------------------------
# Tokens that make a display name a business rather than a person. Used to strip
# the prefix/suffix before deciding whether word one is a first name.
_LEAD_NOISE = {"the", "hello", "hey", "hi", "welcome", "official", "my", "our"}

_TAIL_NOISE = {
    "llc", "inc", "ltd", "co", "company", "corp", "gmbh", "studio", "studios",
    "group", "team", "agency", "services", "service", "official", "hq", "pro",
    "pros", "works", "shop", "shops", "center", "centre",
    # automotive business words — never a person's name
    "auto", "autos", "automotive", "car", "cars", "motor", "motors", "garage",
    "detailing", "detail", "details", "detailer", "wraps", "wrap", "wrapping",
    "tint", "tinting", "ppf", "coating", "coatings", "ceramic", "customs",
    "custom", "performance", "repair", "repairs", "service", "collision",
    "body", "bodyshop", "paint", "polish", "polishing", "restoration",
    "restorations", "tuning", "tuned", "exhaust", "wheels", "wheel", "audio",
    "valeting", "valet", "wash", "mechanic", "mechanics", "garage", "jdm",
    "offroad", "4x4", "classic", "classics",
    # compounds that read as a shop name, not a person
    "bodyworks", "autoworks", "autoshop", "motorsports", "motorworks",
    "detailingco", "detailco", "wrapshop", "wrapco", "tintco", "tintshop",
    "speedshop", "performanceshop", "carcare", "carwash", "autocare",
    "autodetailing", "ceramicpro", "ppfshop", "restorations",
    # brand/marketing suffixes that are never a surname
    "photography", "photo", "photos", "media", "multimedia", "imaging",
    "image", "imagery", "films", "film", "visuals", "visual", "creative",
    "designs", "design", "graphics", "productions", "production",
    "entertainment", "brand", "branding", "marketing", "digital", "tech",
    "industries", "enterprises", "holdings", "ventures", "solutions",
    "systems", "labs", "collective", "society", "crew", "squad", "bros",
    "brothers", "sons", "estate", "realty",
}

# Words that must never be treated as a first name even if they lead the string.
_NOT_A_NAME = {
    "middle", "north", "south", "east", "west", "central", "greater", "new",
    "design", "company", "group", "team", "agency", "services", "premier",
    "elite", "luxury", "city", "county", "state", "metro", "home", "homes",
    "house", "hq", "official", "my", "your", "our", "and", "of", "the",
} | _TAIL_NOISE

# Places. A display name leading with a state or metro ("Florida Innovative
# Detailing") must never produce "Hey Florida,".
_PLACE_NAMES = {
    # US states + DC
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "hampshire", "jersey",
    "mexico", "york", "carolina", "dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "wisconsin", "wyoming", "columbia",
    # metros and regions that show up in photography handles
    "miami", "orlando", "tampa", "jacksonville", "naples", "sarasota",
    "fort", "lauderdale", "hollywood", "hialeah", "tallahassee",
    "gainesville", "clearwater", "boca", "raton", "weston", "davie",
    "pembroke", "kendall", "doral", "homestead", "plantation", "sunrise",
    "coral", "springs", "beach", "beaches", "keys", "key", "soflo", "flo",
    "austin", "dallas", "houston", "denver", "phoenix", "seattle", "nashville",
    "atlanta", "charlotte", "sandiego", "angeles", "francisco", "chicago",
    "boston", "portland", "las", "vegas", "vegas", "brooklyn", "queens",
    "manhattan", "hawaii", "oahu", "maui", "palm", "broward", "dade",
    "county", "tri", "valley", "coast", "coastal", "island", "islands",
    "southern", "northern", "eastern", "western", "southwest", "northwest",
    "tricities", "upstate", "downtown", "uptown", "suburban",
    # descriptors that read like a brand, not a person
    "innovative", "professional", "expert", "experts", "trusted", "quality",
    "signature", "modern", "urban", "advanced", "superior", "ultimate",
    "absolute", "best", "top", "prime", "pristine", "crystal", "clear",
    "bright", "vivid", "sharp", "focus", "focused", "precision", "precise",
    "dynamic", "perfect", "perfect", "custom", "affordable", "premium",
    "exclusive", "boutique", "landmark", "horizon", "skyline", "summit",
    "pinnacle", "aspire", "elevate", "vantage", "insight", "vision",
    "national", "american", "united", "global", "international",
} | _NOT_A_NAME

_GENERIC_GREETING = "there"


def _clean_tokens(raw: str) -> list[str]:
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", " ", raw)
    # Drop everything from the first separator onward ("Swan's | Multimedia").
    text = re.sub(r"[\(\[\{|•·].*$", " ", text)
    tokens = []
    for chunk in text.replace("—", " ").replace("–", " ").replace("-", " ").split():
        word = chunk.strip(".,!?:;'\"")
        if word:
            tokens.append(word)
    return tokens


def _name_like(word: str) -> bool:
    if not re.fullmatch(r"[A-Za-z][A-Za-z'’]{1,14}", word):
        return False
    if word.isupper():  # TN, ATX, USA
        return False
    if not word[0].isupper():
        return False
    return word.lower() not in _NOT_A_NAME


def greeting_name(profile: dict[str, Any]) -> str:
    """Pick something that reads like a person's first name, or a neutral greeting.

    Instagram display names are mostly businesses, so blindly taking word one
    produces openers like "Hi Middle," or "Hey Florida,". We strip leading
    filler and trailing business suffixes, then demand a plausible
    first-name + surname pair. Anything ambiguous becomes "there" — a generic
    greeting is never embarrassing, a wrong name is.
    """
    raw = (profile.get("full_name") or "").strip()
    if not raw:
        return _GENERIC_GREETING

    tokens = _clean_tokens(raw)

    while tokens and tokens[0].lower() in _LEAD_NOISE:
        tokens.pop(0)
    while tokens and tokens[-1].lower() in _TAIL_NOISE:
        tokens.pop()

    if len(tokens) < 2:
        # One survivor is usually a brand or a city — except a possessive, which
        # is the owner's own name ("Mike's Body Shop", "Joe's Auto").
        only = tokens[0] if tokens else ""
        m = re.fullmatch(r"([A-Za-z][A-Za-z'’]{1,20})['’]s", only)
        if m and _name_like(m.group(1)):
            return m.group(1)
        return _GENERIC_GREETING

    first, second = tokens[0], tokens[1]

    # A place or brand adjective in either slot means this is a business name.
    if first.lower() in _PLACE_NAMES or second.lower() in _PLACE_NAMES:
        return _GENERIC_GREETING

    if not _name_like(first):
        return _GENERIC_GREETING
    if not _name_like(second) and not re.fullmatch(r"[A-Za-z][A-Za-z'’]{1,20}", second):
        return _GENERIC_GREETING
    if second.lower() in _NOT_A_NAME:
        return _GENERIC_GREETING
    return first


BANNED_PATTERNS = [
    (re.compile(r"\b(guaranteed?|100%|risk[- ]free)\b", re.I), "over-promise"),
    (re.compile(r"\b(free money|crypto|casino)\b", re.I), "spam trigger"),
    (re.compile(r"https?://", re.I), "contains a link"),
    (re.compile(r"\{\w+\}"), "unrendered placeholder"),
]


def sanity_check(body: str, icp: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    text = body or ""
    if len(text) < 60:
        issues.append("too short to be credible")
    if len(text) > 700:
        issues.append("too long for a cold DM")
    if "\n\n\n" in text:
        issues.append("excess blank lines")
    for pattern, label in BANNED_PATTERNS:
        if pattern.search(text):
            issues.append(label)
    for word in (icp.get("product") or {}).get("forbidden") or []:
        if word and word.lower() in text.lower():
            issues.append(f"forbidden phrase: {word}")
    # A body that opens with the bare fallback greeting ("there — your listing
    # set...") reads like a mail merge. It happens when a template leads with
    # {name} and the display name resolved to "there".
    if re.match(r"^\s*(\{name\}|there)\s*[—\-,:]", text, re.I):
        issues.append("opens with a bare fallback greeting")
    if re.search(r"(?:\{city\}|your area)", text):
        issues.append("city placeholder did not resolve")
    if body != body.strip():
        issues.append("leading/trailing whitespace")
    if "  " in text:
        issues.append("double spaces")
    return issues


def compose_dm(profile: dict[str, Any], icp: dict[str, Any], city: str,
               segment: str | None = None,
               avoid: Iterable[str] | None = None) -> dict[str, Any]:
    """Render a DM. ``avoid`` lists template names already used in this run."""
    segment = segment or profile.get("icp_segment") or DEFAULT_SEGMENT
    chosen = tpl.pick_template(segment, avoid=avoid) or tpl.pick_template(
        DEFAULT_SEGMENT, avoid=avoid)
    if not chosen:
        raise RuntimeError("No DM templates available — run /api/templates/seed")

    body = tpl.render(
        chosen["body"],
        name=greeting_name(profile),
        username=profile.get("username") or "",
        city=city,
    )
    issues = sanity_check(body, icp)
    return {
        "segment": chosen["segment"],
        "template_id": chosen["id"],
        "template_name": chosen["name"],
        "body": body,
        "issues": issues,
    }
