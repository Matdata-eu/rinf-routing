"""The Router (issue #19) on Fixtureland, built and routed on a real TripleTrail.

Known answers from tests/fixtures/fixtureland/build.py: Alpha to Foxtrot is 20 km via Bravo,
whose last section is 1520 mm (the blocked edge for a 1435 mm train), or 40 km via Golf. Alpha
to India has no contact line data (unknown: tier 2 admits it, tier 1 does not).

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

import os
from pathlib import Path

import pytest

from rinf_routing.config import Settings
from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.models import GroupKind, NetworkLevel, PlaceRef, Train, Vehicle, VehicleGroup, VehicleRole
from rinf_routing.network import build, sync
from rinf_routing.tripletrail import TripleTrail

URL = os.environ.get("RR_TEST_TRIPLETRAIL_URL")
DS = os.environ.get("RR_TEST_DATASET", "test")
FIXTURELAND = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "fixtureland" / "network.ttl"
ERA = "http://data.europa.eu/949/"
GRAPH = ERA + "graph/9100"
FX = "http://example.org/fixtureland/"
G1435 = ERA + "concepts/nominal-track-gauges/30"
AC25 = ERA + "concepts/energy-supply-systems/AC10"  # 25 kV 50 Hz, as Fixtureland states it (#182)

pytestmark = pytest.mark.skipif(not URL, reason="RR_TEST_TRIPLETRAIL_URL not set")


@pytest.fixture
async def tt():
    client = TripleTrail(
        Settings(tripletrail_url=URL, tripletrail_token=os.environ.get("RR_TEST_TRIPLETRAIL_TOKEN", ""))
    )
    for gid in ("9001", "9002", "9003"):
        await client.update(DS, f"DROP SILENT GRAPH <{ERA}graph/{gid}>")
    await client.put_graph(DS, GRAPH, FIXTURELAND.read_text())
    await build.build(client, DS, await sync.data_version(client, "no-such-dataset", DS))
    yield client
    await client.update(DS, f"DROP SILENT GRAPH <{GRAPH}>")
    await client.aclose()


def electric_1435() -> Train:
    loco = Vehicle(id="v", label="Electric 1435", values={"wheelSetGauge": [G1435], "energySupplySystem": [AC25]})
    roles = [VehicleRole.LEADING_CAB, VehicleRole.PANTOGRAPH_RAISED]
    return Train(
        id="t", label="T", vehicles=[loco], groups=[VehicleGroup(vehicle="v", kind=GroupKind.TRACTION, roles=roles)]
    )


async def snap(tt, key: str):
    return await NetworkSnapper(tt).snap(DS, PlaceRef(iri=f"{FX}op-{key}"))


async def test_the_unfiltered_shortest_way_and_k_alternatives(tt):
    a, f, b = await snap(tt, "A"), await snap(tt, "F"), f"{FX}op-B"
    routes = await TripleTrailRouter(tt).routes(DS, a, f, [], electric_1435(), tier=5, k=2, date=None)
    assert [r.length_km for r in routes] == [20.0, 40.0]
    assert b in routes[0].meta["vertices"] and routes[0].meta["vehicle"] is None
    first = routes[0].edges
    assert [e.network_level for e in first] == [NetworkLevel.SECTION_OF_LINE] * 2
    assert first[0].element == f"{FX}track-A-B" and (first[0].from_km, first[0].to_km) == (0.0, 10.0)
    assert first[1].element == f"{FX}track-B-F" and first[1].to_km == 20.0
    assert [e.places for e in first] == [[f"{FX}op-A", b], [b, f"{FX}op-F"]]
    assert routes[0].geometry["type"] == "LineString"
    assert routes[0].geometry["coordinates"][0] == [3.0, 56.0]  # Alpha, straight lines between points


async def test_a_1435_train_goes_around_the_blocked_1520_edge(tt):
    a, f = await snap(tt, "A"), await snap(tt, "F")
    routes = await TripleTrailRouter(tt).routes(DS, a, f, [], electric_1435(), tier=2, k=3, date=None)
    assert routes and all(r.tier == 2 for r in routes)
    assert routes[0].length_km == 40.0 and f"{FX}op-G" in routes[0].meta["vertices"]
    assert all(e.element != f"{FX}track-B-F" for r in routes for e in r.edges)
    assert routes[0].meta["vehicle"].startswith("urn:rr:profile:")


async def test_tier_1_leaves_out_unknown_values_and_tier_2_admits_them(tt):
    a, i = await snap(tt, "A"), await snap(tt, "I")
    router = TripleTrailRouter(tt)
    assert await router.routes(DS, a, i, [], electric_1435(), tier=1, k=1, date=None) == []
    tier2 = await router.routes(DS, a, i, [], electric_1435(), tier=2, k=1, date=None)
    assert [r.length_km for r in tier2] == [10.0]


async def test_via_points_route_leg_by_leg(tt):
    a, f, g = await snap(tt, "A"), await snap(tt, "F"), await snap(tt, "G")
    routes = await TripleTrailRouter(tt).routes(DS, a, f, [g], electric_1435(), tier=5, k=3, date=None)
    assert len(routes) == 1 and routes[0].length_km == 40.0
    assert [e.element for e in routes[0].edges] == [f"{FX}track-A-G", f"{FX}track-G-F"]
