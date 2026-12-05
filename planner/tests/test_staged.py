"""Staged search (issue #202, ADR 0015) on synthetic cost matrices."""

from rinf_routing.engine import HandoverPlace, Snapped
from rinf_routing.engine.stopgap import staged
from rinf_routing.models import GroupKind, HandoverKind, JourneyOptions, PlaceRef, Train, Vehicle, VehicleGroup

T, L, C = HandoverKind.TRANSLOADING, HandoverKind.TRACTION_CHANGE, HandoverKind.CHANGE_OF_TRAINS
COSTS = {L: 50.0, T: 300.0, C: 20.0}


def train(id: str, loco: str, load: str | None = None, count: int = 20) -> Train:
    vs = [Vehicle(id=loco, label=loco)] + ([Vehicle(id=load, label=load)] if load else [])
    groups = [VehicleGroup(vehicle=loco, kind=GroupKind.TRACTION)]
    if load:
        groups.append(VehicleGroup(vehicle=load, count=count))
    return Train(id=id, label=id, vehicles=vs, groups=groups)


def place(iri: str, *kinds: HandoverKind, facility: str | None = None) -> HandoverPlace:
    s = Snapped(ref=PlaceRef(iri=iri), vertices=[iri], label=iri, depart=[iri], arrive=[iri], place_iri=iri)
    return HandoverPlace(place=s, kinds=frozenset(kinds), facility=facility)


BROAD = train("broad", "m62", "hopper-1520")
STD = train("std", "class66", "hopper-1435")
STD_LOCO = train("std-loco", "class66", "hopper-1520")  # the same load behind other traction


def test_handover_kinds_follow_the_groups():
    assert staged.classify(BROAD, STD) is T
    assert staged.classify(BROAD, STD_LOCO) is L
    assert staged.classify(BROAD, train("x", "m62", "hopper-1520", count=10)) is T  # another load
    assert staged.classify(train("a", "ice"), train("b", "tgv")) is C
    assert staged.classify(BROAD, BROAD) is None


def test_options_allow_the_kinds():
    assert not staged.allowed(T, JourneyOptions())
    assert staged.allowed(T, JourneyOptions(allow_transloading=True))
    assert staged.allowed(L, JourneyOptions(allow_traction_change=True))
    assert staged.allowed(C, JourneyOptions()) and not staged.allowed(C, JourneyOptions(max_handovers=0))


def grain(**options):
    """1520 mm from O to the transloading points V (Victor) and Y; 1435 mm on to D."""
    matrices = {
        "broad": {("O", "V"): 100.0, ("O", "Y"): 120.0, ("V", "Y"): 20.0, ("Y", "V"): 20.0},
        "std": {("V", "D"): 200.0, ("Y", "D"): 150.0, ("V", "Y"): 20.0, ("Y", "V"): 20.0, ("O", "D"): 900.0},
    }
    places = {"V": place("V", T, facility="urn:facility:victor"), "Y": place("Y", T)}
    opts = JourneyOptions(allow_transloading=True, **options)
    return staged.layered_search(matrices, "O", "D", [BROAD, STD], places, opts, COSTS)


def test_the_cheapest_transloading_point_comes_first():
    seqs = grain()
    assert [(s.cost_km, [h.place for h in s.handovers]) for s in seqs] == [(570.0, ["Y"]), (600.0, ["V"])]
    best = seqs[0]
    assert [(leg.train, leg.origin, leg.destination, leg.km) for leg in best.legs] == [
        ("broad", "O", "Y", 120.0),
        ("std", "Y", "D", 150.0),
    ]
    h = best.handovers[0]
    assert (h.kind, h.from_train, h.to_train, h.cost_km, h.after_leg) == (T, "broad", "std", 300.0, 0)
    assert seqs[1].handovers[0].facility == "urn:facility:victor"


