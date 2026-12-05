"""Vehicle alternatives matrix (journeys/compare.py, #160)."""

from fastapi.testclient import TestClient
from test_search import OP, FakeSnapper, gauge_fail, route

from rinf_routing import main
from rinf_routing.journeys import compare
from rinf_routing.models import (
    CompareRequest,
    Finding,
    Level,
    PlaceRef,
    RuleCategory,
    RuleResult,
    Train,
    Vehicle,
    VehicleGroup,
)


def train(tid: str) -> Train:
    return Train(id=tid, label=tid.title(), vehicles=[Vehicle(id="v", label="V")], groups=[VehicleGroup(vehicle="v")])


def request(*ids: str) -> CompareRequest:
    return CompareRequest(
        origin=PlaceRef(iri=OP + "A"), destination=PlaceRef(iri=OP + "F"), trains=[train(i) for i in ids]
    )


def unknown(element: str) -> Finding:
    return Finding(
        rule="http://example.org/rule#current",
        key="maxTrainCurrent",
        result=RuleResult.UNKNOWN,
        category=RuleCategory.TECHNICAL,
        derogable=False,
        message="RINF has no current limit here.",
        elements=[element],
    )


class Router:
    """Alpha to Foxtrot via Bravo; the rule filter shuts it for the narrow train."""

    def __init__(self):
        self.calls = []
        self.avoids = []

    async def routes(self, env, origin, destination, via, t, tier, k, date, avoid=None):
        self.calls.append((tier, t.id))
        self.avoids.append(avoid)
        if avoid and OP + "B" in avoid.places:
            return [route("A", "G", "F", km=20, tier=tier)]
        if tier == 5 or t.id != "narrow":
            return [route("A", "B", "F", tier=tier)]
        return []


class Reporter:
    """Bravo to Foxtrot has the wrong gauge for the narrow train; Alpha to Bravo lacks data for all."""

    def __init__(self):
        self.calls = []

    async def sections(self, env, elements):
        return {}

    async def report(self, env, r, t):
        self.calls.append(t.id)
        out = {}
        for e in r.edges:
            if e.element.endswith("track-A-B"):
                out[e.element] = {e.element: [unknown(e.element)]}
            if e.element.endswith("track-B-F") and t.id == "narrow":
                out[e.element] = {e.element: [gauge_fail(e.element)]}
        return out


async def test_each_train_gets_its_best_level_and_only_differing_rules_are_listed():
    router = Router()
    res = await compare.compare(request("narrow", "broad"), FakeSnapper(), router, Reporter())
    assert [(c.train, c.level) for c in res.trains] == [("narrow", Level.E), ("broad", Level.B)]
    assert res.trains[0].diagnosis_available and not res.trains[1].diagnosis_available
    assert res.trains[1].plan is not None and res.trains[1].plan.rank == 1
    # the missing current limit is the same for both: not a difference
    assert [(r.key, r.results) for r in res.rules] == [
        ("wheelSetGauge", {"narrow": RuleResult.FAIL, "broad": RuleResult.PASS})
    ]


async def test_tier_5_is_routed_once_for_all_trains():
    router = Router()
    res = await compare.compare(request("narrow", "broad", "third"), FakeSnapper(), router, Reporter())
    assert [c for c in router.calls if c[0] == 5] == [(5, "narrow")]
    assert sorted(c for c in router.calls if c[0] != 5) == sorted(
        (t, i) for t in range(1, 5) for i in ("narrow", "broad", "third")
    )
    assert {"snap", "tier_5", "trains", "total", "broad.report"} <= set(res.timings_ms)


async def test_a_train_without_a_route_has_no_level_and_no_column():
    class Nowhere(Router):
        async def routes(self, env, origin, destination, via, t, tier, k, date, avoid=None):
            return [] if tier == 5 or t.id == "lost" else [route("A", "B", "F", tier=tier)]

    res = await compare.compare(request("narrow", "lost"), FakeSnapper(), Nowhere(), Reporter())
    assert [(c.train, c.level, c.plan) for c in res.trains][1] == ("lost", None, None)
    assert res.trains[1].diagnosis_available
    assert all(set(r.results) == {"narrow"} for r in res.rules) and res.rules == []


async def test_avoided_places_apply_to_every_train_and_the_shared_tier():
    """Avoid is resolved once and passed to tier 5 and to each train's tiers (as /api/journeys);
    each train's constraint cost compares with its best route without them."""
    router = Router()
    req = request("narrow", "broad").model_copy(update={"avoid": [PlaceRef(iri=OP + "B")]})
    res = await compare.compare(req, FakeSnapper(), router, Reporter())
    with_avoid = [a for a in router.avoids if a is not None]
    assert len(with_avoid) == 1 + 4 * 2 and all(a.places == (OP + "B",) for a in with_avoid)  # tier 5 once, 1-4 each
    assert len(router.avoids) - len(with_avoid) == 5 * 2  # each train's best route without via and avoid
    assert all(c.plan.legs[0].places == [OP + x for x in "AGF"] for c in res.trains)
    assert res.rules == []  # the detour avoids the 1520 mm section: both trains reach the same level


def test_endpoint_takes_at_most_five_trains_with_distinct_ids(monkeypatch):
    monkeypatch.setattr(main, "_engine", lambda: (FakeSnapper(), Router(), Reporter()))
    with TestClient(main.app) as c:
        ok = c.post("/api/journeys/compare", json=request("narrow", "broad").model_dump(mode="json"))
        body = request("narrow").model_dump(mode="json")
        six = c.post("/api/journeys/compare", json=body | {"trains": [train(f"t{i}").model_dump() for i in range(6)]})
        same = c.post("/api/journeys/compare", json=body | {"trains": [train("a").model_dump()] * 2})
    assert ok.status_code == 200 and [t["level"] for t in ok.json()["trains"]] == ["E", "B"]
    assert six.status_code == 422 and same.status_code == 422
