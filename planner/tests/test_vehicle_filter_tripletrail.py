"""Vehicle filtering on a materialised net-{env} (ADR 0013, issue #44), on a real TripleTrail.

Fixtureland's FX-06 case: from Alpha to Foxtrot the 20 km way via Bravo is 1520 mm, so a
1435 mm train must take the 40 km way via Golf, while the unfiltered network takes the short one.

Runs only when RR_TEST_TRIPLETRAIL_URL points at a TripleTrail 0.3.4 or later with the datasets
of test_network_tripletrail.py (``test`` with a union default graph, ``net-test``, ``routing``):

    RR_TEST_TRIPLETRAIL_URL=http://localhost:7878 RR_TEST_TRIPLETRAIL_TOKEN=... \
        pytest planner/tests/test_vehicle_filter_tripletrail.py
"""

import os
from pathlib import Path

import pytest

from rinf_routing.config import Settings
from rinf_routing.engine.stopgap import profiles
from rinf_routing.network import build, rule_data, sync
from rinf_routing.network.queries import HYBRID, PGR, net_dataset
from rinf_routing.tripletrail import TripleTrail

URL = os.environ.get("RR_TEST_TRIPLETRAIL_URL")
DS = os.environ.get("RR_TEST_DATASET", "test")
FIXTURELAND = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "fixtureland" / "network.ttl"
GRAPH = "http://data.europa.eu/949/graph/9100"
OTHER_TEST_GRAPHS = ["9001", "9002", "9003"]  # test_network_tripletrail.py's mini network
FX = "http://example.org/fixtureland/"
ERA = "http://data.europa.eu/949/"
G1435 = ERA + "concepts/nominal-track-gauges/30"
AC25 = ERA + "concepts/energy-supply-systems/AC10"  # 25 kV 50 Hz, as Fixtureland states it (#182)
NONE = ERA + "concepts/contact-line-systems/40"  # not electrified: the energy rule's none value

pytestmark = pytest.mark.skipif(not URL, reason="RR_TEST_TRIPLETRAIL_URL not set")


@pytest.fixture
async def tt():
    client = TripleTrail(
        Settings(tripletrail_url=URL, tripletrail_token=os.environ.get("RR_TEST_TRIPLETRAIL_TOKEN", ""))
    )
    for gid in OTHER_TEST_GRAPHS:
        await client.update(DS, f"DROP SILENT GRAPH <{ERA}graph/{gid}>")
    await client.put_graph(DS, GRAPH, FIXTURELAND.read_text())
    version = await sync.data_version(client, "no-such-dataset", DS)
    await build.build(client, DS, version)
    yield client
    await client.update(DS, f"DROP SILENT GRAPH <{GRAPH}>")
    await client.aclose()


async def op(tt: TripleTrail, uopid: str) -> str:
    rows = await tt.select(DS, f'SELECT ?op WHERE {{ ?op <{ERA}uopid> "{uopid}" }}')
    return rows[0]["op"]


async def route(
    tt: TripleTrail, start: str, end: str, vehicle: str | None = None, network: str = HYBRID
) -> tuple[float, list[str]]:
    filt = f'pgr:vehicle <{vehicle}> ; pgr:rules <{rule_data.RULES_GRAPH}> ; pgr:focus "c_track" ;' if vehicle else ""
    rows = await tt.select(
        net_dataset(DS),
        f"""PREFIX pgr: <{PGR}>
SELECT ?seq ?node ?agg_cost WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_dijkstra ; pgr:network <{network}> ; pgr:directed true ;
     pgr:start_vid "{start}" ; pgr:end_vid "{end}" ; {filt}
     pgr:seq ?seq ; pgr:node ?node ; pgr:agg_cost ?agg_cost . }} }} ORDER BY ?seq""",
    )
    return (float(rows[-1]["agg_cost"]) if rows else -1.0), [r["node"] for r in rows]


async def test_the_build_copies_rule_data_and_rules_into_net(tt):
    net = net_dataset(DS)
    gauges = await tt.select(net, f"SELECT (COUNT(*) AS ?n) WHERE {{ ?t <{ERA}wheelSetGauge> ?g }}")
    assert int(gauges[0]["n"]) >= 13  # one running track per Fixtureland section
    supply = await tt.select(
        net, f"SELECT ?e WHERE {{ ?t <{ERA}contactLineSystem>/<{ERA}energySupplySystem> ?e }} LIMIT 1"
    )
    assert supply
    rules = await tt.select(
        net, f"SELECT ?k WHERE {{ GRAPH <{rule_data.RULES_GRAPH}> {{ ?r <http://w3id.org/rinf-routing/ns#key> ?k }} }}"
    )
    assert {r["k"] for r in rules} >= {"wheelSetGauge", "energySupplySystem"}


