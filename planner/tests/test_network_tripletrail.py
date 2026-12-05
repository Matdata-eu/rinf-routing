"""The hybrid network built on a real TripleTrail from the mini network in tests/fixtures/network.

Runs only when RR_TEST_TRIPLETRAIL_URL points at a TripleTrail 0.3.4 or later with three datasets
that accept writes with RR_TEST_TRIPLETRAIL_TOKEN (ADR 0013): RR_TEST_DATASET (default ``test``,
the environment, with a union default graph; the test replaces graphs 9001 to 9003 there),
``net-test`` (the routing network) and ``routing``:

    tripletrail serve --location /tmp/tt --dataset test --dataset net-test --dataset routing \
        --union-default-graph test --text-properties "*=http://data.europa.eu/949/opName" \
        --text-properties "*=http://data.europa.eu/949/uopid"
    RR_TEST_TRIPLETRAIL_URL=http://localhost:7878 RR_TEST_TRIPLETRAIL_TOKEN=... pytest planner/tests/test_network_tripletrail.py
"""

import os
from pathlib import Path

import pytest

from rinf_routing import datasets
from rinf_routing.config import Settings
from rinf_routing.network import build, curated, facilities, guard, places, rule_data, sync, tiers, validity
from rinf_routing.network.queries import HYBRID, PGR, net_dataset
from rinf_routing.tripletrail import TripleTrail

URL = os.environ.get("RR_TEST_TRIPLETRAIL_URL")
DS = os.environ.get("RR_TEST_DATASET", "test")
FIX = Path(__file__).parent / "fixtures" / "network"
EX = "http://example.org/mini/"
GRAPHS = {"9001": ["mini-micro.ttl"], "9002": ["mini-sol.ttl"], "9003": ["mini-sol2.ttl", "mini-future.ttl"]}

pytestmark = pytest.mark.skipif(not URL, reason="RR_TEST_TRIPLETRAIL_URL not set")


@pytest.fixture
async def tt():
    client = TripleTrail(
        Settings(tripletrail_url=URL, tripletrail_token=os.environ.get("RR_TEST_TRIPLETRAIL_TOKEN", ""))
    )
    await client.update(DS, "DROP SILENT GRAPH <http://data.europa.eu/949/graph/9004>")  # an older layout
    for gid, names in GRAPHS.items():
        ttl = "\n".join((FIX / name).read_text() for name in names)
        await client.put_graph(DS, f"http://data.europa.eu/949/graph/{gid}", ttl)
    yield client
    await client.aclose()


async def route(tt: TripleTrail, start: str, end: str) -> list[dict]:
    return await tt.select(
        net_dataset(DS),
        f"""PREFIX pgr: <{PGR}>
SELECT ?seq ?edge ?agg_cost WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_dijkstra ; pgr:network <{HYBRID}> ; pgr:directed true ;
     pgr:start_vid "{start}" ; pgr:end_vid "{end}" ;
     pgr:seq ?seq ; pgr:edge ?edge ; pgr:agg_cost ?agg_cost . }} }} ORDER BY ?seq""",
    )


async def edge_columns(tt: TripleTrail) -> list[dict]:
    q = await tt.select(net_dataset(DS), f"SELECT ?q WHERE {{ <{HYBRID}> <{PGR}edgeQuery> ?q }}")
    return await tt.select(net_dataset(DS), q[0]["q"])


