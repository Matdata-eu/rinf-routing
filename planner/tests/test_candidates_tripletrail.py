"""Handover candidates (issue #204) on Fixtureland and a real TripleTrail: Victor's grain
terminal is the transloading candidate between Uniform and Whiskey.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FIXTURELAND, FX, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.journeys.candidates import candidates, load_points
from rinf_routing.models import HandoverKind, JourneyOptions, PlaceRef
from rinf_routing.network import facilities, rule_data


async def test_victor_is_the_transloading_candidate(tt):  # noqa: F811
    await facilities.load(tt, DS, path=FIXTURELAND.parent / "facilities.ttl")
    snapper = NetworkSnapper(tt)
    u1, u3 = [await snapper.snap(DS, PlaceRef(iri=f"{FX}op-{x}")) for x in ("U1", "U3")]
    from test_staged_tripletrail import grain

    train = grain("1520", "loco-m62-1520", "hopper-1520")
    (route, *_) = await TripleTrailRouter(tt, rule_data.read_rules()).routes(DS, u1, u3, [], train, 5, 1, None)
    got = await candidates(tt, snapper, DS, u1, u3, route.geometry, JourneyOptions(), 200.0)
    by_iri = {h.place.place_iri: h for h in got}
    assert by_iri[f"{FX}op-U2"].kinds == {HandoverKind.TRANSLOADING, HandoverKind.TRACTION_CHANGE}
    assert by_iri[f"{FX}op-U2"].facility == f"{FX}facility-U2"
    far = await candidates(tt, snapper, DS, u1, u3, route.geometry, JourneyOptions(), 0.001)
    assert f"{FX}op-K" not in {h.place.place_iri for h in far}  # Kilo's yard is off this corridor


NR = """@prefix era: <http://data.europa.eu/949/> . @prefix geo: <http://www.opengis.net/ont/geosparql#> .
<http://example.org/nr/op> a era:OperationalPoint ; era:opType <http://data.europa.eu/949/concepts/op-types/90> ;
    era:netReference <http://example.org/nr/ref> .
<http://example.org/nr/ref> geo:hasGeometry <http://example.org/nr/geom> .
<http://example.org/nr/geom> geo:asWKT "POINT(7.25 50.5)"^^geo:wktLiteral ."""


async def test_a_point_positioned_only_through_its_net_reference(tt):  # noqa: F811
    """#239 review: most RINF points carry their position on the net reference only."""
    graph = "http://example.org/nr/graph"
    await tt.put_graph(DS, graph, NR)
    try:
        found = await load_points(tt, DS, (7.0, 50.0, 7.5, 51.0), {}, [], True)
        c = found["http://example.org/nr/op"]
        assert (c.lon, c.lat, c.type) == (7.25, 50.5, "90") and c.kinds == {HandoverKind.TRACTION_CHANGE}
        assert "http://example.org/nr/op" not in await load_points(tt, DS, (0.0, 0.0, 1.0, 1.0), {}, [], True)
    finally:
        await tt.update(DS, f"DROP SILENT GRAPH <{graph}>")
