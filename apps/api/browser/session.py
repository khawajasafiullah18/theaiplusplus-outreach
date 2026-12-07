"""CDP browser session wrapper.

Attaches to the operator's already-running Chrome (so the Instagram session is
theirs, not a fresh bot-looking profile) and provides small human-like helpers
plus screenshot capture into the run's artifact folder.
"""
from __future__ import annotations

import asyncio
import base64
import random
import re
from datetime import datetime
from pathlib import Path
from typing import Any

# Playwright is only needed for *live* browser work. Importing it lazily keeps
# the API bootable on a headless host (no Chrome, no browser stack installed),
# where every live feature correctly reports "browser unavailable" instead of
# the whole app failing at import time.
try:  # pragma: no cover - exercised by the deployment target
    from playwright.async_api import (Browser, BrowserContext, Page,
                                      async_playwright)
    PLAYWRIGHT_IMPORT_ERROR: Exception | None = None
except Exception as _exc:  # noqa: BLE001
    Browser = BrowserContext = Page = Any  # type: ignore[assignment]
    async_playwright = None  # type: ignore[assignment]
    PLAYWRIGHT_IMPORT_ERROR = _exc


def _warn(message: str) -> None:
    """Best-effort logging that never breaks a run."""
    try:
        from ..db import log_event

        log_event("warn", message[:900])
    except Exception:  # noqa: BLE001
        pass
    try:
        print(f"[warn] {message[:400]}", flush=True)
    except Exception:  # noqa: BLE001
        pass


class BrowserUnavailable(RuntimeError):
    pass