async def test_build_links_tracks_and_routes_across_networks(tt):
    version = await sync.data_version(tt, "no-such-dataset", DS)  # no worker: hand-loaded version
    assert version.startswith("hand:")
    report = await build.build(tt, DS, version)
    assert report.micro_graphs == ["http://data.europa.eu/949/graph/9001"]
    assert report.gate["http://data.europa.eu/949/graph/9001"]["use_micro"]
    assert report.links["links"] == {"uopid": 1, "border": 1}
    assert report.tracks["derived"] == 1  # E5 takes T1 from E1
    assert report.network["vertices"] > 0 and report.network["edges"] > 0
    assert await build.built_version(tt, DS) == version

    # A (micro, Norway-like) to Z (sections of line, two links further).
    path = await route(tt, f"{EX}A#dep", f"{EX}Z")
    assert path, "no route across the two derived links"
    assert sum(1 for r in path if r.get("edge", "").startswith("urn:rr:link:test:")) == 2

    rows = await edge_columns(tt)
    by_level = {}
    for r in rows:
        by_level.setdefault(r["c_level"], []).append(r)
    assert set(by_level) == {"micro", "connector", "sol", "border"}
    into_e1 = [r for r in by_level["micro"] if r["id"].endswith("R51#ab")][0]
    assert into_e1["c_track"] == f"{EX}T1" and into_e1["c_speed"] == "160"
    assert into_e1["c_country"].endswith("/NOR") and into_e1["c_im"] == f"{EX}IM-NO"
    into_e5 = [r for r in by_level["micro"] if r["id"].endswith("R51#ba")][0]
    assert into_e5["c_track"] == f"{EX}T1"  # derived from the neighbour
    t21 = [r for r in by_level["sol"] if r["id"] == f"{EX}T21"][0]
    assert t21["c_speed"] == "120" and t21["c_country"].endswith("/SWE") and t21["c_im"] == f"{EX}IM-SE"

    # The points the route passes, micro topology included (rr:op), for the search's signature.
    from rinf_routing.engine.snapper import NetworkSnapper
    from rinf_routing.engine.tt_router import TripleTrailRouter
    from rinf_routing.journeys.search import signature
    from rinf_routing.models import PlaceRef, Train

    snapper = NetworkSnapper(tt)
    a, z = [await snapper.snap(DS, PlaceRef(iri=f"{EX}{x}")) for x in "AZ"]
    train = Train(id="t", label="t", vehicles=[], groups=[])
    found = await TripleTrailRouter(tt).routes(DS, a, z, [], train, tier=5, k=1, date=None)
    passed = signature(found[0])
    assert passed[0] == f"{EX}A" and passed[-1] == f"{EX}Z" and len(passed) == len(set(passed)) > 2


async def test_refresh_is_a_no_op_when_nothing_changed(tt):
    await build.build(tt, DS, await sync.data_version(tt, "no-such-dataset", DS))
    assert await sync.refresh(tt, "no-such-dataset", DS) is None


async def test_the_build_never_writes_the_environment_dataset(tt):
    before = await tt.select(DS, "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")
    await build.build(tt, DS, "hand:x")
    after = await tt.select(DS, "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")
    assert sorted(map(sorted, (r.items() for r in after))) == sorted(map(sorted, (r.items() for r in before)))
    # The network reads only net-test's default graph; the named graphs there are the rules
    # graphs pgr:rules reads by name: the rules (issue #44) and those of tiers 1, 3 and 4 (#19),
    # plus the derived facts, the curated facilities (#205) and the curated network data (#225).
    named = await tt.select(net_dataset(DS), "SELECT DISTINCT ?g WHERE { GRAPH ?g { ?s ?p ?o } }")
    expected = {rule_data.RULES_GRAPH, *tiers.derived_graphs("")}
    assert (
        expected
        <= {r["g"] for r in named}
        <= expected | {rule_data.DERIVED_GRAPH, facilities.FACILITIES_GRAPH, curated.CURATED_GRAPH}
    )


async def test_places_and_snapping_on_the_built_network(tt):
    await build.build(tt, DS, "hand:places")
    assert (await places.search(tt, DS, "sierra jun"))[0].iri == f"{EX}S"
    assert (await places.search(tt, DS, "se00001"))[0].iri == f"{EX}C"

    a = await places.snap_point(tt, DS, f"{EX}A")  # net point reference
    assert (a.method, a.depart, a.arrive) == ("point", [f"{EX}A#dep"], [f"{EX}A#arr"])
    assert a.entries == [f"{EX}E1#bwd", f"{EX}E1#fwd"]
    s = await places.snap_point(tt, DS, f"{EX}S")  # net area reference: E3 and E4, both ways
    assert s.method == "area" and len(s.entries) == 4
    c = await places.snap_point(tt, DS, f"{EX}C")  # sections of line
    assert (c.method, c.depart) == ("sol", [f"{EX}C"])
    near = await places.snap_position(tt, DS, 10.21, 59.001)  # a map click near C
    assert near.place.iri == f"{EX}C" and near.place.label == "Charlie Sud"


