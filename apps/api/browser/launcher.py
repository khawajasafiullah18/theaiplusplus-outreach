"""One-click browser launcher.

Replaces the two manual setup steps (start Chrome with remote debugging, then
point the app at it) with a single call: if a debuggable browser is already
listening we attach to it, otherwise we spawn one with a dedicated persistent
profile and wait for the debugging port to come up.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

_WINDOWS_CANDIDATES = [
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
]
_MAC_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]
_NIX_CANDIDATES = [
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
]


def cdp_port(cdp_url: str) -> int:
    tail = cdp_url.rstrip("/").rsplit(":", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 9222


def _probe(cdp_url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"{cdp_url.rstrip('/')}/json/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


_probe_cache: dict[str, tuple[float, bool]] = {}


def connected(cdp_url: str, ttl: float = 8.0) -> bool:
    """Cheap, cached CDP liveness check so /health polling stays fast."""
    import time

    now = time.monotonic()
    hit = _probe_cache.get(cdp_url)
    if hit and now - hit[0] < ttl:
        return hit[1]
    ok = _probe(cdp_url)
    _probe_cache[cdp_url] = (now, ok)
    return ok


def find_browser() -> str | None:
    """Locate a Chromium-family binary we can drive."""
    if sys.platform.startswith("win"):
        roots = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        for root in roots:
            if not root:
                continue
            for rel in _WINDOWS_CANDIDATES:
                p = Path(root) / rel
                if p.exists():
                    return str(p)
        return None

    if sys.platform == "darwin":
        for p in _MAC_CANDIDATES:
            if Path(p).exists():
                return p
        return None

    for name in _NIX_CANDIDATES:
        found = shutil.which(name)
        if found:
            return found
    return None


def _spawn(binary: str, port: int, profile_dir: Path) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    args = [
        binary,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-features=Translate",
        "https://www.instagram.com/",
    ]
    if sys.platform.startswith("win"):
        # DETACHED_PROCESS keeps the browser alive after this request finishes.
        subprocess.Popen(  # noqa: S603
            args,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    else:
        subprocess.Popen(  # noqa: S603
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


async def launch(cdp_url: str, data_dir: Path, wait_seconds: float = 25.0) -> dict[str, Any]:
    """Attach to a running debug browser or start one. Always returns a status."""
    port = cdp_port(cdp_url)

    if _probe(cdp_url):
        return {"ok": True, "state": "attached", "port": port, "message": "Browser already connected."}

    binary = find_browser()
    if not binary:
        return {
            "ok": False,
            "state": "missing",
            "port": port,
            "message": "No Chrome or Edge install found on this machine.",
        }

    try:
        _spawn(binary, port, data_dir / "chrome-profile")
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "state": "error",
            "port": port,
            "message": f"Could not start the browser: {exc}",
        }

    deadline = asyncio.get_running_loop().time() + wait_seconds
    while asyncio.get_running_loop().time() < deadline:
        if _probe(cdp_url):
            return {"ok": True, "state": "launched", "port": port, "message": "Browser connected."}
        await asyncio.sleep(0.4)

    return {
        "ok": False,
        "state": "timeout",
        "port": port,
        "message": f"Browser started but never opened port {port}. Close other Chrome windows and try again.",
    }
