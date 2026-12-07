"""Phase 4 self-check: flag only on a genuine reply.

Verifies the spec rule end to end at the service layer:
  - sending a DM moves a lead to awaiting_reply and never flags it
  - our own message in the thread is not a reply
  - a message from the business *after* ours flags the lead
  - pre-existing history before our message never flags
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))

from apps.api.db import init_db  # noqa: E402
from apps.api.services import leads as lead_svc  # noqa: E402
from apps.api.services import replies  # noqa: E402

SENT = ("Hey there — came across your page and the detailing work looks proper. "
        "Quick question: do you currently have a website for the shop?")

CASES = [
    ("empty thread", [], False),
    ("only our message", [SENT], False),
    ("history then our message", ["Hi, is this about a booking?", SENT], False),
    ("our message then a reply", [SENT, "No website, just Instagram. How much?"], True),
    ("reply with different casing/punctuation",
     ["hey there came across your page...", "Yeah send it over"], True),
]


def main() -> None:
    init_db()
    failures = 0

    for label, messages, expected in CASES:
        got = replies.detect_reply(messages, SENT)
        ok = got["replied"] == expected
        failures += 0 if ok else 1
        print(f"[{'OK' if ok else 'FAIL'}] {label:<44} replied={got['replied']}")

    # A send alone must never flag.
    from apps.api.db import execute

    execute("DELETE FROM leads WHERE username='phase4_fixture'")
    lid = lead_svc.upsert_lead(
        {"username": "phase4_fixture", "full_name": "Phase Four Fixture",
         "bio": "Detailing shop", "followers": 3000, "posts": 20},
        city="Austin, Texas", hashtag="cardetailing")
    lead_svc.set_outreach(lid, "awaiting_reply")
    row = lead_svc.get_lead(lid)
    assert row["status"] == "awaiting_reply", row["status"]
    assert row["reply_status"] is None, "a send flagged the lead!"
    print("[OK] send alone -> awaiting_reply, not flagged")

    # A verified reply flags it.
    lead_svc.mark_reply(lid)
    row = lead_svc.get_lead(lid)
    assert row["status"] == "flagged", row["status"]
    assert row["reply_status"] == "replied", row["reply_status"]
    print("[OK] genuine reply -> flagged")

    print("\nPHASE 4 " + ("OK" if not failures else f"{failures} FAILURE(S)"))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
