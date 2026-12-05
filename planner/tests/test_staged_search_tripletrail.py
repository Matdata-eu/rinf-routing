"""The grain journey end to end (issue #203, ADR 0015) on Fixtureland and a real TripleTrail:
Uniform to Whiskey on the 1520 mm grain train to Victor, transloading at its grain terminal, and
on with the 1435 mm grain train.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FIXTURELAND, FX, pytestmark, tt  # noqa: F401
from test_staged_tripletrail import grain

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.stopgap.reporter import StopgapReporter
from rinf_routing.engine.stopgap.staged import StopgapStagedSearch
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.journeys import candidates, search
from rinf_routing.models import HandoverKind, JourneyOptions, JourneyRequest, Level, PlaceRef
from rinf_routing.network import facilities, rule_data


async def test_the_grain_journey_transloads_at_victor(tt):  # noqa: F811
    await facilities.load(tt, DS, path=FIXTURELAND.parent / "facilities.ttl")
    rules = rule_data.read_rules()
    snapper, router = NetworkSnapper(tt), TripleTrailRouter(tt, rules)

    async def places(env, origin, destination, line, req):
        return await candidates.candidates(tt, snapper, env, origin, destination, line, req.options, 200.0)

    req = JourneyRequest(
        env="prod",
        origin=PlaceRef(iri=f"{FX}op-U1"),
        destination=PlaceRef(iri=f"{FX}op-U3"),
        trains=[grain("1520", "loco-m62-1520", "hopper-1520"), grain("1435", "loco-diesel-1435", "hopper-1435")],
        options=JourneyOptions(allow_transloading=True),
    )
    staging = search.Staging(StopgapStagedSearch(tt, router), places)
    res = await search.search(
        req.model_copy(update={"env": DS}), snapper, router, StopgapReporter(tt, rules), staging=staging
    )
    best = res.plans[0]
    assert [lg.train for lg in best.legs] == ["1520", "1435"] and best.length_km == 80.0
    (h,) = best.handovers
    assert h.place.iri == f"{FX}op-U2" and h.kind is HandoverKind.TRANSLOADING and h.facility == f"{FX}facility-U2"
    singles = [p for p in res.plans if not p.handovers]
    assert singles and all(list(Level).index(p.level) > list(Level).index(best.level) for p in singles)
