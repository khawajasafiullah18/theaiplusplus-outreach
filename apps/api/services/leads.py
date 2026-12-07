"""Lead repository + dedupe rules."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import execute, now_iso, query, query_one, rows_to_dicts


def upsert_lead(profile: dict[str, Any], *, city: str = "", hashtag: str = "",
                post_url: str = "") -> int:
    ts = now_iso()
    username = str(profile.get("username") or "").strip().lstrip("@").lower()
    if not username:
        raise ValueError("profile.username is required")

    existing = query_one("SELECT id FROM leads WHERE username=?", (username,))
    payload = dict(
        full_name=profile.get("full_name"),
        profile_url=profile.get("profile_url") or f"https://www.instagram.com/{username}/",
        city=city or None,
        source_hashtag=hashtag or None,
        source_post_url=post_url or None,
        bio=profile.get("bio"),
        followers=profile.get("followers"),
        posts=profile.get("posts"),
        is_private=int(bool(profile.get("is_private"))),
        is_verified=int(bool(profile.get("is_verified"))),
        # automotive business fields (spec section 4)
        business_name=profile.get("full_name"),
        business_category=profile.get("category"),
        website_link=profile.get("website_link"),
        last_post_at=profile.get("last_post_at"),
    )

    if existing:
        sets = ", ".join(f"{k}=?" for k in payload)
        execute(
            f"UPDATE leads SET {sets}, last_seen_at=? WHERE id=?",
            (*payload.values(), ts, existing["id"]),
        )
        return int(existing["id"])

    return execute(
        "INSERT INTO leads(username, full_name, profile_url, city, source_hashtag, "
        "source_post_url, bio, followers, posts, is_private, is_verified, "
        "business_name, business_category, website_link, last_post_at, status, "
        "first_seen_at, last_seen_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'discovered', ?, ?)",
        (username, payload["full_name"], payload["profile_url"], payload["city"],
         payload["source_hashtag"], payload["source_post_url"], payload["bio"],
         payload["followers"], payload["posts"], payload["is_private"],
         payload["is_verified"], payload["business_name"],
         payload["business_category"], payload["website_link"],
         payload["last_post_at"], ts, ts),
    )


def _lead_status_for(verdict: str) -> str:
    return {
        "qualified": "qualified",
        "disqualified": "disqualified",
        "skipped_has_website": "skipped_has_website",
        "unsure": "unsure",
    }.get(verdict, "unsure")


def save_evaluation(lead_id: int, verdict: dict[str, Any]) -> None:
    """Persist a checklist verdict: status, per-check detail, and score.

    Scoring is stored only when the verdict is ``qualified`` — a failed lead is
    written with score 0 and no priority so nothing downstream can treat a
    disqualified account as a hot lead.
    """
    import json

    qualification = str(verdict.get("qualification") or "unsure")
    qualified = qualification == "qualified"
    score = verdict.get("score") or {}
    checklist = verdict.get("checklist") or {}

    execute(
        "UPDATE leads SET qualification=?, qualification_reason=?, icp_segment=?, "
        "status=?, checklist_json=?, lead_score=?, lead_priority=?, "
        "has_story=?, replies_comments=? WHERE id=?",
        (
            qualification,
            verdict.get("reason"),
            verdict.get("segment"),
            _lead_status_for(qualification),
            json.dumps(checklist),
            int(score.get("score") or 0) if qualified else 0,
            str(score.get("priority") or "LOW") if qualified else None,
            _tri(checklist, "active_story"),
            _tri(checklist, "replies_comments"),
            lead_id,
        ),
    )


def _tri(checklist: dict[str, Any], key: str) -> int | None:
    status = (checklist.get("results") or {}).get(key, {}).get("status")
    if status == "pass":
        return 1
    if status == "fail":
        return 0
    return None


# Backwards-compatible alias; older code called this ``save_qualification``.
def save_qualification(lead_id: int, verdict: dict[str, Any]) -> None:
    save_evaluation(lead_id, verdict)


# Statuses that record a verified human outcome. The spec is explicit: a lead
# that reached one of these must never be reset to an earlier stage.
FINAL_STATUSES = {"flagged", "interested", "booked", "not_interested"}


def is_regression(current: str | None, target: str) -> bool:
    """True when ``target`` would move a finished lead backwards."""
    return bool(current) and current in FINAL_STATUSES and target not in FINAL_STATUSES


def set_status(lead_id: int, status: str, *, mark_contacted: bool = False,
               guarded: bool = False) -> None:
    """Update a lead's status.

    ``guarded`` refuses to overwrite a verified outcome (flagged / interested /
    booked / not interested) with an earlier stage. Internal pipeline callers
    leave it off because they never touch those leads; the API turns it on so a
    stray PATCH or a re-run cannot undo a real conversation.
    """
    if guarded:
        row = query_one("SELECT status FROM leads WHERE id=?", (lead_id,))
        current = row["status"] if row else None
        if is_regression(current, status):
            raise ValueError(
                f"This lead is already '{current}' — it cannot be moved back "
                f"to '{status}'.")
    if mark_contacted:
        execute("UPDATE leads SET status=?, last_contacted_at=? WHERE id=?",
                (status, now_iso(), lead_id))
    else:
        execute("UPDATE leads SET status=? WHERE id=?", (status, lead_id))


def set_outreach(lead_id: int, outreach_status: str, *,
                 mark_contacted: bool = True) -> bool:
    """Move the lead along the outreach funnel.

    A successful DM only ever moves a lead to ``awaiting_reply``. It never sets
    ``reply_status`` — only the reply monitor can do that, and only after the
    business actually writes back.

    Returns False (and writes nothing) when the move would reset a finished
    lead, so a stray send can never erase a verified reply.
    """
    funnel = {
        "awaiting_reply": "awaiting_reply",
        "contacted": "contacted",
        "interested": "interested",
        "booked": "booked",
        "not_interested": "not_interested",
    }
    status = funnel.get(outreach_status, "contacted")

    row = query_one("SELECT status FROM leads WHERE id=?", (lead_id,))
    if is_regression(row["status"] if row else None, status):
        return False

    if mark_contacted:
        execute(
            "UPDATE leads SET outreach_status=?, status=?, last_contacted_at=? "
            "WHERE id=?",
            (outreach_status, status, now_iso(), lead_id),
        )
    else:
        execute("UPDATE leads SET outreach_status=?, status=? WHERE id=?",
                (outreach_status, status, lead_id))
    return True


def mark_reply(lead_id: int, reply_status: str = "replied") -> None:
    """Only call this when a real inbound reply was verified."""
    execute(
        "UPDATE leads SET reply_status=?, status='flagged', outreach_status='flagged' "
        "WHERE id=?",
        (reply_status, lead_id),
    )


def seen_recently(username: str, cooldown_days: int) -> bool:
    """True if we contacted this account inside the cooldown window."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=cooldown_days)).isoformat()
    row = query_one(
        "SELECT id FROM leads WHERE username=? AND last_contacted_at IS NOT NULL "
        "AND last_contacted_at >= ?",
        (username.lstrip("@").lower(), cutoff),
    )
    return row is not None


