"""Handover candidates (issue #204, ADR 0015)."""

from rinf_routing.engine import Snapped
from rinf_routing.journeys import candidates as cd
from rinf_routing.models import HandoverKind, JourneyOptions, PlaceRef

T, L, C = HandoverKind.TRANSLOADING, HandoverKind.TRACTION_CHANGE, HandoverKind.CHANGE_OF_TRAINS
OP = "http://example.org/op-"


def test_kinds_from_the_facility_and_the_point_type():
    assert cd.kinds_of("10", set(), True) == {C, L}  # a station
    assert cd.kinds_of("10", set(), False) == {C}  # handover_at_stations off: only a change of trains
    assert cd.kinds_of("90", set(), True) == {L}  # a border point
    assert cd.kinds_of("40", set(), True) == {L}  # a freight terminal
    assert cd.kinds_of("80", set(), True) == set()  # a junction
    assert cd.kinds_of("100", set(), True) == {L} and cd.kinds_of("110", set(), True) == {L}  # yard, technical change
    assert cd.kinds_of("", {T, L}, False) == {T, L}  # a facility, whatever its type
    assert cd.FACILITY_KINDS[cd.RR + "Transloading"] == {T, L}


def test_the_route_line_is_simplified_and_measured_in_km():
    line = cd.line_of({"type": "MultiLineString", "coordinates": [[[0, 0], [0.5, 0.001]], [[0.5, 0.001], [1, 0]]]})
    assert line[0] == (0.0, 0.0) and len(line) == 4
    assert cd.simplify(line) == [(0.0, 0.0), (1.0, 0.0)]  # 0.001° off the straight line: dropped
    assert cd.simplify([(0, 0), (0.5, 0.2), (1, 0)]) == [(0, 0), (0.5, 0.2), (1, 0)]
    d = cd.distance_km(0.5, 1.0, [(0.0, 0.0), (1.0, 0.0)])
    assert 110 < d < 111  # one degree of latitude
    assert cd.distance_km(2.0, 0.0, [(0.0, 0.0), (1.0, 0.0)]) == cd.distance_km(1.0, 0.0, [(0.0, 0.0)]) * 1
    assert cd.line_of(None) == []


def test_selection_keeps_the_corridor_and_ranks_frontier_facilities_borders_first():
    line = [(0.0, 0.0), (2.0, 0.0)]
    found = {
        "s-near": cd.Candidate("s-near", "10", 1.0, 0.1, {C, L}),
        "s-far": cd.Candidate("s-far", "10", 1.0, 3.0, {C, L}),  # about 330 km off the route
        "border": cd.Candidate("border", "90", 1.5, 0.5, {L}),
        "fac": cd.Candidate("fac", "", 0.5, 1.0, {T, L}, facility="urn:f"),
        "cut": cd.Candidate("cut", "90", 1.9, 0.0, {L}, frontier=True),
        "junction": cd.Candidate("junction", "80", 1.0, 0.0, set()),
        "origin": cd.Candidate("origin", "10", 0.0, 0.0, {C}),
    }
    chosen = cd.select(found, line, 200.0, exclude={"origin"})
    assert [c.iri for c in chosen] == ["cut", "fac", "border", "s-near"]
    assert [c.iri for c in cd.select(found, line, 200.0, exclude=set(), cap=2)] == ["cut", "fac"]
    assert "s-far" in [c.iri for c in cd.select(found, [], 200.0, exclude=set())]  # no route line, no corridor


def test_the_ops_query_names_the_types_the_box_and_the_extra_points():
    q = cd.ops_query((1.0, 2.0, 3.0, 4.0), [OP + "F", "not an iri"])
    assert "op-types/90>" in q and "op-types/40>" in q and "op-types/10>" in q
    assert "?x0 >= 1.0 && ?x0 <= 3.0 && ?y0 >= 2.0 && ?y0 <= 4.0" in q
    assert "op-types/100>" in q and "op-types/110>" in q
    assert "era:primaryLocation/era:netReference/geo:hasGeometry" in q  # #239 review: RINF's usual position
    assert "SAMPLE(STR(?type))" in q and "SAMPLE(?w" not in q
    assert f"VALUES ?op {{ <{OP}F> }}" in q and "not an iri" not in q
    assert "VALUES" not in cd.ops_query(None, [])


async def test_candidates_are_snapped_and_skip_what_does_not_snap():
    from test_search import FakeSnapper

    from rinf_routing.network import places

    class Snapper(FakeSnapper):
        async def snap(self, env, ref, day=None):
            if ref.iri.endswith("X"):
                raise places.NotSnappable("off the network")
            return await super().snap(env, ref, day)

    class TT:
        async def select(self, ds, q, timeout=None):
            if "rr:Facility" in q:
                assert ds == "net-prod"
                return [{"f": "urn:f:v", "op": OP + "V", "kind": cd.RR + "Transloading"}]
            return [
                {"op": OP + "V", "x": "1", "y": "0.1"},
                {"op": OP + "B", "t": "http://data.europa.eu/949/concepts/op-types/90", "x": "1.5", "y": "0"},
                {"op": OP + "X", "t": "http://data.europa.eu/949/concepts/op-types/10", "x": "1", "y": "0"},
                {"op": OP + "A", "t": "http://data.europa.eu/949/concepts/op-types/10", "x": "0", "y": "0"},
            ]

    def snapped(x):
        return Snapped(ref=PlaceRef(iri=OP + x), vertices=[OP + x], label=x, place_iri=OP + x)

    route = {"type": "LineString", "coordinates": [[0, 0], [2, 0]]}
    got = await cd.candidates(
        TT(), Snapper(), "prod", snapped("A"), snapped("F"), route, JourneyOptions(), 200.0, frontier=[OP + "B"]
    )
    assert [(h.place.place_iri, sorted(h.kinds), h.facility) for h in got] == [
        (OP + "B", [L], None),
        (OP + "V", sorted([T, L]), "urn:f:v"),
    ]


async def test_the_users_own_facilities_count_as_facilities():
    from test_search import FakeSnapper

    from rinf_routing.models import Facility, FacilityKind

    seen = []

    class TT:
        async def select(self, ds, q, timeout=None):
            if "rr:Facility" in q:
                return []
            seen.append(q)
            return [{"op": OP + "Y", "x": "1", "y": "0"}]

    def snapped(x):
        return Snapped(ref=PlaceRef(iri=OP + x), vertices=[OP + x], label=x, place_iri=OP + x)

    mine = Facility(label="My siding", place=PlaceRef(iri=OP + "Y"), kinds=[FacilityKind.TRANSLOADING])
    nowhere = Facility(label="Somewhere", kinds=[FacilityKind.TRACTION_CHANGE])  # no point: left out
    got = await cd.candidates(
        TT(), FakeSnapper(), "prod", snapped("A"), snapped("F"), None, JourneyOptions(), 200.0, user=[mine, nowhere]
    )
    assert [(h.place.place_iri, sorted(h.kinds), h.facility) for h in got] == [(OP + "Y", sorted([T, L]), "My siding")]
    assert f"<{OP}Y>" in seen[0]
