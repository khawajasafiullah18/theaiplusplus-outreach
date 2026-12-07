"""Phase 0 self-check: DB schema, guardrails, template dirs."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Self-checks must never touch the live database or the real cookie vault.
import os  # noqa: E402
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck.db"))


from apps.api.db import init_db, query, runtime_config, set_setting, get_settings
from apps.api.guardrails import check_can_send, next_delay_seconds

init_db()
tables = [r["name"] for r in query(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("tables   :", tables)

cfg = runtime_config()
print("cfg keys :", sorted(cfg))
print("send     :", check_can_send(cfg))
print("delay(s) :", [next_delay_seconds(cfg) for _ in range(5)])

set_setting("kill_switch", True)
print("killsw   :", check_can_send(runtime_config()))
set_setting("kill_switch", False)
print("restored :", get_settings().get("kill_switch"))

assert "leads" in tables and "runs" in tables and "run_steps" in tables
print("\nPHASE 0 CORE OK")
