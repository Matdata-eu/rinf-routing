"""Tiered search (journeys/search.py, ADR 0014): signatures, dedupe, ranking, places, endpoint."""

import pytest

from rinf_routing.engine import Route, RouteEdge, Snapped
from rinf_routing.engine.tt_router import edge_places, vertex_place
from rinf_routing.journeys import search
from rinf_routing.models import (
    Finding,
    JourneyOptions,
    JourneyRequest,
    Level,
    NetworkLevel,
    PlaceRef,
    RuleCategory,
    RuleResult,
    Train,
    Vehicle,
    VehicleGroup,
)

OP = "http://example.org/op-"
SOL = NetworkLevel.SECTION_OF_LINE


def edge(a: str, b: str, km0: float, km1: float, element: str | None = None, level=SOL) -> RouteEdge:
    return RouteEdge(
        edge_id=f"{a}-{b}",
        element=element or f"http://example.org/track-{a}-{b}",
        from_km=km0,
        to_km=km1,
        network_level=level,
        country="XX",
        places=[OP + a, OP + b],
    )


def route(*stops: str, km: float = 10.0, tier: int = 5) -> Route:
    edges = [edge(a, b, i * km, (i + 1) * km) for i, (a, b) in enumerate(zip(stops, stops[1:], strict=False))]
    return Route(edges=edges, length_km=len(edges) * km, tier=tier)


def gauge_fail(element: str) -> Finding:
    return Finding(
        rule="http://example.org/rule#gauge",
        key="wheelSetGauge",
        result=RuleResult.FAIL,
        category=RuleCategory.TECHNICAL,
        derogable=False,
        message="The track gauge is 1520 mm and the train runs on 1435 mm.",
        elements=[element],
    )


def test_vertices_name_their_operational_point():
    assert vertex_place(OP + "A#dep") == OP + "A"
    assert vertex_place(OP + "A#arr") == OP + "A"
    assert vertex_place(OP + "A") == OP + "A"  # sections of line
    assert vertex_place("http://example.org/ne-1#fwd") is None
    assert vertex_place("urn:rr:link:prod:3") is None
    # a micro edge entering an element with a point on it, from the point's departure vertex
    assert edge_places(OP + "A#dep", "http://example.org/ne-1#fwd", [OP + "A"]) == [OP + "A"]
    assert edge_places("http://example.org/ne-1#fwd", "http://example.org/ne-2#fwd", [OP + "B"]) == [OP + "B"]
    assert edge_places(OP + "A", OP + "B") == [OP + "A", OP + "B"]


def test_signature_collapses_runs_inside_one_point():
    r = route("A", "B", "C")
    r.edges.insert(1, edge("B", "B", 10, 10.2))  # a move inside Bravo
    assert search.signature(r) == (OP + "A", OP + "B", OP + "C")


def test_same_points_keep_the_stricter_tier_then_the_shorter():
    found = {
        1: [route("A", "B", km=10.1, tier=1)],
        2: [route("A", "B", km=10.0, tier=2), route("A", "G", "B", tier=2)],
        3: [route("A", "B", km=10.0, tier=3)],
        4: [],
        5: [route("A", "B", km=10.0, tier=5), route("A", "G", "B", tier=5)],
    }
    out = search.distinct(found)
    # #276: tier 1's route stays although tier 2 to 5 pass the same points 100 m shorter
    assert [(c.signature[-2], c.tier, c.route.length_km, c.is_shortest) for c in out] == [
        (OP + "A", 1, 10.1, True),
        (OP + "G", 2, 20.0, False),
    ]


def test_no_route_in_tier_5_means_no_shortest():
    assert search.distinct({t: [] for t in range(1, 6)}) == []


def test_accepted_level_from_the_options():
    assert search.accepted_level(JourneyOptions(accept_missing_data=False)) is Level.A
    assert search.accepted_level(JourneyOptions()) is Level.B
    assert search.accepted_level(JourneyOptions(accept_operational=True)) is Level.C
    assert search.accepted_level(JourneyOptions(accept_exceptional_transport=True)) is Level.D


def test_segments_name_their_points_and_the_leg_its_stops():
    r = route("A", "B", "C", "D")
    found = {r.edges[1].element: {r.edges[1].element: [gauge_fail(r.edges[1].element)]}}
    p = search._plan(search.Candidate(r, search.signature(r), 2), found, "t")
    segs = p.legs[0].segments
    assert [(s.from_place, s.to_place, s.level) for s in segs] == [
        (OP + "A", OP + "B", Level.A),
        (OP + "B", OP + "C", Level.E),
        (OP + "C", OP + "D", Level.A),
    ]
    assert p.legs[0].places == [OP + x for x in "ABCD"] and p.level is Level.E


