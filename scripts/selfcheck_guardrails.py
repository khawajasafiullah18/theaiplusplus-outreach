"""Guardrail self-check: quota validation and status-regression protection.

Two failures this locks down:

  * `POST /api/runs` used to skip the daily-cap validation whenever `dry_run`
    was omitted from the body, so a client could start a live run past the cap
    (the per-lead cap check no longer exists by design).
  * A lead with a verified reply could be pushed back to an earlier stage by a
    plain PATCH or the Leads page skip toggle (spec §9 forbids this).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck_guardrails.db"))

# Throwaway login for the checks below; never the real operator password.
os.environ["AUTH_USERNAME"] = "selfcheck"
os.environ["AUTH_PASSWORD"] = "selfcheck-pw"
os.environ["AUTH_PASSWORD_HASH"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from apps.api import config as cfg_mod  # noqa: E402
from apps.api.db import init_db, set_setting  # noqa: E402
from apps.api.main import app  # noqa: E402
from apps.api.services import leads as lead_svc  # noqa: E402


def _login(client: TestClient) -> None:
    """Every guarded route needs a session now that the dashboard has a login."""
    r = client.post("/api/auth/login",
                    json={"username": "selfcheck", "password": "selfcheck-pw"})
    assert r.status_code == 200, r.text[:300]


def check_cap() -> None:
    init_db()
    set_setting("kill_switch", False)
    set_setting("dry_run", False)
    set_setting("daily_dm_cap", 0)

    # Never let a regression actually reach Chrome during the test.
    cfg_mod.settings.cdp_url = "http://127.0.0.1:9"

    with TestClient(app) as client:
        _login(client)
        # No dry_run field: the effective mode must come from the stored config
        # (live) and therefore hit the quota check.
        r = client.post("/api/runs", json={"city": "Austin, Texas", "targets": 3})
        assert r.status_code == 409, (r.status_code, r.text[:300])
        assert "DM" in r.text, r.text[:300]
        print(f"[OK] omitted dry_run still validated against the cap ({r.status_code})")

        # An explicit dry run stays allowed even at zero quota.
        r = client.post("/api/runs", json={"city": "Austin, Texas", "targets": 3,
                                           "dry_run": True, "simulate": True})
        assert r.status_code == 200, (r.status_code, r.text[:300])
        print(f"[OK] dry/simulated run still allowed at zero quota ({r.status_code})")


def check_status_guard() -> None:
    lead_id = lead_svc.upsert_lead({"username": "guard_test_shop",
                                    "full_name": "Guard Test Shop",
                                    "bio": "ceramic coating and detailing"})
    lead_svc.set_outreach(lead_id, "awaiting_reply")
    lead_svc.mark_reply(lead_id, "replied")
    assert lead_svc.get_lead(lead_id)["status"] == "flagged"

    # Guarded API path refuses to regress a flagged lead.
    try:
        lead_svc.set_status(lead_id, "skipped", guarded=True)
    except ValueError as exc:
        assert "flagged" in str(exc), exc
        print("[OK] guarded set_status refuses flagged -> skipped")
    else:
        raise AssertionError("flagged lead was allowed to regress")

    # A stray send cannot reset a verified reply either.
    moved = lead_svc.set_outreach(lead_id, "awaiting_reply")
    assert moved is False, moved
    assert lead_svc.get_lead(lead_id)["status"] == "flagged"
    print("[OK] set_outreach refuses flagged -> awaiting_reply")

    # Forward moves inside the funnel still work.
    assert lead_svc.set_outreach(lead_id, "interested", mark_contacted=False) is True
    assert lead_svc.set_outreach(lead_id, "booked", mark_contacted=False) is True
    assert lead_svc.get_lead(lead_id)["status"] == "booked"
    print("[OK] flagged -> interested -> booked still allowed")

    # The HTTP surface returns 409 instead of silently writing.
    with TestClient(app) as client:
        _login(client)
        r = client.patch(f"/api/leads/{lead_id}", json={"status": "skipped"})
        assert r.status_code == 409, (r.status_code, r.text[:300])
        print("[OK] PATCH /leads/{id} returns 409 on a regression")

        r = client.post(f"/api/leads/{lead_id}/status",
                        json={"status": "not_interested"})
        assert r.status_code == 200, (r.status_code, r.text[:300])
        print("[OK] manual funnel endpoint still moves a booked lead forward")


def main() -> None:
    check_cap()
    check_status_guard()
    print("\nGUARDRAILS OK")


if __name__ == "__main__":
    main()
