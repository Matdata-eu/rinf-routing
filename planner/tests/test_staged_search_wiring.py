"""Staged journeys in POST /api/journeys (issue #203, ADR 0015): single-train plans per train,
plus the staged search's sequences, each leg routed and reported with its own train."""

import httpx
from test_search import OP, FakeReporter, FakeSnapper, route

from rinf_routing.engine import HandoverPlace, Snapped, StagedHandover, StagedLeg, StagedSequence
from rinf_routing.journeys import search
from rinf_routing.models import (
    GroupKind,
    HandoverKind,
    JourneyOptions,
    JourneyRequest,
    Level,
    PlaceRef,
    Train,
    Vehicle,
    VehicleGroup,
)

T = HandoverKind.TRANSLOADING


def train(id: str, load: str) -> Train:
    vs = [Vehicle(id="loco-" + id, label="L"), Vehicle(id=load, label=load)]
    groups = [VehicleGroup(vehicle="loco-" + id, kind=GroupKind.TRACTION), VehicleGroup(vehicle=load, count=10)]
    return Train(id=id, label=id, vehicles=vs, groups=groups)


BROAD, STD = train("broad", "hopper-1520"), train("std", "hopper-1435")


def request(trains=(BROAD, STD), via=(), **options) -> JourneyRequest:
    return JourneyRequest(
        origin=PlaceRef(iri=OP + "A"),
        destination=PlaceRef(iri=OP + "F"),
        via=[PlaceRef(iri=OP + v) for v in via],
        trains=list(trains),
        options=JourneyOptions(allow_transloading=True, **options),
    )


class Router:
    """A to F runs over the blocked track B-F for both trains; A to V and V to F are open."""

    def __init__(self):
        self.legs = []

    async def routes(self, env, origin, destination, via, train, tier, k, date, avoid=None):
        a, b = origin.place_iri.removeprefix(OP), destination.place_iri.removeprefix(OP)
        if (a, b) == ("A", "F"):
            return [route("A", "B", "F", tier=tier)] if tier >= 5 else []
        self.legs.append((a, b, train.id, tier))
        return [route(a, b, tier=tier)]


class Staged:
    def __init__(self):
        self.calls = []

    async def sequences(self, env, origin, destination, trains, places, tier, options, date, avoid=None):
        self.calls.append(([t.id for t in trains], [p.place.place_iri for p in places], tier))
        legs = (StagedLeg("broad", OP + "A", OP + "V", 10.0), StagedLeg("std", OP + "V", OP + "F", 10.0))
        hand = (StagedHandover(OP + "V", T, "broad", "std", 300.0, 0, "urn:facility:v"),)
        return [StagedSequence(legs, hand, 320.0)]


async def places(env, origin, destination, line, req):
    assert req.trains and origin.place_iri == OP + "A"  # line: the tier-5 route's (None here: no geometry)
    v = Snapped(ref=PlaceRef(iri=OP + "V"), vertices=[OP + "V"], label="Victor", place_iri=OP + "V")
    return [HandoverPlace(v, frozenset({T}), "urn:facility:v")]


async def test_a_transloading_plan_ranks_above_the_blocked_single_trains():
    router, staged = Router(), Staged()
    res = await search.search(request(), FakeSnapper(), router, FakeReporter(), staging=search.Staging(staged, places))
    best = res.plans[0]
    assert best.level is Level.A and [lg.train for lg in best.legs] == ["broad", "std"]
    (h,) = best.handovers
    assert (h.place.iri, h.place.label, h.kind, h.from_train, h.to_train, h.after_leg) == (
        OP + "V",
        "Victor",
        T,
        "broad",
        "std",
        0,
    )
    assert h.facility == "urn:facility:v" and h.cost_km == 300.0
    assert best.length_km == 20.0 and best.legs[1].segments[0].sections  # #211 fills sections per leg
    assert staged.calls == [(["broad", "std"], [OP + "V"], 2)]  # the accepted tier: missing data allowed
    assert sorted(router.legs) == [("A", "V", "broad", 2), ("V", "F", "std", 2)]
    assert {p.legs[0].train for p in res.plans[1:]} == {"broad", "std"}  # each train's own plan
    assert {"handover_places", "staged_search", "staged_legs"} <= set(res.timings_ms)


async def test_no_staged_search_with_one_train_or_via_points_or_no_handover():
    for req in (request(trains=(BROAD,)), request(via=("B",)), request(max_handovers=0)):
        staged = Staged()
        await search.search(req, FakeSnapper(), Router(), FakeReporter(), staging=search.Staging(staged, places))
        assert staged.calls == []


async def test_a_sequence_whose_leg_has_no_route_is_left_out():
    class NoLeg(Router):
        async def routes(self, env, origin, destination, via, train, tier, k, date, avoid=None):
            if destination.place_iri == OP + "F" and origin.place_iri == OP + "V":
                return []
            return await super().routes(env, origin, destination, via, train, tier, k, date, avoid)

    res = await search.search(
        request(), FakeSnapper(), NoLeg(), FakeReporter(), staging=search.Staging(Staged(), places)
    )
    assert all(not p.handovers for p in res.plans)


async def test_a_staged_search_failure_leaves_the_single_train_plans():
    class Down(Staged):
        async def sequences(self, *a, **kw):
            raise httpx.ReadTimeout("slow")

    res = await search.search(
        request(), FakeSnapper(), Router(), FakeReporter(), staging=search.Staging(Down(), places)
    )
    assert res.plans and all(not p.handovers for p in res.plans)
    assert res.timings_ms["staged_failed"] == 1


async def test_a_sequence_with_a_place_the_search_was_not_given_is_left_out():
    class Stray(Staged):
        async def sequences(self, *a, **kw):
            legs = (StagedLeg("broad", OP + "A", OP + "X", 10.0), StagedLeg("std", OP + "X", OP + "F", 10.0))
            return [StagedSequence(legs, (StagedHandover(OP + "X", T, "broad", "std", 300.0, 0, None),), 320.0)]

    res = await search.search(
        request(), FakeSnapper(), Router(), FakeReporter(), staging=search.Staging(Stray(), places)
    )
    assert res.plans and all(not p.handovers for p in res.plans)