def test_merged_segment_still_lists_every_point_on_the_leg():
    r = route("A", "G", "F")
    p = search._plan(search.Candidate(r, search.signature(r), 1), {}, "t")
    assert len(p.legs[0].segments) == 1
    assert (p.legs[0].segments[0].from_place, p.legs[0].segments[0].to_place) == (OP + "A", OP + "F")
    assert p.legs[0].places == [OP + "A", OP + "G", OP + "F"]


def test_segments_carry_the_names_the_router_read():
    r = route("A", "G", "F")
    for e in r.edges:
        e.infrastructure_manager = "http://example.org/im"
    r.labels = {OP + "A": "Alpha", OP + "F": "Foxtrot", "http://example.org/im": "Fixtureland Infrastructure"}
    seg = search._plan(search.Candidate(r, search.signature(r), 1), {}, "t").legs[0].segments[0]
    assert (seg.from_place, seg.from_place_label, seg.to_place_label) == (OP + "A", "Alpha", "Foxtrot")
    assert seg.infrastructure_manager_label == "Fixtureland Infrastructure"
    bare = search._plan(search.Candidate(route("A", "B"), (), 1), {}, "t").legs[0].segments[0]
    assert bare.from_place_label is None and bare.infrastructure_manager_label is None


def test_legs_list_their_stops_with_km_and_the_sections_between():
    """#385: a driver can change at any point the leg passes, so the plan gives each with its km
    and the sections of line run over since the previous one."""
    from rinf_routing.journeys import report

    r = route("A", "G", "F")
    p = search._plan(search.Candidate(r, search.signature(r), 1), {}, "t")
    leg = p.legs[0]
    assert [(s.place, s.km) for s in leg.stops] == [(OP + "A", 0.0), (OP + "G", 10.0), (OP + "F", 20.0)]
    sol = {f"http://example.org/track-{a}-{b}": ([f"urn:sol:{a}{b}"], [f"L{a}{b}"]) for a, b in ("AG", "GF")}
    report.fill_sections([leg], sol)
    assert [s.sections for s in leg.stops] == [[], ["urn:sol:AG"], ["urn:sol:GF"]]
    assert leg.segments[0].sections == ["urn:sol:AG", "urn:sol:GF"]  # one merged segment
    assert "_elements" not in leg.model_dump_json()


def test_segments_and_legs_carry_the_uopids_the_router_read():
    """rinf-routebook#55: an OP's IRI holds its UOPID in few countries, so the plan gives it."""
    r = route("A", "G", "F")
    r.uopids = {OP + "A": "NO99725", OP + "F": "NOBRG"}
    leg = search._plan(search.Candidate(r, search.signature(r), 1), {}, "t").legs[0]
    seg = leg.segments[0]
    assert (seg.from_place_uopid, seg.to_place_uopid) == ("NO99725", "NOBRG")
    assert leg.place_uopids == ["NO99725", None, "NOBRG"]


def _plan(level: Level, km: float, tier: int, shortest=False):
    r = route("A", "B", km=km, tier=tier)
    p = search._plan(search.Candidate(r, search.signature(r), tier, shortest), {}, "t")
    return p.model_copy(update={"level": level, "id": f"{level}{km}{tier}"})


def test_rank_by_level_then_length_then_tier_and_keep_the_shortest():
    plans = [
        _plan(Level.E, 10, 5, shortest=True),
        _plan(Level.B, 30, 2),
        _plan(Level.A, 50, 1),
        _plan(Level.B, 20, 2),
        _plan(Level.B, 20, 1),
    ]
    out = search.rank(plans, max_plans=3)
    assert [(p.level, p.length_km, p.tier, p.rank) for p in out] == [
        (Level.A, 50, 1, 1),
        (Level.B, 20, 1, 2),
        (Level.E, 10, 5, 3),  # the shortest replaces the last
    ]


class FakeSnapper:
    def __init__(self):
        self.days = []

    async def snap(self, env, ref, day=None):
        self.days.append(day)
        op = ref.iri
        return Snapped(ref=ref, vertices=[op], label=op, depart=[op], arrive=[op], network_level=SOL, place_iri=op)


