"""Staged search (issue #202) on Fixtureland and a real TripleTrail: the 1520 mm grain train to
Victor, transloading, and a 1435 mm grain train on to Whiskey (README: "transload at Victor").

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

import json

from test_router_tripletrail import DS, FIXTURELAND, FX, pytestmark, tt  # noqa: F401

from rinf_routing.engine import HandoverPlace
from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.stopgap.staged import StopgapStagedSearch
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.models import (
    GroupKind,
    HandoverKind,
    JourneyOptions,
    PlaceRef,
    Train,
    Vehicle,
    VehicleGroup,
    VehicleRole,
)
from rinf_routing.network import rule_data

VEHICLES = json.loads((FIXTURELAND.parent / "vehicles.json").read_text())
T = HandoverKind.TRANSLOADING


def grain(id: str, loco: str, hopper: str) -> Train:
    lv, hv = Vehicle(**VEHICLES[loco]), Vehicle(**VEHICLES[hopper])
    # one gauging profile for the whole train: the gauging rule finds none common to GA and GC
    hv.values["gaugingProfile"] = lv.values["gaugingProfile"]
    groups = [
        VehicleGroup(vehicle=lv.id, kind=GroupKind.TRACTION, roles=[VehicleRole.LEADING_CAB]),
        VehicleGroup(vehicle=hv.id, count=32),
    ]
    return Train(
        id=id, label=id, vehicles=[lv, hv], groups=groups, values={"maxDeceleration": 1.0, "brakingDeceleration": 0.8}
    )


async def sequences(tt, victor_kinds, yankee_kinds):  # noqa: F811
    snapper = NetworkSnapper(tt)
    u1, u2, u3, u4 = [await snapper.snap(DS, PlaceRef(iri=f"{FX}op-{x}")) for x in ("U1", "U2", "U3", "U4")]
    places = [
        HandoverPlace(u2, frozenset(victor_kinds), f"{FX}facility-U2"),
        HandoverPlace(u4, frozenset(yankee_kinds)),
    ]
    trains = [grain("1520", "loco-m62-1520", "hopper-1520"), grain("1435", "loco-diesel-1435", "hopper-1435")]
    search = StopgapStagedSearch(tt, TripleTrailRouter(tt, rule_data.read_rules()))
    return await search.sequences(DS, u1, u3, trains, places, 2, JourneyOptions(allow_transloading=True), None)


async def test_the_grain_journey_transloads_at_victor(tt):  # noqa: F811
    (s,) = await sequences(tt, {T}, set())
    assert [(leg.train, leg.origin, leg.destination, leg.km) for leg in s.legs] == [
        ("1520", f"{FX}op-U1", f"{FX}op-U2", 30.0),
        ("1435", f"{FX}op-U2", f"{FX}op-U3", 50.0),
    ]
    assert s.handovers[0].kind is T and s.handovers[0].facility == f"{FX}facility-U2"
    assert s.cost_km == 380.0


async def test_yankee_would_be_shorter_with_a_facility(tt):  # noqa: F811
    seqs = await sequences(tt, {T}, {T})
    assert [(s.handovers[0].place, s.cost_km) for s in seqs] == [(f"{FX}op-U4", 320.0), (f"{FX}op-U2", 380.0)]