def was_disqualified(username: str) -> bool:
    row = query_one(
        "SELECT id FROM leads WHERE username=? AND qualification='disqualified'",
        (username.lstrip("@").lower(),),
    )
    return row is not None


def get_lead(lead_id: int) -> dict[str, Any] | None:
    row = query_one("SELECT * FROM leads WHERE id=?", (lead_id,))
    return dict(row) if row else None


def list_leads(status: str | None = None, segment: str | None = None,
               search: str | None = None, priority: str | None = None,
               limit: int = 200,
               offset: int = 0) -> list[dict[str, Any]]:
    sql = "SELECT * FROM leads WHERE 1=1"
    params: list[Any] = []
    if status:
        sql += " AND status=?"
        params.append(status)
    if segment:
        sql += " AND icp_segment=?"
        params.append(segment)
    if priority:
        sql += " AND lead_priority=?"
        params.append(priority.upper())
    if search:
        sql += " AND (username LIKE ? OR full_name LIKE ? OR bio LIKE ?)"
        params += [f"%{search}%"] * 3
    sql += " ORDER BY last_seen_at DESC LIMIT ? OFFSET ?"
    params += [limit, offset]
    return rows_to_dicts(query(sql, params))


def stats() -> dict[str, Any]:
    total = query_one("SELECT COUNT(*) n FROM leads")
    by_status = query("SELECT status, COUNT(*) n FROM leads GROUP BY status ORDER BY n DESC")
    by_segment = query(
        "SELECT COALESCE(icp_segment,'unassigned') s, COUNT(*) n FROM leads "
        "GROUP BY s ORDER BY n DESC")
    by_priority = query(
        "SELECT COALESCE(lead_priority,'unscored') p, COUNT(*) n FROM leads "
        "GROUP BY p ORDER BY n DESC")
    return {
        "total": int(total["n"]) if total else 0,
        "by_status": {r["status"]: int(r["n"]) for r in by_status},
        "by_segment": {r["s"]: int(r["n"]) for r in by_segment},
        "by_priority": {r["p"]: int(r["n"]) for r in by_priority},
    }
