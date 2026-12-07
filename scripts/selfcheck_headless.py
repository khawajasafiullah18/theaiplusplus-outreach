"""Headless (deployment) boot check: the API must run without a browser stack.

The VPS that serves the dashboard has no Chrome and no Playwright. That is a
supported mode, not a degraded one: live browser features must fail with a
clear, operator-readable message while the dashboard, dry runs and simulations
keep working.

This check runs the API with playwright *blocked* from import, which is exactly
what the deployment host looks like.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "selfcheck_headless.db"))

# Simulate a host where playwright is simply not installed.
sys.modules["playwright"] = None  # type: ignore[assignment]
sys.modules["playwright.async_api"] = None  # type: ignore[assignment]

from fastapi.testclient import TestClient  # noqa: E402

from apps.api import config as cfg_mod  # noqa: E402
from apps.api.browser import session as browser_session  # noqa: E402
from apps.api.main import app  # noqa: E402


def main() -> None:
    assert browser_session.async_playwright is None, \
        "playwright import was not blocked — the test is not simulating a headless host"

    # Point at a port nothing listens on, so the health probe reflects the
    # deployment host (which has no debugging Chrome) rather than this machine.
    cfg_mod.settings.cdp_url = "http://127.0.0.1:9"

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200, r.text[:300]
        body = r.json()
        assert body["ok"] is True
        # No browser on this host: it must say so rather than pretend.
        assert body["browser"]["connected"] is False, body["browser"]
        print(f"[OK] API boots without playwright, health reports "
              f"browser.connected={body['browser']['connected']}")

        # The UI must still be served (or clearly report that it is not built).
        r = client.get("/")
        assert r.status_code in (200, 404), r.status_code
        print(f"[OK] dashboard route responds ({r.status_code})")

        # A simulated run does not need a browser and must still work.
        r = client.post("/api/runs", json={"city": "Austin, Texas", "targets": 1,
                                           "dry_run": True, "simulate": True,
                                           "checks": ["automotive_business",
                                                      "no_website"]})
        assert r.status_code == 200, r.text[:300]
        print(f"[OK] simulated run accepted (run #{r.json().get('run_id')})")

    # The live path must raise the friendly error, not an ImportError.
    import asyncio

    async def go():
        try:
            async with browser_session.BrowserSession("http://127.0.0.1:9222",
                                                      ROOT / "data" / "artifacts",
                                                      "headless-check"):
                pass
        except browser_session.BrowserUnavailable as exc:
            assert "not installed" in str(exc), str(exc)
            return str(exc)
        raise AssertionError("live browser session was allowed without playwright")

    message = asyncio.run(go())
    print(f"[OK] live browser path refuses cleanly: {message[:90]}...")
    print("\nHEADLESS OK")


if __name__ == "__main__":
    main()
