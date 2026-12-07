"""Hard guardrails.

These are enforced in code, not prompt text. The daily cap is validated once
when a run starts (see ``check_run_start``); after that a run always walks every
lead it was started with, so an operator never watches a run stall at 2am
because a clock window closed. Kill switch and Instagram rate limits still stop
a run mid-flight — those protect the account.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime

from .db import query_one


@dataclass
class GuardDecision:
    allowed: bool
    reason: str = ""
    sent_today: int = 0
    remaining: int = 0


def _today_prefix() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def sent_today() -> int:
    # Timestamps are stored in UTC ISO form, so compare calendar days in the
    # same local zone rather than string-matching a local date prefix (which
    # disagreed with UTC for part of every day and under-counted the cap).
    row = query_one(
        "SELECT COUNT(*) AS n FROM messages "
        "WHERE sent=1 AND date(sent_at,'localtime') = date('now','localtime')"
    )
    return int(row["n"]) if row else 0


def contacted_today() -> int:
    row = query_one(
        "SELECT COUNT(*) AS n FROM leads "
        "WHERE date(last_contacted_at,'localtime') = date('now','localtime')"
    )
    return int(row["n"]) if row else 0


def in_active_hours(cfg: dict) -> bool:
    """Deprecated.

    Active hours no longer gate a run: once started, the run finishes its leads.
    Kept as a always-true shim so older callers/reports do not break.
    """
    return True


def next_delay_seconds(cfg: dict) -> int:
    lo = float(cfg.get("min_delay_minutes", 8))
    hi = float(cfg.get("max_delay_minutes", 25))
    if hi < lo:
        lo, hi = hi, lo
    # triangular-ish: bias away from the extremes so pacing looks organic
    minutes = random.triangular(lo, hi, (lo + hi) / 2)
    return int(minutes * 60)


def check_can_send(cfg: dict) -> GuardDecision:
    cap = int(cfg.get("daily_dm_cap", 15))
    count = sent_today()

    if cfg.get("kill_switch"):
        return GuardDecision(False, "Kill switch is engaged.", count, 0)
    if count >= cap:
        return GuardDecision(
            False, f"Daily cap reached ({count}/{cap}).", count, 0
        )
    return GuardDecision(True, "", count, cap - count)


def check_run_start(cfg: dict, targets: int) -> GuardDecision:
    """Validate a run *before* it starts, against today's remaining quota.

    This is the only place the daily cap can block outreach. A run that starts
    is expected to finish every lead it was given, so an operator planning a
    5-lead run at 8pm is told up front instead of the run dying at lead 3.
    """
    cap = int(cfg.get("daily_dm_cap", 15))
    count = sent_today()
    remaining = max(0, cap - count)

    if cfg.get("kill_switch"):
        return GuardDecision(False, "Kill switch is engaged.", count, remaining)

    if targets > remaining:
        return GuardDecision(
            False,
            f"Only {remaining} of today's {cap} DMs are left, but this run asks "
            f"for {targets}. Lower the lead count or raise the daily cap.",
            count,
            remaining,
        )
    return GuardDecision(True, "", count, remaining)


def assert_can_send(cfg: dict) -> GuardDecision:
    decision = check_can_send(cfg)
    if not decision.allowed:
        raise PermissionError(decision.reason)
    return decision