class FakeRouter:
    """Alpha to Foxtrot: 20 km via Bravo blocked for the train, 40 km via Golf open."""

    def __init__(self):
        self.calls = []

    async def routes(self, env, origin, destination, via, train, tier, k, date, avoid=None):
        self.calls.append((tier, k))
        if tier == 5:
            return [route("A", "B", "F", tier=5), route("A", "G", "F", km=20, tier=5)]
        return [route("A", "G", "F", km=20, tier=tier)]


class FakeReporter:
    async def report(self, env, r, train):
        bad = next((e.element for e in r.edges if e.element.endswith("track-B-F")), None)
        return {bad: {bad: [gauge_fail(bad)]}} if bad else {}

    async def sections(self, env, elements):
        # each track is on its own section of line, on national line "L" + its two letters
        return {e: ([e.replace("track", "sol")], ["L" + e.rsplit("track-", 1)[-1]]) for e in elements if "track-" in e}


def request(**options) -> JourneyRequest:
    loco = Vehicle(id="v", label="V")
    return JourneyRequest(
        origin=PlaceRef(iri=OP + "A"),
        destination=PlaceRef(iri=OP + "F"),
        trains=[Train(id="t", label="T", vehicles=[loco], groups=[VehicleGroup(vehicle="v")])],
        options=JourneyOptions(**options),
    )


async def test_search_finds_the_detour_and_keeps_the_blocked_shortest():
    router = FakeRouter()
    res = await search.search(request(), FakeSnapper(), router, FakeReporter())
    assert sorted(router.calls) == [(t, 3) for t in range(1, 6)]
    assert [(p.level, p.is_shortest, p.tier, p.length_km) for p in res.plans] == [
        (Level.A, False, 1, 40.0),
        (Level.E, True, 5, 20.0),
    ]
    assert res.plans[1].legs[0].segments[1].findings[0].key == "wheelSetGauge"
    assert not res.diagnosis_available
    assert {"snap", "route", "report", "total", "tier_1", "tier_5"} <= set(res.timings_ms)


async def test_diagnosis_when_no_plan_reaches_the_accepted_level():
    class Blocked(FakeRouter):
        async def routes(self, *a, **kw):
            return [route("A", "B", "F", tier=5)] if a[5] == 5 else []

    res = await search.search(request(), FakeSnapper(), Blocked(), FakeReporter())
    assert [p.level for p in res.plans] == [Level.E] and res.diagnosis_available


async def test_the_response_states_the_date_and_the_places_snap_on_it(monkeypatch):
    monkeypatch.setattr(search.validity, "today", lambda: "2026-12-05")
    snapper = FakeSnapper()
    res = await search.search(request(), snapper, FakeRouter(), FakeReporter())
    assert res.date == "2026-12-05" and snapper.days == [None, None]
    req = request()
    req.date = "2027-01-02"
    snapper = FakeSnapper()
    res = await search.search(req, snapper, FakeRouter(), FakeReporter())
    assert res.date == "2027-01-02" and snapper.days == ["2027-01-02"] * 2


def test_place_endpoints_answer_422_for_a_bad_date():
    from fastapi.testclient import TestClient

    from rinf_routing import main

    with TestClient(main.app) as c:
        for url in ("/api/places?q=x&date=2026-02-30", "/api/places/nearest?lon=4&lat=51&date=tomorrow"):
            assert c.get(url).status_code == 422, url


def test_endpoint_answers_404_for_a_place_off_the_network(monkeypatch):
    from fastapi.testclient import TestClient

    from rinf_routing import main
    from rinf_routing.network import places

    class Off:
        async def snap(self, env, ref, day=None):
            raise places.NotSnappable(f"{ref.iri} is not on the routing network")

    monkeypatch.setattr(main, "_engine", lambda: (Off(), FakeRouter(), FakeReporter()))
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=request().model_dump(mode="json"))
    assert r.status_code == 404 and "not on the routing network" in r.json()["detail"]


@pytest.mark.parametrize("bad", [{"trains": []}, {"env": "test"}])
def test_endpoint_rejects_an_invalid_request(bad):
    from fastapi.testclient import TestClient

    from rinf_routing import main

    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=request().model_dump(mode="json") | bad)
    assert r.status_code == 422


def test_connector_edge_ids_are_not_iris():
    """A route edge without a track names its edge id; a connector's id has two '#' and must
    not reach the Reporter's query (PROD: Oslo S to Bergen failed on it)."""
    from rinf_routing.network.queries import is_iri

    assert not is_iri("https://data.banenor.no/op#dep#https://data.banenor.no/ne_1#fwd")
    assert is_iri("https://data.banenor.no/ne_1") and is_iri("http://example.org/v#fwd")


