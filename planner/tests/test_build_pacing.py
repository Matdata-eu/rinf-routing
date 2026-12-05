"""Build window and pacing on a shared TripleTrail (#436), with a fake clock."""

from datetime import UTC, datetime
from datetime import time as clock_time

import httpx
import pytest
from test_network import fake_tripletrail

from rinf_routing.config import Settings
from rinf_routing.network import pacing, sync
from rinf_routing.tripletrail import TripleTrail

LOADED = [("http://data.europa.eu/949/graph/0082", "fp1")]
NIGHT = pacing.Pacing(window=pacing.parse_window("02:00-06:00"), tz="Europe/Brussels", pause_s=0)


def at(hour: int, minute: int = 0) -> datetime:
    """A December instant in UTC; Brussels is one hour ahead."""
    return datetime(2026, 12, 7, hour, minute, tzinfo=UTC)


def test_a_window_holds_its_start_not_its_end_and_may_wrap_midnight():
    w = pacing.parse_window("02:00-06:00")
    assert w.contains(clock_time(2)) and w.contains(clock_time(5, 59)) and not w.contains(clock_time(6))
    late = pacing.parse_window("22:30-04:00")
    assert late.contains(clock_time(23)) and late.contains(clock_time(3)) and not late.contains(clock_time(12))
    assert pacing.parse_window("") is None and pacing.Pacing(window=None).in_window(at(12))


@pytest.mark.parametrize("value", ["2-6", "02:00", "02:00-02:00", "26:00-04:00"])
def test_a_malformed_window_is_refused(value):
    with pytest.raises(ValueError, match="RR_BUILD_WINDOW"):
        pacing.parse_window(value)


def test_the_window_is_in_its_time_zone():
    assert NIGHT.in_window(at(1, 30))  # 02:30 in Brussels
    assert not NIGHT.in_window(at(5, 30))  # 06:30 in Brussels


async def test_new_data_outside_the_window_waits_and_inside_it_builds():
    state = {"loaded": [("http://data.europa.eu/949/graph/0082", "fp0")]}
    tt = fake_tripletrail(state)
    state["built"] = sync.version_of(state["loaded"])
    state["loaded"] = LOADED  # new RINF data
    assert await sync.refresh(tt, "atlas", "prod", now=at(12), pace=NIGHT) is None
    assert not state.get("puts")
    report = await sync.refresh(tt, "atlas", "prod", now=at(2), pace=NIGHT)
    assert report is not None and report.data_version == sync.version_of(LOADED)


async def test_an_environment_without_a_network_builds_outside_the_window():
    state = {"loaded": LOADED}
    assert await sync.refresh(fake_tripletrail(state), "atlas", "prod", now=at(12), pace=NIGHT) is not None


def test_the_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("RR_BUILD_WINDOW", "01:00-05:00")
    monkeypatch.setenv("RR_BUILD_TZ", "Europe/Oslo")
    monkeypatch.setenv("RR_BUILD_PAUSE_S", "5")
    p = pacing.Pacing()
    assert p.window == pacing.Window(clock_time(1), clock_time(5)) and p.tz == "Europe/Oslo" and p.pause_s == 5


class Clock:
    """A fake monotonic clock: each probe costs the next of ``probe_ms``; sleeps add up."""

    def __init__(self, probe_ms: list[float]):
        self.now = 0.0
        self.probe_ms = probe_ms
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.now += s

    def tripletrail(self) -> TripleTrail:
        def handler(request: httpx.Request) -> httpx.Response:
            self.now += self.probe_ms.pop(0) / 1000
            return httpx.Response(200, json={"results": {"bindings": []}})

        return TripleTrail(
            Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler))
        )


async def test_pacing_pauses_after_a_stage_and_backs_off_while_tripletrail_is_slow():
    pace = pacing.Pacing(window=None, pause_s=5, slow_ms=500, backoff_max_s=60)
    clock = Clock([2000, 900, 100])  # slow, slow, fast
    assert await pace.breathe(clock.tripletrail(), "prod", sleep=clock.sleep, clock=clock) == 25
    assert clock.slept == [5, 10, 10]


async def test_backing_off_stops_at_its_limit():
    pace = pacing.Pacing(window=None, pause_s=5, slow_ms=500, backoff_max_s=15)
    clock = Clock([2000, 2000, 2000])
    assert await pace.breathe(clock.tripletrail(), "prod", sleep=clock.sleep, clock=clock) == 20
    assert clock.slept == [5, 10, 5]


async def test_no_pause_and_no_probe_by_default():
    clock = Clock([])
    assert await pacing.Pacing(window=None, pause_s=0).breathe(clock.tripletrail(), "prod", sleep=clock.sleep) == 0
    assert clock.slept == []