def test_no_sequence_without_a_handover_or_beyond_max_plans():
    assert grain(max_plans=1)[0].cost_km == 570.0 and len(grain(max_plans=1)) == 1
    assert all(s.handovers for s in grain())  # O → D on std alone is the tiered search's job
    assert grain(max_handovers=0) == []
    assert staged.layered_search({}, "O", "D", [BROAD, STD], {}, JourneyOptions(), COSTS) == []  # not allowed


def test_a_place_must_allow_the_kind():
    matrices = {"broad": {("O", "V"): 100.0}, "std-loco": {("V", "D"): 100.0}}
    opts = JourneyOptions(allow_traction_change=True)
    only_transloading = {"V": place("V", T)}
    assert staged.layered_search(matrices, "O", "D", [BROAD, STD_LOCO], only_transloading, opts, COSTS) == []
    both = {"V": place("V", T, L)}
    (s,) = staged.layered_search(matrices, "O", "D", [BROAD, STD_LOCO], both, opts, COSTS)
    assert s.cost_km == 250.0 and s.handovers[0].kind is L


def test_two_handovers_when_allowed():
    """Passenger trains a (O to P), b (P to Q), c (Q to D): two changes."""
    a, b, c = train("a", "x"), train("b", "y"), train("c", "z")
    matrices = {"a": {("O", "P"): 10.0}, "b": {("P", "Q"): 10.0}, "c": {("Q", "D"): 10.0}}
    places = {"P": place("P", C), "Q": place("Q", C)}
    (s,) = staged.layered_search(matrices, "O", "D", [a, b, c], places, JourneyOptions(), COSTS)
    assert s.cost_km == 70.0 and [h.place for h in s.handovers] == ["P", "Q"]
    assert [h.after_leg for h in s.handovers] == [0, 1]
    assert staged.layered_search(matrices, "O", "D", [a, b, c], places, JourneyOptions(max_handovers=1), COSTS) == []


def test_lengths_take_the_shortest_vertex_pair_in_km():
    rows = [
        {"s": "A#dep", "t": "B#arr", "c": "12000"},
        {"s": "A", "t": "B#arr", "c": "9000"},
        {"s": "A#dep", "t": "A#arr", "c": "0"},
    ]
    depart = {"A#dep": "A", "A": "A"}
    arrive = {"B#arr": "B", "A#arr": "A"}
    assert staged.lengths(rows, depart, arrive) == {("A", "B"): 9.0}


def test_the_matrix_query_lists_each_vertex_once():
    q = staged.matrix_query("urn:net", ["a", "b", "a"], ["c"], "pgr:vehicle <urn:v> ; ")
    assert 'pgr:start_vid "a", "b" ; pgr:end_vid "c" ; pgr:vehicle <urn:v> ;' in q
    assert "pgr:pgr_dijkstraCostMatrix" in q and "pgr:agg_cost ?c" in q


async def test_the_stopgap_makes_one_matrix_call_per_train(monkeypatch):
    from rinf_routing.network import build

    calls = []

    class FakeTT:
        async def select(self, ds, q, timeout=None):
            calls.append(q)
            if "urn:profile:broad" in q:
                return [{"s": "O", "t": "V", "c": "100000"}]
            return [{"s": "V", "t": "D", "c": "200000"}]

    class Router:
        async def vehicle(self, env, t, tier):
            return f"urn:profile:{t.id}"

    async def network_for(tt, env, day):
        return "urn:net"

    monkeypatch.setattr(build, "network_for", network_for)
    search = staged.StopgapStagedSearch(FakeTT(), Router())
    o, d, v = place("O").place, place("D").place, place("V", T)
    seqs = await search.sequences("prod", o, d, [BROAD, STD], [v], 2, JourneyOptions(allow_transloading=True), None)
    assert len(calls) == 2 and all("pgr:rules <" in q for q in calls)
    assert [(s.cost_km, s.handovers[0].place) for s in seqs] == [(600.0, "V")]
    assert await search.sequences("prod", o, d, [BROAD], [v], 2, JourneyOptions(), None) == []