async def test_a_1435_train_detours_around_the_1520_track(tt):
    a, b, f, g = [await op(tt, u) for u in ("FXA", "FXB", "FXF", "FXG")]
    cost, nodes = await route(tt, a, f)
    assert nodes[:1] == [a] and b in nodes and g not in nodes

    paths = rule_data.vehicle_paths(rule_data.read_rules())
    p = profiles.profile({"wheelSetGauge": [G1435], "energySupplySystem": [AC25]}, paths)
    assert await profiles.ensure(tt, DS, p) is True
    assert await profiles.ensure(tt, DS, p) is False  # the same train reuses the node

    filtered, nodes = await route(tt, a, f, p.iri)
    assert g in nodes and b not in nodes
    assert filtered == pytest.approx(2 * cost)  # 40 km against 20 km


async def test_a_1520_train_takes_the_short_way(tt):
    a, b, f = [await op(tt, u) for u in ("FXA", "FXB", "FXF")]
    paths = rule_data.vehicle_paths(rule_data.read_rules())
    p = profiles.profile({"wheelSetGauge": [G1435, ERA + "concepts/nominal-track-gauges/40"]}, paths)
    await profiles.ensure(tt, DS, p)
    _, nodes = await route(tt, a, f, p.iri)
    assert b in nodes


async def test_a_planned_section_routes_only_from_its_start_date(tt):
    """Issue #92: Charlie - Xray is valid from 2099-01-01. One build serves both dates: the
    window network of 2098-12-31 has no way to Xray, that of 2099-01-01 has, also for a train
    whose rules read the section's track."""
    a, x = await op(tt, "FXA"), await op(tt, "FXX")
    before = await build.network_for(tt, DS, "2098-12-31")
    after = await build.network_for(tt, DS, "2099-01-01")
    assert before and after and before != after
    assert (await route(tt, a, x, network=before))[0] == -1.0
    cost, nodes = await route(tt, a, x, network=after)
    assert cost > 0 and await op(tt, "FXC") in nodes
    p = profiles.profile(
        {"wheelSetGauge": [G1435], "energySupplySystem": [AC25]}, rule_data.vehicle_paths(rule_data.read_rules())
    )
    await profiles.ensure(tt, DS, p)
    assert (await route(tt, a, x, p.iri, network=after))[0] == cost
    assert (await route(tt, a, x, network=HYBRID))[0] == -1.0  # the build date's network


async def test_an_electric_train_is_not_routed_where_rinf_says_not_electrified(tt):
    # Bravo - Hotel states "not electrified" as RINF does: the contact line's type /40 and no
    # energy supply system. The build writes the energy rule's implied value there (#126).
    net, b, h = net_dataset(DS), await op(tt, "FXB"), await op(tt, "FXH")
    derived = await tt.select(
        net,
        f"SELECT ?cls WHERE {{ GRAPH <{rule_data.DERIVED_GRAPH}> {{ ?cls <{ERA}energySupplySystem> <{NONE}> }} }}",
    )
    assert {r["cls"] for r in derived} >= {FX + "cls-B-H", FX + "cls-U1-U2"}
    stated = await tt.select(net, f"SELECT * WHERE {{ <{FX}cls-B-H> <{ERA}energySupplySystem> <{NONE}> }}")
    assert stated  # also in the default graph, where the filter reads it

    paths = rule_data.vehicle_paths(rule_data.read_rules())
    trains = {
        "electric": {"wheelSetGauge": [G1435], "energySupplySystem": [AC25]},
        "diesel": {"wheelSetGauge": [G1435], "energySupplySystem": [NONE]},
        "bi-mode": {"wheelSetGauge": [G1435], "energySupplySystem": [AC25, NONE]},
    }
    reached = {}
    for name, values in trains.items():
        p = profiles.profile(values, paths)
        await profiles.ensure(tt, DS, p)
        _, nodes = await route(tt, b, h, p.iri)
        reached[name] = h in nodes
    assert reached == {"electric": False, "diesel": True, "bi-mode": True}
