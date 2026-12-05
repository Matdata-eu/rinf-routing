"""Route knowledge "between A and B" (issue #235, ADR 0016)."""

from test_search import FakeSnapper

from rinf_routing.engine import Route, RouteEdge
from rinf_routing.models import NetworkLevel
from rinf_routing.network import between, places

FX = "http://example.org/fx/"


def test_the_sections_query_looks_both_ways_and_skips_non_iris():
    q = between.sections_query([FX + "t1", FX + "t1", "not an iri", FX + "sol"])
    assert f"VALUES ?x {{ <{FX}t1> <{FX}sol> }}" in q
    assert "?x era:isPartOf ?s" in q and "?s era:hasPart ?x" in q and "?x a era:SectionOfLine" in q


def test_sections_come_in_route_order_once():
    rows = [
        {"x": "t2", "s": "sol-2"},
        {"x": "t1", "s": "sol-1"},
        {"x": "t1b", "s": "sol-1"},
        {"x": "sol-3", "s": "sol-3"},
    ]
    assert between.in_order(["t1", "t1b", "t2", "x", "sol-3"], rows) == ["sol-1", "sol-2", "sol-3"]


async def test_the_path_is_any_train_at_tier_5():
    calls = []

    class Router:
        async def routes(self, env, a, b, via, train, tier, k, date, avoid=None):
            calls.append((tier, k, train.vehicles, date))
            e = RouteEdge(edge_id=FX + "e1", element=FX + "t1", from_km=0, to_km=1, network_level=NetworkLevel.MICRO)
            return [Route(edges=[e], length_km=1.0, tier=5)]

    class TT:
        async def select(self, env, q, timeout=None):
            return [{"x": FX + "t1", "s": FX + "sol-AB"}]

    got = await between.sections_between(TT(), Router(), FakeSnapper(), "prod", FX + "A", FX + "B", "2026-12-05")
    assert got == [FX + "sol-AB"] and calls == [(5, 1, [], "2026-12-05")]

    class Off(FakeSnapper):
        async def snap(self, env, ref, day=None):
            raise places.NotSnappable("off")

    assert await between.sections_between(TT(), Router(), Off(), "prod", FX + "A", FX + "B") == []