class BrowserSession:
    def __init__(self, cdp_url: str, artifacts_root: Path, run_id: int | str = "adhoc",
                 apply_cookies: bool = True):
        self.cdp_url = cdp_url
        self.run_dir = Path(artifacts_root) / str(run_id)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.apply_cookies = apply_cookies
        self.cookie_report: dict[str, Any] = {}
        self._pw = None
        self._browser: Browser | None = None
        self._ctx: BrowserContext | None = None
        self._page: Page | None = None
        self._shot_n = 0

    async def __aenter__(self) -> "BrowserSession":
        if async_playwright is None:
            raise BrowserUnavailable(
                "The browser automation engine (Playwright) is not installed on "
                "this host, so live Instagram work is unavailable here. Install "
                "it with `pip install -r requirements.txt` and a CDP Chrome, or "
                "run live sends from the operator machine. The dashboard, dry "
                "runs and simulations work regardless.")
        try:
            self._pw = await async_playwright().start()
        except Exception as exc:  # noqa: BLE001
            raise BrowserUnavailable(f"Could not start the automation engine: {exc}") from exc

        try:
            self._browser = await self._pw.chromium.connect_over_cdp(self.cdp_url)
        except Exception as first_exc:  # noqa: BLE001
            # The debugging browser is simply not running — the usual reason is
            # that the operator closed its window. Start it ourselves and retry,
            # instead of surfacing a raw CDP error and asking for manual setup.
            self._browser = await self._start_browser(first_exc)
        self._ctx = (self._browser.contexts[0] if self._browser.contexts
                     else await self._browser.new_context())
        self._page = self._ctx.pages[0] if self._ctx.pages else await self._ctx.new_page()

        if self.apply_cookies:
            # Imported cookies from the dashboard take precedence over whatever
            # session this Chrome profile happens to be holding.
            from ..services import cookies as cookie_svc

            try:
                self.cookie_report = await cookie_svc.apply_to_context(self._ctx)
            except Exception as exc:  # noqa: BLE001
                self.cookie_report = {"applied": 0, "error": str(exc)}
        return self

    async def _start_browser(self, first_exc: Exception) -> Browser:
        """Launch a debuggable browser, then attach to it.

        Called only when the first attach attempt failed. Gives the operator a
        plain-English outcome instead of a CDP stack trace, and keeps the
        dedicated profile so the Instagram login survives.
        """
        from ..config import settings
        from . import launcher

        _warn(f"no browser on {self.cdp_url} ({first_exc}) — starting one")
        result = await launcher.launch(self.cdp_url, settings.data_dir)
        if not result.get("ok"):
            await self.aclose()
            raise BrowserUnavailable(
                "Could not open the Chrome window the agent drives. "
                f"{result.get('message') or 'Unknown launch failure.'} "
                "Close other Chrome windows and try again."
            )

        # The port can answer before the browser is ready to accept a CDP
        # socket, so retry briefly instead of failing on the first race.
        last: Exception | None = None
        deadline = asyncio.get_running_loop().time() + 20.0
        while asyncio.get_running_loop().time() < deadline:
            try:
                return await self._pw.chromium.connect_over_cdp(self.cdp_url)
            except Exception as exc:  # noqa: BLE001
                last = exc
                await asyncio.sleep(0.6)

        await self.aclose()
        raise BrowserUnavailable(
            f"Chrome opened but the agent could not attach to it. {last}"
        )

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        # Detach only — never kill the operator's browser.
        try:
            if self._browser is not None:
                await self._browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._pw is not None:
                await self._pw.stop()
        except Exception:  # noqa: BLE001
            pass

    # --- pages ---------------------------------------------------------------
    @property
    def page(self) -> Page:
        if self._page is None:
            raise BrowserUnavailable("Session not started")
        return self._page

    async def fresh_page(self) -> Page:
        if self._ctx is None:
            raise BrowserUnavailable("Session not started")
        self._page = await self._ctx.new_page()
        return self._page

    async def goto(self, url: str, *, wait: str = "domcontentloaded",
                   timeout: int = 45_000) -> None:
        last: Exception | None = None
        for attempt in range(2):
            try:
                await self.page.goto(url, wait_until=wait, timeout=timeout)
                await self.pause(0.8, 1.8)
                return
            except Exception as exc:  # noqa: BLE001
                last = exc
                msg = str(exc)
                # Chromium reports ERR_ABORTED when a client-side router takes
                # over the navigation — the page is where we wanted it anyway.
                if ("ERR_ABORTED" in msg or "interrupted by another navigation" in msg
                        or "Navigation interrupted" in msg):
                    await self.pause(0.8, 1.6)
                    return
                await self.pause(1.0, 2.0)
        raise BrowserUnavailable(f"Navigation to {url} failed: {last}")

    # --- human-ish timing ----------------------------------------------------
    async def pause(self, lo: float = 0.4, hi: float = 1.2) -> None:
        await asyncio.sleep(random.uniform(lo, hi))

    async def human_type(self, locator, text: str) -> None:
        """Type with a randomized per-character cadence, including micro-pauses."""
        try:
            await locator.click(timeout=5000)
        except Exception:  # noqa: BLE001
            pass
        for ch in text:
            await locator.page.keyboard.type(ch, delay=random.uniform(18, 95))
            if ch == " " and random.random() < 0.12:
                await asyncio.sleep(random.uniform(0.05, 0.25))
        await self.pause(0.3, 0.9)

    # --- artifacts -----------------------------------------------------------
    async def shot(self, label: str, full_page: bool = False) -> str:
        """Screenshot the page.

        ``page.screenshot()`` regularly times out against a real Chrome that we
        attached to over CDP (it waits on a renderer that keeps animating), so we
        fall back to a raw CDP ``Page.captureScreenshot``. Failures are logged
        instead of being swallowed — an empty path in the step ledger should mean
        "no screenshot", not "something broke quietly".
        """
        self._shot_n += 1
        safe = re.sub(r"[^a-zA-Z0-9_.-]+", "-", label)[:60]
        name = f"{self._shot_n:02d}_{safe}_{datetime.now():%H%M%S}.png"
        path = self.run_dir / name
        errors: list[str] = []

        try:
            await self.page.screenshot(
                path=str(path), full_page=full_page, timeout=8000,
                animations="disabled", caret="initial",
            )
            if path.exists() and path.stat().st_size > 0:
                return str(path)
            errors.append("playwright wrote an empty file")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"playwright: {type(exc).__name__}")

        # CDP path: bypasses Playwright's stability/font waiting entirely.
        for opts in (
            {"format": "png", "captureBeyondViewport": full_page},
            {"format": "png"},
        ):
            try:
                cdp = await self._ctx.new_cdp_session(self.page)
                try:
                    res = await cdp.send("Page.captureScreenshot", opts)
                finally:
                    try:
                        await cdp.detach()
                    except Exception:  # noqa: BLE001
                        pass
                data = res.get("data")
                if data:
                    path.write_bytes(base64.b64decode(data))
                    if path.stat().st_size > 0:
                        return str(path)
                errors.append("cdp returned no data")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"cdp: {type(exc).__name__}: {str(exc)[:80]}")

        _warn(f"screenshot '{label}' failed: {' | '.join(errors)}")
        return ""

    async def dom_snapshot(self, label: str) -> str:
        safe = re.sub(r"[^a-zA-Z0-9_.-]+", "-", label)[:60]
        path = self.run_dir / f"dom_{self._shot_n:02d}_{safe}.html"
        try:
            path.write_text(await self.page.content(), encoding="utf-8")
            return str(path)
        except Exception:  # noqa: BLE001
            return ""

    async def is_logged_in(self) -> bool:
        try:
            await self.goto("https://www.instagram.com/", wait="domcontentloaded")
            await self.pause(1.0, 2.0)
            body = (await self.page.inner_text("body"))[:2000]
            if re.search(r"\b(Log in|Sign up)\b", body) and "/accounts/login" in self.page.url:
                return False
            return await self.page.locator('svg[aria-label="Home"], a[href="/direct/inbox/"]').count() > 0
        except Exception:  # noqa: BLE001
            return False

    async def current_handle(self) -> str | None:
        try:
            html = await self.page.content()
            m = re.search(r'"username":"([A-Za-z0-9._]{2,30})"', html)
            return m.group(1) if m else None
        except Exception:  # noqa: BLE001
            return None
