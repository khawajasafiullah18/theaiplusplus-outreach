"""DM template library — YAML seed + SQLite store, editable from the UI."""
from __future__ import annotations

import random
from typing import Any, Iterable

import yaml

from ..config import settings
from ..db import execute, now_iso, query, rows_to_dicts

TEMPLATES_PATH = settings.config_dir / "templates.yaml"


def seed_templates(force: bool = False) -> int:
    """Import config/templates.yaml. Existing rows are kept unless force=True."""
    if not TEMPLATES_PATH.exists():
        return 0
    data = yaml.safe_load(TEMPLATES_PATH.read_text(encoding="utf-8")) or {}
    items = data.get("templates") or []
    ts = now_iso()
    count = 0
    for t in items:
        segment = (t.get("segment") or "").strip()
        name = (t.get("name") or "").strip()
        body = (t.get("body") or "").strip()
        if not segment or not name or not body:
            continue
        if force:
            execute(
                "INSERT INTO templates(segment, name, body, weight, updated_at) "
                "VALUES(?,?,?,?,?) ON CONFLICT(segment, name) DO UPDATE SET "
                "body=excluded.body, weight=excluded.weight, updated_at=excluded.updated_at",
                (segment, name, body, int(t.get("weight", 1)), ts),
            )
        else:
            execute(
                "INSERT INTO templates(segment, name, body, weight, updated_at) "
                "VALUES(?,?,?,?,?) ON CONFLICT(segment, name) DO NOTHING",
                (segment, name, body, int(t.get("weight", 1)), ts),
            )
        count += 1
    return count


def active_segments() -> set[str]:
    """Segment ids currently defined in config/icp.yaml."""
    from .icp import load_icp

    return {str(s.get("segment")) for s in load_icp().get("icps") or []
            if s.get("segment")}


def retire_stale_templates() -> list[str]:
    """Delete templates whose segment no longer exists in the ICP config.

    Without this a niche swap leaves the old real-estate scripts in SQLite, and
    a run could still pick one for an automotive lead. Returns the removed names.
    """
    allowed = active_segments()
    removed: list[str] = []
    for row in query("SELECT id, segment, name FROM templates"):
        if row["segment"] not in allowed:
            execute("DELETE FROM templates WHERE id=?", (row["id"],))
            removed.append(f"{row['segment']}/{row['name']}")
    return removed


def sync_templates() -> dict[str, Any]:
    """Idempotent startup sync: reseed the YAML, retire stale segments.

    Called on boot. When the ICP segment set changes (e.g. real estate ->
    automotive) the templates for the old segments are removed so a DM can
    never be composed from a retired campaign.
    """
    before = {r["segment"] for r in query("SELECT DISTINCT segment FROM templates")}
    allowed = active_segments()

    # A changed segment set means the stored templates belong to another niche.
    force = bool(before) and not (before <= allowed)
    seeded = seed_templates(force=force)
    removed = retire_stale_templates()
    return {"seeded": seeded, "retired": removed, "force": force}



def list_templates(segment: str | None = None) -> list[dict[str, Any]]:
    if segment:
        rows = query("SELECT * FROM templates WHERE segment=? ORDER BY name", (segment,))
    else:
        rows = query("SELECT * FROM templates ORDER BY segment, name")
    return rows_to_dicts(rows)


def upsert_template(segment: str, name: str, body: str, weight: int = 1) -> int:
    execute(
        "INSERT INTO templates(segment, name, body, weight, updated_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(segment, name) DO UPDATE SET body=excluded.body, "
        "weight=excluded.weight, updated_at=excluded.updated_at",
        (segment, name, body, weight, now_iso()),
    )
    row = query("SELECT id FROM templates WHERE segment=? AND name=?", (segment, name))
    return int(row[0]["id"]) if row else 0


def delete_template(template_id: int) -> None:
    execute("DELETE FROM templates WHERE id=?", (template_id,))


def render(body: str, *, name: str = "", username: str = "", city: str = "") -> str:
    out = body.replace("{name}", name or username or "there")
    out = out.replace("{username}", username)
    out = out.replace("{city}", city or "your area")
    # collapse the folded-scalar whitespace so the message reads like a human typed it
    return " ".join(out.split()).strip()


def pick_template(segment: str, seed: int | None = None,
                  avoid: Iterable[str] | None = None) -> dict[str, Any] | None:
    """Pick a weighted-random template, skipping any name in ``avoid``.

    The orchestrator passes the templates already used in this run, so five
    leads in the same segment never receive the same body twice while unused
    variants remain.
    """
    rows = list_templates(segment)
    if not rows:
        return None
    skip = {a for a in (avoid or ()) if a}
    candidates = [r for r in rows if str(r["name"]) not in skip] or rows
    rng = random.Random(seed) if seed is not None else random
    weights = [max(1, int(r["weight"])) for r in candidates]
    return rng.choices(candidates, weights=weights, k=1)[0]