async def test_one_network_per_validity_window(tt):
    """Issues #91 and #92: every version is materialised with its dates; the build date's network,
    and the window network of any date, route only on the versions valid then."""
    report = await build.build(tt, DS, "hand:validity")
    assert report.validity["date"] == validity.today() and report.validity["windows"] >= 2

    today = await edge_columns(tt)  # rr:net-hybrid: the build date
    assert not [r for r in today if "2099" in r["id"] + r["source"] + r["target"]]
    assert [r for r in today if r["id"] == f"{EX}SolYZ"]
    assert await build.network_for(tt, DS, validity.today()) is not None

    later = await build.network_for(tt, DS, "2099-06-01")
    assert later and later != await build.network_for(tt, DS, "2098-12-31")
    q = await tt.select(net_dataset(DS), f"SELECT ?q WHERE {{ <{later}> <{PGR}edgeQuery> ?q }}")
    rows = await tt.select(net_dataset(DS), q[0]["q"])
    assert [r for r in rows if r["id"] == f"{EX}SolYZ2099"] and not [r for r in rows if r["id"] == f"{EX}SolYZ"]
    assert await build.network_for(tt, DS, "1900-01-01") is None

    zulu = await places.search(tt, DS, "zulu")  # place search: today
    assert [p.iri for p in zulu] == [f"{EX}Z"]
    near = await places.nearest(tt, DS, 10.6, 59.0)
    assert f"{EX}Z2099" not in [p.iri for p in near] and near[0].iri == f"{EX}Z"
    # On a date of the future version, the place search and a map click find that one (#93).
    assert [p.iri for p in await places.search(tt, DS, "zulu", day="2099-06-01")] == [f"{EX}Z2099"]
    near = await places.nearest(tt, DS, 10.6, 59.0, day="2099-06-01")
    assert f"{EX}Z" not in [p.iri for p in near] and f"{EX}Z2099" in [p.iri for p in near]
    used = await datasets.used(tt, DS, "no-such-dataset", [f"{EX}Z2099", f"{EX}A", "not an iri"])
    assert [d.graph for d in used] == ["http://data.europa.eu/949/graph/9001", "http://data.europa.eu/949/graph/9003"]
    assert used[0].label == "9001" and used[0].published is None


async def test_a_build_clearly_worse_than_the_last_is_rejected_and_changes_nothing(tt, tmp_path, monkeypatch):
    """#431: graph 9003 disappears from the data; the build is rejected before it writes the
    routing network, its links or tracks, and the watcher does not retry the same data."""
    sample = tmp_path / "sample.json"
    sample.write_text('{"pairs": [["NO00001", "FI00002"], ["NO00001", "SE00001"]]}')
    t = guard.Thresholds(max_drop_pct=5, max_share_drop=2, force=False, sample_path=str(sample))
    good = await build.build(tt, DS, "hand:good", thresholds=guard.Thresholds(sample_path=str(sample), force=True))
    assert good.guard["sample"]["share"] == 100.0 and not good.rejected
    links_before = await tt.select(
        "routing", f"SELECT (COUNT(*) AS ?n) WHERE {{ GRAPH <urn:rr:links:{DS}> {{ ?s ?p ?o }} }}"
    )

    await tt.update(DS, "DROP GRAPH <http://data.europa.eu/949/graph/9003>")
    worse = await build.build(tt, DS, "hand:worse", thresholds=t)
    assert "graph http://data.europa.eu/949/graph/9003 is gone" in worse.rejected
    assert any(r.startswith("sample pairs connected fell from 100 % to 50 %") for r in worse.rejected)
    assert await build.built_version(tt, DS) == "hand:good"  # the network in use stays
    assert await build.built_version(tt, DS, rejected=True) == "hand:worse"
    assert await route(tt, f"{EX}A#dep", f"{EX}Z"), "the old network still reaches Z"
    links_after = await tt.select(
        "routing", f"SELECT (COUNT(*) AS ?n) WHERE {{ GRAPH <urn:rr:links:{DS}> {{ ?s ?p ?o }} }}"
    )
    assert links_after == links_before
    # The watcher waits for new data instead of rebuilding the rejected version again.
    monkeypatch.delenv("RR_BUILD_FORCE")
    await build.build(tt, DS, await sync.data_version(tt, "no-such-dataset", DS), thresholds=t)
    assert await sync.refresh(tt, "no-such-dataset", DS) is None

    forced = await build.build(tt, DS, "hand:forced", thresholds=guard.Thresholds(sample_path=str(sample), force=True))
    assert forced.forced and not forced.rejected and await build.built_version(tt, DS) == "hand:forced"


async def test_a_build_with_a_small_change_is_accepted(tt, tmp_path):
    sample = tmp_path / "sample.json"
    sample.write_text('{"pairs": [["NO00001", "FI00002"]]}')
    t = guard.Thresholds(max_drop_pct=5, max_share_drop=2, force=False, sample_path=str(sample))
    await build.build(tt, DS, "hand:before", thresholds=guard.Thresholds(sample_path=str(sample), force=True))
    await tt.update(
        DS,
        """INSERT DATA { GRAPH <http://data.europa.eu/949/graph/9002> {
  <http://example.org/mini/C> <http://data.europa.eu/949/opName> "Charlie Sud (renamed)"@en } }""",
    )
    report = await build.build(tt, DS, "hand:after", thresholds=t)
    assert report.rejected == [] and not report.forced
    assert report.guard["sample"]["share"] == 100.0
    assert await build.built_version(tt, DS) == "hand:after"
