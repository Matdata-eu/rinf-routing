"""Keep network builds out of the way of others on a shared TripleTrail (#436).

On the demo host, RINF Routing shares one TripleTrail with RINF Atlas. A PROD build runs heavy
queries for many minutes. TripleTrail keeps its caches per dataset (one engine per
``--dataset``), and a build writes only ``net-{env}`` and ``routing``, so it never drops
Atlas's caches. It does compete for CPU, memory and disk (docs/operations.md, "Build window").
Two settings bound that:

- ``RR_BUILD_WINDOW`` (``HH:MM-HH:MM`` in ``RR_BUILD_TZ``, may wrap midnight): a rebuild for new
  data waits until the window opens. An environment that has no network yet builds at once.
- ``RR_BUILD_PAUSE_S``: a pause after each build stage. With it, the build also probes
  TripleTrail with a tiny query and, while the probe takes longer than ``RR_BUILD_SLOW_MS``,
  waits longer (``RR_BUILD_BACKOFF_MAX_S`` in all per pause) before the next stage.

Both are off by default: staging and the acceptance stack build at once and at full speed.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from datetime import time as clock_time
from zoneinfo import ZoneInfo

from ..tripletrail import TripleTrail

log = logging.getLogger(__name__)

PROBE = "SELECT ?s WHERE { ?s ?p ?o } LIMIT 1"


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Window:
    start: clock_time
    end: clock_time

    def contains(self, t: clock_time) -> bool:
        if self.start <= self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end  # wraps midnight, e.g. 22:00-04:00


def parse_window(value: str) -> Window | None:
    """``02:00-06:00`` → a Window; empty → None (always open). A malformed value is an error at
    start-up, not a window that never opens."""
    value = value.strip()
    if not value:
        return None
    try:
        a, b = (clock_time.fromisoformat(part.strip()) for part in value.split("-"))
    except ValueError as e:
        raise ValueError(f"RR_BUILD_WINDOW must look like 02:00-06:00, not {value!r}") from e
    if a == b:
        raise ValueError(f"RR_BUILD_WINDOW {value!r} is empty")
    return Window(a, b)


@dataclass(frozen=True)
class Pacing:
    window: Window | None = field(default_factory=lambda: parse_window(_env("RR_BUILD_WINDOW", "")))
    tz: str = field(default_factory=lambda: _env("RR_BUILD_TZ", "UTC"))
    pause_s: float = field(default_factory=lambda: float(_env("RR_BUILD_PAUSE_S", "0")))
    slow_ms: float = field(default_factory=lambda: float(_env("RR_BUILD_SLOW_MS", "500")))
    backoff_max_s: float = field(default_factory=lambda: float(_env("RR_BUILD_BACKOFF_MAX_S", "300")))

    def in_window(self, now: datetime | None = None) -> bool:
        if self.window is None:
            return True
        now = (now or datetime.now(UTC)).astimezone(ZoneInfo(self.tz))
        return self.window.contains(now.time().replace(tzinfo=None))

    async def breathe(
        self,
        tt: TripleTrail,
        dataset: str,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> float:
        """After a build stage: pause, then wait while TripleTrail answers the probe slowly, at
        most ``backoff_max_s`` more. Returns the seconds waited (0 when pacing is off)."""
        if self.pause_s <= 0:
            return 0.0
        waited = self.pause_s
        await sleep(self.pause_s)
        while True:
            t0 = clock()
            await tt.select(dataset, PROBE)
            ms = (clock() - t0) * 1000
            if ms <= self.slow_ms or waited >= self.pause_s + self.backoff_max_s:
                if ms > self.slow_ms:
                    log.warning("TripleTrail still slow (%.0f ms) after %.0f s; the build goes on", ms, waited)
                return waited
            step = min(self.pause_s * 2, self.pause_s + self.backoff_max_s - waited)
            log.info("TripleTrail answers slowly (%.0f ms > %.0f ms): the build waits %.0f s", ms, self.slow_ms, step)
            await sleep(step)
            waited += step
