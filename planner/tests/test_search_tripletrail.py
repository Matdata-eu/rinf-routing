"""Tiered search (issue #25) end to end on Fixtureland and a real TripleTrail: the shortest way
from Alpha to Foxtrot runs over a 1520 mm section (blocked for a 1435 mm train) and stays as the
reference, the compatible detour via Golf ranks first.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FX, electric_1435, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.stopgap.reporter import StopgapReporter
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.journeys import search
from rinf_routing.models import JourneyRequest, Level, PlaceRef
from rinf_routing.network import rule_data


async def test_detour_first_and_the_blocked_shortest_as_reference(tt):  # noqa: F811
    req = JourneyRequest(
        origin=PlaceRef(iri=f"{FX}op-A"), destination=PlaceRef(iri=f"{FX}op-F"), trains=[electric_1435()]
    ).model_copy(update={"env": DS})
    rules = rule_data.read_rules()
    res = await search.search(req, NetworkSnapper(tt), TripleTrailRouter(tt, rules), StopgapReporter(tt, rules))
    best, ref = res.plans[0], next(p for p in res.plans if p.is_shortest)
    assert best.legs[0].places == [f"{FX}op-{x}" for x in "AGF"] and best.length_km == 40.0
    assert best.level is not Level.E and best.tier < 5
    assert ref.legs[0].places == [f"{FX}op-{x}" for x in "ABF"] and ref.length_km == 20.0
    assert ref.level is Level.E
    blocked = [s for s in ref.legs[0].segments if s.level is Level.E]
    assert [(s.from_place, s.to_place) for s in blocked] == [(f"{FX}op-B", f"{FX}op-F")]
    assert any(f.key == "wheelSetGauge" for f in blocked[0].findings)
    assert [p.rank for p in res.plans] == list(range(1, len(res.plans) + 1))
