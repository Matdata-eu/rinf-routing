"""What differs from today along a future-dated plan (#294)."""

from test_search import FakeReporter, FakeRouter, FakeSnapper, edge, request

from rinf_routing.engine import Route
from rinf_routing.journeys import differs, search
from rinf_routing.models import (
    Finding,
    Leg,
    Level,
    NetworkLevel,
    Plan,
    RuleCategory,
    RuleResult,
    Segment,
    Train,
    Vehicle,
    VehicleGroup,
)
from rinf_routing.network import validity

X = "http://example.org/"
TODAY, LATER = "2026-12-05", "2027-03-01"
SOL = NetworkLevel.SECTION_OF_LINE

# Validity (start, end) and canonical URI per element; no row: always valid, no other version.
VALID = {
    X + "track-new": ("2027-01-01", None),  # opens, no version today
    X + "track-27": ("2027-01-01", None),  # Germany's 2027 version: gauge changes
    X + "track-26": (None, "2026-12-31"),
    X + "track-same-27": ("2027-01-01", None),  # new version, same values
    X + "track-same-26": (None, "2026-12-31"),
    X + "sol-closing": (None, "2027-01-31"),  # on today's shortest route, gone by the date
}
CANONICAL = {
    X + "track-27": "c1",
    X + "track-26": "c1",
    X + "track-same-27": "c2",
    X + "track-same-26": "c2",
}


class FakeTT:
    def __init__(self):
        self.queries: list[str] = []

    async def select(self, dataset, query, timeout=None):
        self.queries.append(query)
        if "canonicalURI" in query:
            return [
                {"e": e, "t": t}
                for e, c in CANONICAL.items()
                for t, c2 in CANONICAL.items()
                if c == c2 and t != e and f"<{e}>" in query
            ]
        return [
            {"s": s, "v": s + "#v", **({"start": a} if a else {}), **({"end": b} if b else {})}
            for s, (a, b) in VALID.items()
            if f"<{s}>" in query
        ]


def finding(track: str, key: str, value: str, result=RuleResult.PASS) -> Finding:
    return Finding(
        rule=X + "rule#" + key,
        key=key,
        result=result,
        category=RuleCategory.TECHNICAL,
        derogable=False,
        message="m",
        infra_value=value,
        elements=[track],
    )


class Reporter:
    def __init__(self):
        self.asked: list[list[str]] = []

    async def findings(self, env, tracks, train):
        self.asked.append(list(tracks))
        values = {
            X + "track-27": ("1520", RuleResult.FAIL),
            X + "track-26": ("1435", RuleResult.PASS),
            X + "track-same-27": ("1435", RuleResult.PASS),
            X + "track-same-26": ("1435", RuleResult.PASS),
        }
        return {t: [finding(t, "wheelSetGauge", *values[t])] for t in tracks if t in values}


def plan(*tracks: str) -> Plan:
    segs = [
        Segment(
            index=i,
            from_km=i,
            to_km=i + 1,
            level=Level.A,
            network_level=SOL,
            sections=[X + "sol-" + t.rsplit("-", 1)[-1]],
            elements=[t],
            findings=[finding(t, "wheelSetGauge", "1435")],
        )
        for i, t in enumerate(tracks)
    ]
    leg = Leg(train="t", level=Level.A, length_km=len(tracks), segments=segs)
    return Plan(id="p", rank=1, level=Level.A, is_shortest=True, tier=5, length_km=len(tracks), legs=[leg])


TRAIN = Train(id="t", label="T", vehicles=[Vehicle(id="v", label="V")], groups=[VehicleGroup(vehicle="v")])


async def test_new_and_changed_elements_and_closures_today():
    p = plan(X + "track-new", X + "track-27", X + "track-same-27", X + "track-always")
    today_route = Route(edges=[edge("A", "B", 0, 1, element=X + "sol-closing")], length_km=1, tier=5)
    closed = await differs.annotate(FakeTT(), Reporter(), "prod", [p], {"t": TRAIN}, LATER, TODAY, today_route)
    got = [(c.kind, c.element, c.key, c.value, c.today_value) for c in p.changes]
    assert got == [
        ("new", X + "track-new", None, None, None),
        ("changed", X + "track-27", "wheelSetGauge", "1520", "1435"),
    ]
    changed = p.changes[1]
    assert (changed.today_element, changed.result, changed.today_result) == (X + "track-26", "fail", "pass")
    assert (p.changes[0].leg, p.changes[0].segment, p.changes[0].valid_from) == (0, 0, "2027-01-01")
    assert [(c.kind, c.element, c.valid_until) for c in closed] == [("closed", X + "sol-closing", "2027-01-31")]


async def test_nothing_differs_today():
    p = plan(X + "track-new")
    tt = FakeTT()
    assert await differs.annotate(tt, Reporter(), "prod", [p], {"t": TRAIN}, TODAY, TODAY) == []
    assert p.changes == [] and tt.queries == []


async def test_a_dated_search_lists_changes_and_a_search_for_today_does_not(monkeypatch):
    monkeypatch.setattr(validity, "today", lambda: TODAY)
    calls: list = []

    async def annotate(tt, reporter, env, plans, trains, day, today, today_route=None):
        calls.append((day, today, today_route is not None))
        return []

    monkeypatch.setattr(differs, "annotate", annotate)
    router = FakeRouter()
    await search.search(request(), FakeSnapper(), router, FakeReporter(), changes=search.Changes(FakeTT()))
    req = request()
    req.date = LATER
    res = await search.search(req, FakeSnapper(), router, FakeReporter(), changes=search.Changes(FakeTT()))
    assert calls == [(LATER, TODAY, True)]
    assert "changes" in res.timings_ms
