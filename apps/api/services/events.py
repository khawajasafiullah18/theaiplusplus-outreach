"""In-process pub/sub for live run events (SSE), mirrored into SQLite."""
from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import datetime
from typing import Any, AsyncIterator

from ..db import log_event, now_iso


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[int | None, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, run_id: int | None = None) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subs[run_id].add(q)
        self._subs[None].add(q)  # everyone receives global events too
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        for key in list(self._subs):
            self._subs[key].discard(q)
            if not self._subs[key]:
                self._subs.pop(key, None)

    def publish(self, event: dict[str, Any], run_id: int | None = None) -> None:
        payload = {
            "ts": now_iso(),
            **event,
            "run_id": run_id if run_id is not None else event.get("run_id"),
        }
        targets = set(self._subs.get(None, set()))
        if run_id is not None:
            targets |= set(self._subs.get(run_id, set()))
        for q in targets:
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def emit(self, run_id: int | None, kind: str, message: str,
             level: str = "info", data: dict | None = None) -> None:
        log_event(kind, message, run_id=run_id, level=level, data=data)
        self.publish({"kind": kind, "message": message, "level": level,
                      "data": data or {}}, run_id)


bus = EventBus()


async def sse_stream(run_id: int | None = None,
                     keepalive: float = 15.0) -> AsyncIterator[str]:
    q = bus.subscribe(run_id)
    try:
        yield f"event: ready\ndata: {json.dumps({'run_id': run_id, 'at': now_iso()})}\n\n"
        while True:
            try:
                item = await asyncio.wait_for(q.get(), timeout=keepalive)
                yield f"data: {json.dumps(item, default=str)}\n\n"
            except asyncio.TimeoutError:
                yield f": ping {datetime.now():%H:%M:%S}\n\n"
    finally:
        bus.unsubscribe(q)