def test_endpoint_answers_422_for_a_date_before_the_first_network(monkeypatch):
    from fastapi.testclient import TestClient

    from rinf_routing import main
    from rinf_routing.engine.tt_router import DateOutOfRange

    class Early(FakeRouter):
        async def routes(self, *a, **kw):
            raise DateOutOfRange("no network for 1990-01-01 in prod: before its first validity window")

    monkeypatch.setattr(main, "_engine", lambda: (FakeSnapper(), Early(), FakeReporter()))
    body = request().model_dump(mode="json") | {"date": "1990-01-01"}
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=body)
    assert r.status_code == 422 and "before its first validity window" in r.json()["detail"]


def test_endpoint_answers_422_for_a_train_value_a_rule_cannot_take(monkeypatch):
    """A deceleration of 0 m/s² (rule brakingDeceleration) is the request's fault, not a 500."""
    from fastapi.testclient import TestClient

    from rinf_routing import main
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    class Strict(FakeReporter):
        async def report(self, env, r, train):
            raise TrainValueError("brakingDeceleration: the deceleration must be a number above 0")

    monkeypatch.setattr(main, "_engine", lambda: (FakeSnapper(), FakeRouter(), Strict()))
    with TestClient(main.app) as c:
        r = c.post("/api/journeys", json=request().model_dump(mode="json"))
    assert r.status_code == 422 and "deceleration" in r.json()["detail"]


def test_avoid_constraint_leaves_out_points_and_tracks():
    from rinf_routing.engine import Avoid
    from rinf_routing.engine.tt_router import avoid_constraint, route_query

    assert avoid_constraint(Avoid()) is None
    c = avoid_constraint(Avoid(places=(OP + "B", 'x" || true'), tracks=("http://example.org/t1",)))
    assert c == (
        '!CONTAINS(COALESCE(?c_at, ""), " http://example.org/op-B ") && '
        '!(COALESCE(STR(?c_track), "") IN ("http://example.org/t1"))'
    )  # a value that is not an IRI is dropped, never written into the expression
    assert 'pgr:constraint "!CONTAINS' in route_query("a", "b", 3, constraint=c)


def test_edges_name_the_points_they_pass_between_spaces():
    from rinf_routing.network.materialise import Edge, at_literal

    e = Edge(
        id="r", source=OP + "A#dep", target="http://example.org/ne-1#fwd", cost=1, reverse_cost=None, level="connector"
    )
    assert at_literal(e) == f" {OP}A "
    micro = Edge(
        id="m", source="x#fwd", target="y#fwd", cost=1, reverse_cost=None, level="micro", ops=(OP + "B", OP + "C")
    )
    assert at_literal(micro) == f" {OP}B {OP}C "
    assert at_literal(Edge(id="n", source="x#fwd", target="y#fwd", cost=1, reverse_cost=None, level="micro")) is None


async def test_avoid_resolves_points_and_other_iris_to_tracks():
    from rinf_routing.network import places

    class S(FakeSnapper):
        async def snap(self, env, ref, day=None):
            if "line" in (ref.iri or ""):
                raise places.NotSnappable("not a point")
            return await super().snap(env, ref)

        async def tracks_of(self, env, iri):
            return [iri, iri + "/t1"]

    line = "http://example.org/line-1"
    a = await search.resolve_avoid(S(), "prod", [PlaceRef(iri=OP + "G"), PlaceRef(iri=line)])
    assert a.places == (OP + "G",) and a.tracks == (line, line + "/t1") and a.labels == (OP + "G", line)
    assert not await search.resolve_avoid(S(), "prod", [])


async def test_a_plan_worse_than_the_free_best_says_what_via_and_avoid_cost():
    class Detour(FakeRouter):
        async def routes(self, env, origin, destination, via, train, tier, k, date, avoid=None):
            if via:
                return [route("A", "B", "C", "F", km=20, tier=tier)]
            return await super().routes(env, origin, destination, via, train, tier, k, date, avoid)

    req = request().model_copy(update={"via": [PlaceRef(iri=OP + "C")]})
    res = await search.search(req, FakeSnapper(), Detour(), FakeReporter())
    p = res.plans[0]
    assert p.constraint_cost and p.constraint_cost.level is Level.A and p.constraint_cost.length_km == 40.0
    assert "without_via_avoid" in res.timings_ms


