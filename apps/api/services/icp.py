"""ICP configuration: read/write config/icp.yaml."""
from __future__ import annotations

from typing import Any

import yaml

from ..config import settings

ICP_PATH = settings.config_dir / "icp.yaml"

DEFAULTS: dict[str, Any] = {
    "product": {
        "name": "Website + Booking for Auto Shops",
        "one_liner": "",
        "offer": "",
        "proof": "",
        "cta": "",
        "tone": "warm, direct, no hype, 3-4 sentences",
        "forbidden": [],
    },
    "icps": [],
    "search_hints": {
        "hashtag_patterns": ["cardetailing", "carwrapping", "ppf", "ceramiccoating"],
        "min_followers": 1000,
        "max_followers": 30000,
        "location_hint": "US metro",
    },
}


def load_icp() -> dict[str, Any]:
    if not ICP_PATH.exists():
        save_icp(DEFAULTS)
        return DEFAULTS
    try:
        data = yaml.safe_load(ICP_PATH.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        data = {}
    merged = {**DEFAULTS, **data}
    merged["product"] = {**DEFAULTS["product"], **(data.get("product") or {})}
    merged["search_hints"] = {**DEFAULTS["search_hints"], **(data.get("search_hints") or {})}
    return merged


def save_icp(data: dict[str, Any]) -> None:
    ICP_PATH.parent.mkdir(parents=True, exist_ok=True)
    ICP_PATH.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )


def segments() -> list[dict[str, Any]]:
    return load_icp().get("icps") or []
