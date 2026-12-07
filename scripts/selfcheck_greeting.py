"""greeting_name(): never open a cold DM with "Hi Middle,"."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import os  # noqa: E402

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))

from apps.api.services.qualify import greeting_name  # noqa: E402

CASES = [
    # (full_name, expected)
    ("Middle TN Real Estate Media", "there"),      # <- the bug we hit
    ("Nashville Real Estate Media", "there"),
    ("Real Estate Photography", "there"),
    ("Swan's Multimedia", "Swan"),                 # possessive = owner's name
    ("Melissa Bordeau Mark", "Melissa"),           # real person
    ("Cameron Gamble Creative", "Cameron"),
    ("Travis", "there"),                           # single word: too ambiguous
    ("8710 Real Estate Photography", "there"),     # leading digits
    ("ATX Media Haus", "there"),                   # acronym / city
    ("Tygo Studio", "there"),
    ("The AI++", "there"),
    ("", "there"),
    ("📸 Photo • Video • Drone", "there"),
    ("Skycrafted Imaging", "there"),
    ("Frank Garnica Photography LLC", "Frank"),
    ("John Smith", "John"),
    ("Studio 17", "there"),
    ("Hello Denise McManus", "Denise"),
    # automotive shops must never produce "Hey Detailing," / "Hey Ceramic,"
    ("ATX Ceramic Coating", "there"),
    ("Sunshine Coast Detailing", "there"),
    ("Precision Wrap Shop", "there"),
    ("Skyline Auto Works", "there"),
    ("JDM Performance Garage", "there"),
    ("Mike's Body Shop", "Mike"),
    ("Daniel Reyes Detailing", "Daniel"),
]

fails = 0
for raw, expected in CASES:
    got = greeting_name({"full_name": raw})
    ok = got == expected
    fails += 0 if ok else 1
    print(f"[{'OK ' if ok else 'FAIL'}] {raw!r:<38} -> {got!r:<10} (expected {expected!r})")

print(f"\n{len(CASES) - fails}/{len(CASES)} passed")
assert fails == 0, f"{fails} greeting-name cases failed"
print("\nGREETING OK")
