"""Diagnosis (issue #63) on Fixtureland and a real TripleTrail: a 1520 mm train from Uniform to
Whiskey is cut where 1520 mm ends (Victor and Yankee); Xray joins the network only from 2099.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

import json

from test_router_tripletrail import DS, FIXTURELAND, FX, electric_1435, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.stopgap.diagnoser import StopgapDiagnoser
from rinf_routing.engine.stopgap.reporter import StopgapReporter
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.models import DiagnosisKind, GroupKind, PlaceRef, Train, Vehicle, VehicleGroup, VehicleRole
from rinf_routing.network import rule_data

VEHICLES = json.loads((FIXTURELAND.parent / "vehicles.json").read_text())


def grain_1520() -> Train:
    loco, hopper = Vehicle(**VEHICLES["loco-m62-1520"]), Vehicle(**VEHICLES["hopper-1520"])
    groups = [
        VehicleGroup(vehicle=loco.id, kind=GroupKind.TRACTION, roles=[VehicleRole.LEADING_CAB]),
        VehicleGroup(vehicle=hopper.id, count=32),
    ]
    return Train(id="grain", label="Grain", vehicles=[loco, hopper], groups=groups, values={"maxDeceleration": 1.0})


async def diagnose(tt, a: str, b: str, train: Train, tier: int = 2, date: str | None = None):  # noqa: F811
    rules = rule_data.read_rules()
    router = TripleTrailRouter(tt, rules)
    snapper = NetworkSnapper(tt)
    stops = [await snapper.snap(DS, PlaceRef(iri=f"{FX}op-{x}")) for x in (a, b)]
    return await StopgapDiagnoser(tt, router, StopgapReporter(tt, rules)).diagnose(DS, stops, train, tier, date)


async def test_the_gauge_cut_is_named_by_rule_and_place(tt):  # noqa: F811
    d = await diagnose(tt, "U1", "U3", grain_1520())
    assert d.kind is DiagnosisKind.CUT_BY_RULE and d.rule == "wheelSetGauge"
    assert sorted(p.uopid for p in d.frontier) == ["FXU2", "FXU4"]
    assert d.cuts[0].edges == 2 and d.cuts[0].result.value == "fail"
    assert "Victor" in d.message and "Yankee" in d.message
    assert d.cuts[0].geometry["type"] in ("LineString", "MultiLineString")
    assert d.origin_area["type"] == "Polygon"  # #173: what the 1520 mm train reaches, for the map
    assert d.destination_area is None  # it can use no track at Uniform 3: nothing to outline


async def test_xray_is_not_connected_today_but_is_in_2099(tt):  # noqa: F811
    d = await diagnose(tt, "A", "X", electric_1435(), date="2026-12-05")
    assert d.kind is DiagnosisKind.NOT_CONNECTED and "not connected" in d.message
    assert [x.graph for x in d.datasets] == ["http://data.europa.eu/949/graph/9100"]
    assert d.origin_area and d.origin_area["type"] == "Polygon"  # the main network around A
    later = await diagnose(tt, "A", "X", electric_1435(), tier=5, date="2099-06-01")
    assert later.kind is DiagnosisKind.CONNECTED


async def test_nothing_to_explain_when_a_route_reaches_the_tier(tt):  # noqa: F811
    d = await diagnose(tt, "U1", "U2", grain_1520())
    assert d.kind is DiagnosisKind.CONNECTED and not d.cuts