async def test_segments_carry_their_sections_of_line_and_national_lines():
    """#211, ADR 0015: the driver cover of 0.4.0 reads them from the plan."""
    res = await search.search(request(), FakeSnapper(), FakeRouter(), FakeReporter())
    shortest = res.plans[1]  # A-B-F: a clean segment, then the gauge fail on B-F
    segs = shortest.legs[0].segments
    assert [s.sections for s in segs] == [["http://example.org/sol-A-B"], ["http://example.org/sol-B-F"]]
    assert [s.line_ids for s in segs] == [["LA-B"], ["LB-F"]]


class LegReporter(FakeReporter):
    """The gauge fails only the broad train."""

    def __init__(self):
        self.trains = []

    async def report(self, env, r, train):
        self.trains.append(train.id)
        e = r.edges[-1].element
        return {e: {e: [gauge_fail(e)]}} if train.id == "broad" else {}


async def test_a_staged_plan_reports_each_leg_with_its_own_train():
    """#211, ADR 0015: one plan, each leg with its train, the level the worst leg's."""
    from rinf_routing.models import Handover, HandoverKind, Place

    loco = Vehicle(id="v", label="V")
    narrow = Train(id="narrow", label="N", vehicles=[loco], groups=[VehicleGroup(vehicle="v")])
    broad = Train(id="broad", label="B", vehicles=[loco], groups=[VehicleGroup(vehicle="v")])
    handover = Handover(
        place=Place(iri=OP + "B", label="B"),
        kind=HandoverKind.TRANSLOADING,
        after_leg=0,
        from_train="narrow",
        to_train="broad",
        cost_km=300,
    )
    reporter = LegReporter()
    p = await search.staged_plan(
        "prod", [(route("A", "B"), narrow), (route("B", "F", km=30), broad)], [handover], 2, reporter
    )
    assert sorted(reporter.trains) == ["broad", "narrow"]
    assert [(lg.train, lg.level) for lg in p.legs] == [("narrow", Level.A), ("broad", Level.E)]
    assert p.level is Level.E and p.length_km == 40.0 and p.tier == 2
    assert p.handovers == [handover] and p.legs[1].places == [OP + "B", OP + "F"]
    assert p.legs[1].segments[0].sections == ["http://example.org/sol-B-F"]
    assert [c.model_dump() for c in p.finding_counts] == [{"level": "A", "count": 1}, {"level": "E", "count": 1}]
    # the same legs with other trains are another plan
    other = await search.staged_plan(
        "prod", [(route("A", "B"), broad), (route("B", "F", km=30), narrow)], [handover], 2, LegReporter()
    )
    assert other.id != p.id


async def test_trains_past_the_cap_are_reported_along_the_main_trains_routes():
    """#260: only the first max_full trains route on their own; the rest are checked along the
    main train's candidate routes, and the response names them."""
    loco = Vehicle(id="v", label="V")
    req = request()
    req.trains = [
        Train(id=f"t{i}", label=f"T{i}", vehicles=[loco], groups=[VehicleGroup(vehicle="v")]) for i in range(4)
    ]
    router = FakeRouter()
    res = await search.search(req, FakeSnapper(), router, FakeReporter(), max_full=2)
    assert len(router.calls) == 2 * 5  # two trains, five tiers each
    assert res.trains_not_searched == ["t2", "t3"]
    assert {lg.train for p in res.plans for lg in p.legs} <= {"t0", "t1", "t2", "t3"}
    everyone = await search.search(req, FakeSnapper(), FakeRouter(), FakeReporter(), max_full=4)
    assert everyone.trains_not_searched == []
    # a checked train gets the same candidate routes, so the same plans as a train searched in full
    checked = await search.search(req, FakeSnapper(), FakeRouter(), FakeReporter(), max_full=1)
    assert checked.trains_not_searched == ["t1", "t2", "t3"]
    assert {(p.level, p.length_km) for p in checked.plans} == {(p.level, p.length_km) for p in everyone.plans}


def test_a_request_takes_at_most_eight_trains():
    """#260: the contract caps a request at MAX_TRAINS trains; validation refuses more (a 422)."""
    from pydantic import ValidationError

    from rinf_routing.models import MAX_TRAINS

    loco = Vehicle(id="v", label="V")
    trains = [Train(id=f"t{i}", label=f"T{i}", vehicles=[loco], groups=[VehicleGroup(vehicle="v")]) for i in range(9)]
    base = request().model_dump()
    assert MAX_TRAINS == 8
    JourneyRequest.model_validate({**base, "trains": [t.model_dump() for t in trains[:8]]})
    with pytest.raises(ValidationError):
        JourneyRequest.model_validate({**base, "trains": [t.model_dump() for t in trains]})
