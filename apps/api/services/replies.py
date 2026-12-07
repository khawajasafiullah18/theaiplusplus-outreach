"""Reply monitor — flags a lead only when the business really writes back.

The spec is explicit: a DM send, a high score, a story, an open profile or any
other passive event must never flag a lead. Only an inbound message *after* our
sent message may flip ``awaiting_reply -> flagged``.

This runs as a separate action (``POST /api/runs/{id}/monitor``), never inside a
send run, so a run still finishes every lead it was given.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from ..browser.instagram import InstagramClient
from ..browser.session import BrowserSession
from ..config import settings
from ..db import log_event, now_iso, query
from . import leads as lead_svc

log = logging.getLogger("replies")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _is_ours(message: str, sent_body: str) -> bool:
    a = _norm(message)
    b = _norm(sent_body)
    if not a or not b:
        return False
    if a == b:
        return True
    # Threads sometimes truncate or re-wrap a long body. Compare the opening
    # from both directions so a collapsed "..." preview still anchors on ours.
    head = b[:40]
    if a.startswith(head) or head in a:
        return True
    # Reverse direction, but only for a message long enough to be ours — a
    # short inbound "hey" must never be mistaken for our template.
    return len(a) >= 24 and b.startswith(a[:40])


def detect_reply(messages: list[str], sent_body: str,
                 sent_at: str | None = None) -> dict[str, Any]:
    """Return ``{replied, evidence}`` for one thread.

    Our own message is located and everything after it counts as inbound.
    Messages before ours are pre-existing history (the send run already skips
    those accounts), so they never flag.
    """
    if not messages:
        return {"replied": False, "evidence": ""}

    idx = None
    for i, msg in enumerate(messages):
        if _is_ours(msg, sent_body):
            idx = i  # keep the last occurrence: our message sits at the bottom
    if idx is None:
        # We could not find our own message in the pane. Refuse to guess: a
        # missing anchor usually means the pane did not load, not a reply.
        return {"replied": False, "evidence": "", "anchor_found": False}

    after = [m for m in messages[idx + 1:] if m.strip()]
    if not after:
        return {"replied": False, "evidence": "", "anchor_found": True}

    lead_only = [m for m in after if not _is_ours(m, sent_body)]
    if not lead_only:
        return {"replied": False, "evidence": "", "anchor_found": True}

    return {"replied": True, "evidence": lead_only[0][:300], "anchor_found": True}


def pending_leads(run_id: int | None = None, limit: int = 40) -> list[dict[str, Any]]:
    """Leads waiting on a reply, with the body we sent them."""
    sql = (
        "SELECT l.id, l.username, l.status, l.reply_status, l.last_contacted_at, "
        "  (SELECT body FROM messages m WHERE m.lead_id = l.id AND m.sent = 1 "
        "   ORDER BY m.id DESC LIMIT 1) AS body, "
        "  (SELECT sent_at FROM messages m WHERE m.lead_id = l.id AND m.sent = 1 "
        "   ORDER BY m.id DESC LIMIT 1) AS sent_at, "
        "  (SELECT run_id FROM messages m WHERE m.lead_id = l.id AND m.sent = 1 "
        "   ORDER BY m.id DESC LIMIT 1) AS run_id "
        "FROM leads l "
        "WHERE l.status IN ('awaiting_reply', 'contacted', 'sent') "
        "  AND l.reply_status IS NULL "
    )
    params: list[Any] = []
    if run_id is not None:
        sql += ("AND l.id IN (SELECT lead_id FROM messages WHERE run_id=? "
                "AND sent=1) ")
        params.append(run_id)
    sql += "ORDER BY l.last_contacted_at DESC LIMIT ?"
    params.append(limit)
    return [dict(r) for r in query(sql, params)]


async def monitor(run_id: int | None = None, limit: int = 40,
                  simulate: bool = False) -> dict[str, Any]:
    """Open every pending thread and flag the ones with a genuine reply."""
    targets = pending_leads(run_id, limit)
    if not targets:
        return {"checked": 0, "flagged": [], "note": "No leads are awaiting a reply."}
    if simulate:
        return {"checked": 0, "flagged": [], "errors": [],
                "note": "Simulation — reply monitoring needs a live session."}

    flagged: list[dict[str, Any]] = []
    checked = 0
    errors: list[str] = []

    try:
        async with BrowserSession(settings.cdp_url, settings.artifacts_dir,
                                  run_id or "monitor") as session:
            ig = InstagramClient(session)
            for row in targets:
                username = row.get("username") or ""
                body = row.get("body") or ""
                if not username or not body:
                    continue
                try:
                    thread = await ig.open_thread(username)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{username}: {type(exc).__name__}: {exc}")
                    continue

                checked += 1
                messages = thread.get("existing_messages") or []
                verdict = detect_reply(messages, body, row.get("sent_at"))
                if verdict["replied"]:
                    lead_svc.mark_reply(int(row["id"]))
                    flagged.append({
                        "id": row["id"],
                        "username": username,
                        "evidence": verdict.get("evidence", ""),
                    })
                    log_event("reply", f"Reply from @{username}",
                              run_id=row.get("run_id"), level="ok",
                              data={"evidence": verdict.get("evidence", "")})
    except Exception as exc:  # noqa: BLE001
        log.warning("reply monitor failed: %s", exc)
        errors.append(f"{type(exc).__name__}: {exc}")

    return {
        "checked": checked,
        "flagged": flagged,
        "errors": errors,
        "checked_at": now_iso(),
    }


def flagged_leads(limit: int = 100) -> list[dict[str, Any]]:
    rows = query(
        "SELECT * FROM leads WHERE status='flagged' OR reply_status IS NOT NULL "
        "ORDER BY last_seen_at DESC LIMIT ?", (limit,))
    return [dict(r) for r in rows]


def set_manual_status(lead_id: int, status: str) -> dict[str, Any] | None:
    """Operator-driven funnel moves: interested, booked, not interested."""
    allowed = {"interested", "booked", "not_interested", "awaiting_reply"}
    if status not in allowed:
        raise ValueError(f"Unsupported status '{status}'.")
    if not lead_svc.set_outreach(lead_id, status, mark_contacted=False):
        raise ValueError(
            "This lead already has a verified reply — it cannot be moved back "
            "to an earlier stage.")
    return lead_svc.get_lead(lead_id)
