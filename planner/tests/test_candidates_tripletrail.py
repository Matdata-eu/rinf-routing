"""Handover candidates (issue #204) on Fixtureland and a real TripleTrail: Victor's grain
terminal is the transloading candidate between Uniform and Whiskey.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FIXTURELAND, FX, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.journeys.candidates import candidates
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
