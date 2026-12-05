"""Limits and abuse protection for the public API (#289, docs/operations.md).

- Request bodies over a size answer 413 before they are read into memory.
- Per-client rate limiting (a token bucket per client address), off by default, answers 429 with
  Retry-After.
- Heavy endpoints (journeys, compare, diagnose, the network view, the driver cover) run at most
  ``max_heavy`` at a time; a request that waits longer than ``heavy_wait_s`` for a slot answers
  503 with Retry-After.

Every number is per uvicorn worker (the image runs two).
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from fastapi import HTTPException, Request

from .config import Settings, get_settings

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


def _settings(scope: Scope) -> Settings:
    """The app's settings, made in its lifespan (main.py)."""
    app = scope.get("app")
    s = getattr(getattr(app, "state", None), "settings", None)
    return s if s is not None else get_settings()


class ApiError(HTTPException):
    """An error answered as {"detail", "reason"}: ``reason`` is a stable, machine-readable code
    the web maps to its own message (docs/api.md, "Errors"; #411)."""

    def __init__(self, status: int, detail: str, reason: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(status, detail, headers=headers)
        self.reason = reason


async def _answer(
    send: Send, status: int, detail: str, headers: dict[str, str] | None = None, reason: str | None = None
) -> None:
    body = json.dumps({"detail": detail, **({"reason": reason} if reason else {})}).encode()
    raw = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    raw += [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": body})


# Paths whose bodies may be larger than RR_MAX_BODY_BYTES: the cover carries a whole plan, an
# upload an ERATV export (eratv.MAX_UPLOAD checks it again).
LARGE_BODIES = {"/api/drivers/cover": "max_cover_body_bytes", "/api/eratv/upload": "max_upload_body_bytes"}


class BodyLimit:
    """413 for a body over RR_MAX_BODY_BYTES, or over the larger limit of the LARGE_BODIES paths."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        s = _settings(scope)
        limit = getattr(s, LARGE_BODIES.get(scope["path"], "max_body_bytes"))
        too_big = f"request body over {limit} bytes"
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            if not declared.isdigit() or int(declared) > limit:
                await _answer(send, 413, too_big)
                return
            await self.app(scope, receive, send)
            return
        # no Content-Length (chunked): read up to the limit, then hand the body on
        chunks, size, more = [], 0, True
        while more:
            message = await receive()
            if message["type"] != "http.request":
                await self.app(scope, receive, send)  # a disconnect: let the app see it
                return
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            if size > limit:
                await _answer(send, 413, too_big)
                return
            more = message.get("more_body", False)
        body = b"".join(chunks)
        sent = False

        async def replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


class Buckets:
    """A token bucket per client: ``per_minute`` requests a minute on average, bursts of up to
    ``burst``; the least recently seen client is forgotten past ``clients``."""

    def __init__(self, per_minute: float, burst: int, clients: int = 10_000) -> None:
        self.rate, self.burst, self.clients = per_minute / 60, max(1, burst), clients
        self.buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()  # client: (tokens, when)

    def take(self, client: str, now: float) -> float:
        """0 when the request may go, else the seconds until it may."""
        tokens, when = self.buckets.pop(client, (float(self.burst), now))
        tokens = min(self.burst, tokens + (now - when) * self.rate)
        wait = 0.0 if tokens >= 1 else (1 - tokens) / self.rate
        self.buckets[client] = (tokens - 1 if wait == 0 else tokens, now)
        while len(self.buckets) > self.clients:  # forget the least recently seen
            self.buckets.popitem(last=False)
        return wait


class RateLimit:
    """Rate limiting on /api/ by client address (RR_RATE_LIMIT_PER_MIN, 0: off, the default;
    RR_RATE_LIMIT_BURST). Behind nginx the address is the X-Forwarded-For one that uvicorn's
    --proxy-headers takes from a trusted proxy."""

    def __init__(self, app: ASGIApp, prefix: str = "/api/") -> None:
        self.app, self.prefix = app, prefix
        self.buckets: Buckets | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(self.prefix):
            await self.app(scope, receive, send)
            return
        s = _settings(scope)
        if s.rate_limit_per_min <= 0:
            await self.app(scope, receive, send)
            return
        b = self.buckets
        if b is None or (b.rate, b.burst) != (s.rate_limit_per_min / 60, max(1, s.rate_limit_burst)):
            b = self.buckets = Buckets(s.rate_limit_per_min, s.rate_limit_burst)
        client = (scope.get("client") or ("unknown", 0))[0]
        wait = b.take(client, time.monotonic())
        if wait > 0:
            await _answer(send, 429, "too many requests", {"Retry-After": str(math.ceil(wait))}, "rate_limited")
            return
        await self.app(scope, receive, send)


class Heavy:
    """At most ``slots`` heavy requests at a time (RR_MAX_HEAVY_REQUESTS), each waiting up to
    ``wait_s`` (RR_HEAVY_WAIT_S) for a slot."""

    def __init__(self, slots: int, wait_s: float) -> None:
        self.slots, self.wait_s = max(1, slots), wait_s
        self._gate: asyncio.Semaphore | None = None

    async def acquire(self) -> None:
        if self._gate is None:
            self._gate = asyncio.Semaphore(self.slots)
        try:
            await asyncio.wait_for(self._gate.acquire(), self.wait_s)
        except TimeoutError:
            raise ApiError(
                503,
                "the planner is busy, try again shortly",
                "busy",
                headers={"Retry-After": str(max(1, round(self.wait_s)))},
            ) from None

    def release(self) -> None:
        assert self._gate is not None
        self._gate.release()


async def heavy(request: Request):
    """FastAPI dependency of the heavy endpoints: holds one of the app's Heavy slots."""
    gate: Heavy | None = getattr(request.app.state, "heavy", None)
    if gate is None:
        s = _settings(request.scope)
        gate = request.app.state.heavy = Heavy(s.max_heavy_requests, s.heavy_wait_s)
    await gate.acquire()
    try:
        yield
    finally:
        gate.release()
