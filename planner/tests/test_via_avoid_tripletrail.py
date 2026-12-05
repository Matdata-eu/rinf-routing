"""Via and avoid places (#155) on Fixtureland and a real TripleTrail. Alpha to Foxtrot: 20 km via
Bravo (its last section is 1520 mm, blocked for a 1435 mm train) or 40 km via Golf; Hotel
hangs off Bravo without contact line.

Runs only when RR_TEST_TRIPLETRAIL_URL is set, with the datasets of test_network_tripletrail.py.
"""

from test_router_tripletrail import DS, FX, electric_1435, pytestmark, tt  # noqa: F401

from rinf_routing.engine.snapper import NetworkSnapper
from rinf_routing.engine.stopgap.diagnoser import StopgapDiagnoser
from rinf_routing.engine.stopgap.reporter import StopgapReporter
from rinf_routing.engine.tt_router import TripleTrailRouter
from rinf_routing.journeys import search
from rinf_routing.models import DiagnosisKind, JourneyRequest, Level, PlaceRef
from rinf_routing.network import rule_data


def op(x: str) -> str:
    return f"{FX}op-{x}"


def request(via=(), avoid=()) -> JourneyRequest:
    return JourneyRequest(
        origin=PlaceRef(iri=op("A")),
        destination=PlaceRef(iri=op("F")),
        via=[PlaceRef(iri=v) for v in via],
        avoid=[PlaceRef(iri=a) for a in avoid],
        trains=[electric_1435()],
    ).model_copy(update={"env": DS})


def engine(tt):  # noqa: F811
    rules = rule_data.read_rules()
    router = TripleTrailRouter(tt, rules)
    reporter = StopgapReporter(tt, rules)
    return NetworkSnapper(tt), router, reporter


async def test_avoiding_golf_leaves_only_the_blocked_way_and_says_what_it_costs(tt):  # noqa: F811
    res = await search.search(request(avoid=[op("G")]), *engine(tt))
    assert res.plans and all(op("G") not in p.legs[0].places for p in res.plans)
    best = res.plans[0]
    assert best.legs[0].places == [op(x) for x in "ABF"] and best.level is Level.E
    assert best.constraint_cost and best.constraint_cost.length_km == 40.0
    assert "avoiding" in best.constraint_cost.message


async def test_avoiding_a_track_by_its_iri(tt):  # noqa: F811
    res = await search.search(request(avoid=[f"{FX}track-A-G"]), *engine(tt))
    assert all(op("G") not in p.legs[0].places for p in res.plans)


async def test_a_via_point_is_passed_in_every_plan(tt):  # noqa: F811
    res = await search.search(request(via=[op("B")]), *engine(tt))
    assert res.plans and all(p.legs[0].places[:2] == [op("A"), op("B")] for p in res.plans)
    assert all(p.legs[0].places[-1] == op("F") for p in res.plans)
    assert res.plans[0].length_km == 60.0  # back from Bravo round by Golf
    assert res.plans[0].constraint_cost is not None  # 40 km via Golf without the via point
    plain = await search.search(request(), *engine(tt))
    assert plain.plans[0].constraint_cost is None


async def test_diagnose_names_the_avoided_place_and_the_via_point(tt):  # noqa: F811
    snapper, router, reporter = engine(tt)
    diagnoser = StopgapDiagnoser(tt, router, reporter)
    d = await search.diagnose(request(avoid=[op("G")]), snapper, diagnoser)
    assert d.kind is DiagnosisKind.CUT_BY_AVOID and "Golf" in d.message
    # Hotel is reached over a section without contact line: not for the electric train
    d = await search.diagnose(request(via=[op("H")]), snapper, diagnoser)
    assert d.kind is DiagnosisKind.CUT_BY_VIA and d.leg == 0 and "Hotel" in d.message
