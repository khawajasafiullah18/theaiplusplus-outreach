"""Self-healing selector resolution.

Instagram's DOM changes constantly and is randomised class names. Rather than
hard-coding one brittle CSS path per action, every semantic target carries an
ordered list of strategies (role/aria/text/css/xpath). The first strategy that
resolves is remembered in data/selector_cache.json so later runs are fast, and
when everything misses we raise SelectorMiss with a DOM snapshot instead of
dying silently — that snapshot is what lets you (or the LLM) repair the map.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .session import BrowserSession

CACHE_PATH: Path | None = None

# target name -> ordered strategies
# ("role", role, name) | ("css", selector) | ("xpath", expr) | ("text", text)
TARGETS: dict[str, list[tuple]] = {
    "dm_message_button": [
        ("role", "button", "Message"),
        ("xpath", "//div[@role='button'][.//*[text()='Message']]"),
        ("xpath", "//button[.//*[text()='Message']]"),
        ("css", "div[role='button']:has-text('Message')"),
    ],
    "dm_textbox": [
        ("css", "div[contenteditable='true'][role='textbox']"),
        ("css", "textarea[placeholder*='Message']"),
        ("xpath", "//div[@aria-label='Message' and @contenteditable='true']"),
        ("css", "div[contenteditable='true']"),
    ],
    "dm_thread_messages": [
        ("css", "div[role='row'] div[dir='auto']"),
        ("css", "div[role='main'] div[dir='auto']"),
    ],
    "post_link": [
        ("css", "a[href*='/p/']"),
        ("css", "a[href*='/reel/']"),
    ],
    "profile_followers_link": [
        ("css", "a[href$='/followers/']"),
        ("xpath", "//a[contains(@href,'/followers/')]"),
    ],
    "profile_bio": [
        ("css", "header section div[dir='auto']"),
        ("xpath", "//header//h1/following::*[1]"),
    ],
    "scroll_container": [
        ("css", "div[role='dialog'] div[style*='overflow']"),
        ("css", "main div[style*='overflow-y']"),
        ("css", "body"),
    ],
}


def set_cache_path(path: Path) -> None:
    global CACHE_PATH
    CACHE_PATH = path


def _load() -> dict[str, int]:
    if CACHE_PATH is None or not CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save(data: dict[str, int]) -> None:
    if CACHE_PATH is None:
        return
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def remember(target: str, index: int) -> None:
    data = _load()
    if data.get(target) != index:
        data[target] = index
        _save(data)


class SelectorMiss(RuntimeError):
    def __init__(self, target: str, snapshot: str = ""):
        super().__init__(f"No strategy resolved for '{target}'. DOM snapshot: {snapshot}")
        self.target = target
        self.snapshot = snapshot


def _build(page, strategy: tuple) -> Any:
    kind = strategy[0]
    if kind == "css":
        return page.locator(strategy[1])
    if kind == "xpath":
        return page.locator(f"xpath={strategy[1]}")
    if kind == "text":
        return page.get_by_text(strategy[1], exact=False)
    if kind == "role":
        role, name = strategy[1], strategy[2]
        return page.get_by_role(role, name=name, exact=False)
    raise ValueError(f"Unknown strategy kind {kind}")


async def resolve(session: BrowserSession, target: str, *, timeout_ms: int = 4000,
                  visible: bool = True, remember_hit: bool = True,
                  first: bool = True) -> Any:
    strategies = TARGETS.get(target)
    if not strategies:
        raise KeyError(f"Unknown selector target '{target}'")

    page = session.page
    order = list(range(len(strategies)))
    cached = _load().get(target)
    if isinstance(cached, int) and cached in order:
        order.remove(cached)
        order.insert(0, cached)

    for idx in order:
        strategy = strategies[idx]
        try:
            loc = _build(page, strategy)
            if await loc.count() == 0:
                continue
            if first and visible and not await loc.first.is_visible():
                continue
            if remember_hit:
                remember(target, idx)
            return loc.first if first else loc
        except Exception:  # noqa: BLE001
            continue

    snapshot = await session.dom_snapshot(f"miss-{target}")
    raise SelectorMiss(target, snapshot)


async def resolve_all(session: BrowserSession, target: str, **kwargs: Any) -> Any:
    kwargs["first"] = False
    return await resolve(session, target, **kwargs)


async def try_resolve_all(session: BrowserSession, target: str, **kwargs: Any) -> Any | None:
    try:
        return await resolve_all(session, target, **kwargs)
    except SelectorMiss:
        return None


async def try_resolve(session: BrowserSession, target: str, **kwargs: Any) -> Any | None:
    try:
        return await resolve(session, target, **kwargs)
    except SelectorMiss:
        return None


def reset_cache() -> None:
    _save({})
