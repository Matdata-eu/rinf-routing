"""Router pieces that need no TripleTrail: tier rules graphs, the route query, path parsing,
geometries (issue #19)."""

import pytest
from rdflib import RDF, Graph, URIRef
from rdflib.plugins.sparql import prepareQuery

from rinf_routing.engine.tt_router import geometry, paths, route_query
from rinf_routing.network import materialise, rule_data, tiers
from rinf_routing.network.tracks import TrackAssignment

RULES = """
PREFIX compat: <http://w3id.org/tripletrail/compat#>
PREFIX sh: <http://www.w3.org/ns/shacl#>
PREFIX rr: <http://w3id.org/rinf-routing/ns#>
PREFIX r: <http://example.org/r#>
r:gauge a compat:Rule ; rr:key "gauge" ; compat:vehiclePath r:g ; compat:edgePath r:g ;
    compat:constraint sh:hasValue ; rr:category rr:Technical ; rr:derogable false .
r:gauging a compat:Rule ; rr:key "gauging" ; compat:vehiclePath r:p ; compat:edgePath r:p ;
    compat:constraint sh:hasValue ; rr:category rr:Technical ; rr:derogable true .
r:length a compat:Rule ; rr:key "length" ; compat:vehiclePath r:l ; compat:edgePath r:l ;
    compat:constraint sh:maxInclusive ; rr:category rr:Operational ; rr:derogable false .
r:load a compat:Rule ; rr:key "load" ; compat:edgePath r:cap ; compat:constraint sh:hasValue ;
    rr:category rr:Technical ; rr:derogable true ; compat:field r:loadCat .
r:loadCat a compat:Rule ; compat:vehiclePath r:cat ; compat:edgePath r:cat ; compat:constraint sh:hasValue .
r:C2 r:axle 20 .
"""
R = "http://example.org/r#"
COMPAT = "http://w3id.org/tripletrail/compat#"


def rules_in(tier: int) -> set[str]:
    g = Graph().parse(data=tiers.rules(RULES, tier), format="turtle")
    return {str(s)[len(R) :] for s in g.subjects(RDF.type, URIRef(COMPAT + "Rule"))}


def test_each_tier_keeps_the_rules_it_should():
    assert tiers.graph(2) == rule_data.RULES_GRAPH and tiers.graph(5) is None
    assert tiers.rules(RULES, 5) is None
    assert rules_in(2) == {"gauge", "gauging", "length", "load", "loadCat"}
    assert rules_in(3) == {"gauge", "gauging", "load", "loadCat"}  # operational rules dropped
    assert rules_in(4) == {"gauge"}  # derogable rules dropped, with their sub-rules
    assert "r:C2" in tiers.rules(RULES, 4) or f"<{R}C2>" in tiers.rules(RULES, 4)  # ranks stay


def test_tier_1_fails_missing_values_on_rules_and_record_fields():
    g = Graph().parse(data=tiers.rules(RULES, 1), format="turtle")
    fail = {str(s)[len(R) :] for s in g.subjects(URIRef(COMPAT + "whenMissing"), URIRef(COMPAT + "Fail"))}
    assert fail == {"gauge", "gauging", "length", "load", "loadCat"}
    assert set(tiers.derived_graphs(RULES)) == {tiers.graph(1), tiers.graph(3), tiers.graph(4)}


def test_capped_select_by_is_left_out_so_the_filter_stays_permissive():
    """rinf-atlas#176: a compat:selectBy capped at the track's speed (rr:capPath) is the
    evaluator's; TripleTrail compares every record instead."""
    ttl = (
        RULES
        + """
r:capped a compat:Rule ; rr:key "capped" ; compat:edgePath r:lc ; compat:constraint sh:hasValue ;
    rr:category rr:Technical ; rr:derogable false ;
    compat:field [ compat:vehiclePath r:axle ; compat:edgePath r:cat ; compat:constraint sh:minInclusive ] ;
    compat:selectBy [ rr:key "maxSpeed" ; compat:vehiclePath r:v ; compat:edgePath r:speed ;
        compat:constraint sh:minInclusive ; rr:capPath r:lineSpeed ] .
"""
    )
    for tier in (1, 2, 3, 4):
        g = Graph().parse(data=tiers.rules(ttl, tier), format="turtle")
        assert (URIRef(R + "capped"), URIRef(COMPAT + "field"), None) in g, tier
        assert (URIRef(R + "capped"), URIRef(COMPAT + "selectBy"), None) not in g, tier
        assert (None, URIRef(COMPAT + "edgePath"), URIRef(R + "speed")) not in g, tier


def test_alternatives_get_one_rule_over_their_paths_in_every_tier():
    """#110: ETCS or class B (rr:anyOf) is one hasValue rule over both paths for TripleTrail."""
    ttl = (
        RULES
        + """
r:etcs a compat:Rule ; rr:key "etcs" ; compat:vehiclePath r:lv ; compat:edgePath ( r:etcs r:level ) ;
    compat:constraint sh:hasValue ; rr:category rr:Technical ; rr:derogable false ; rr:anyOf "protection" .
r:classB a compat:Rule ; rr:key "classB" ; compat:vehiclePath r:b ; compat:edgePath r:b ;
    compat:constraint sh:hasValue ; rr:category rr:Technical ; rr:derogable false ; rr:anyOf "protection" .
"""
    )
    group = URIRef(tiers.RULE + "anyOf-protection")
    for tier in (1, 2, 3, 4):
        g = Graph().parse(data=tiers.rules(ttl, tier), format="turtle")
        assert (group, RDF.type, URIRef(COMPAT + "Rule")) in g, tier
    g = Graph().parse(data=tiers.tripletrail_rules(ttl), format="turtle")
    assert str(g.value(group, URIRef(COMPAT + "vehiclePath"))) == tiers.group_predicate("protection")
    q = f"""SELECT ?a ?b WHERE {{ <{group}> <{COMPAT}edgePath>/<http://www.w3.org/ns/shacl#alternativePath> ?l .
        ?l rdf:first ?a ; rdf:rest/rdf:first ?b }}"""
    ((a, b),) = list(g.query(q))
    assert {str(b), str(g.value(a, RDF.first))} == {R + "b", R + "etcs"}
    bad = ttl.replace(
        "r:b ; compat:edgePath r:b ;\n    compat:constraint sh:hasValue",
        "r:b ; compat:edgePath r:b ;\n    compat:constraint sh:in",
    )
    with pytest.raises(ValueError):
        tiers.rules(bad, 2)


def test_the_route_query_filters_only_with_a_vehicle():
    q = route_query("urn:a#dep", 'urn:b"x', 3, "urn:rr:profile:1", tiers.graph(2))
    prepareQuery(q)
    assert "pgr:K 3" in q and 'pgr:focus "c_track"' in q and '"urn:b\\"x"' in q
    assert "pgr:vehicle" not in route_query("a", "b", 1)


def test_paths_are_grouped_and_ordered_without_the_closing_row():
    rows = [
        {"path": "2", "seq": "1", "edge": "e3", "node": "a"},
        {"path": "1", "seq": "2", "edge": "e2", "node": "x"},
        {"path": "1", "seq": "1", "edge": "e1", "node": "a"},
        {"path": "1", "seq": "3", "edge": "-1", "node": "b"},
    ]
    assert [[s["edge"] for s in p] for p in paths(rows)] == [["e1", "e2"], ["e3"]]


def test_route_geometry_joins_touching_parts():
    assert geometry(["LINESTRING(0 0, 1 0)", None, "LINESTRING(1 0, 2 0)"]) == {
        "type": "LineString",
        "coordinates": [[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]],
    }
    assert geometry(["LINESTRING(0 0, 1 0)", "LINESTRING(5 5, 6 6)"])["type"] == "MultiLineString"
    assert geometry([None]) is None


def test_edge_geometries_follow_the_direction_of_travel():
    geoms = {"e:1": "LINESTRING (0 0, 1 0, 2 0)", "s:1": "LINESTRING (0 1, 1 1)"}
    ops = {"op:a": (5.0, 5.0), "op:b": (6.0, 6.0)}
    rows = [
        {"id": "r#ab", "source": "x#fwd", "target": "e:1#fwd", "cost": "1", "c_level": "micro", "element": "e:1"},
        {"id": "r#ba", "source": "y#fwd", "target": "e:1#bwd", "cost": "1", "c_level": "micro", "element": "e:1"},
        {
            "id": "o#reverse#e:1",
            "source": "e:1#fwd",
            "target": "e:1#bwd",
            "cost": "1",
            "c_level": "micro",
            "element": "e:1",
        },
        {"id": "t:1", "source": "op:a", "target": "op:b", "cost": "1", "c_level": "sol", "part": "s:1"},
        {"id": "t:2", "source": "op:a", "target": "op:b", "cost": "1", "c_level": "sol", "part": "s:2"},
        {"id": "c", "source": "o#dep", "target": "e:1#fwd", "cost": "0", "c_level": "connector"},
    ]
    edges = materialise.edges_from_rows(rows, TrackAssignment(), {}, geoms, ops)
    assert [e.geom for e in edges] == [
        "LINESTRING(0.0 0.0, 1.0 0.0, 2.0 0.0)",
        "LINESTRING(2.0 0.0, 1.0 0.0, 0.0 0.0)",
        None,
        "LINESTRING(0.0 1.0, 1.0 1.0)",
        "LINESTRING(5.0 5.0, 6.0 6.0)",  # no geometry: a straight line between the points
        None,
    ]
    assert "wktLiteral" in materialise.edge_turtle(edges[0])


def test_micro_edges_carry_the_points_on_their_element():
    rows = [
        {"id": "r#ab", "source": "x#fwd", "target": "e:1#fwd", "cost": "1", "c_level": "micro", "element": "e:1"},
        {
            "id": "o#reverse#e:1",
            "source": "e:1#fwd",
            "target": "e:1#bwd",
            "cost": "1",
            "c_level": "micro",
            "element": "e:1",
        },
        {"id": "t:1", "source": "op:a", "target": "op:b", "cost": "1", "c_level": "sol"},
    ]
    edges = materialise.edges_from_rows(rows, TrackAssignment(), {}, element_ops={"e:1": ["op:x"]})
    assert [e.ops for e in edges] == [("op:x",), (), ()]
    assert "rr:op <op:x>" in materialise.edge_turtle(edges[0])


def test_names_of_places_and_ims_are_read_once_and_kept():
    import asyncio

    from rinf_routing.engine.tt_router import TripleTrailRouter

    class FakeTT:
        def __init__(self):
            self.queries = []

        async def select(self, dataset, query, timeout=None):
            self.queries.append((dataset, query))
            return [{"x": "http://example.org/op-A", "l": "Alpha"}, {"x": "http://example.org/im", "l": "IM"}]

    tt = FakeTT()
    router = TripleTrailRouter(tt)
    iris = {"http://example.org/op-A", "http://example.org/im", "http://example.org/op-B", "not an iri"}
    got = asyncio.run(router.names("prod", iris))
    assert got == {"http://example.org/op-A": "Alpha", "http://example.org/im": "IM"}
    assert tt.queries[0][0] == "prod" and "opName" in tt.queries[0][1] and "not an iri" not in tt.queries[0][1]
    asyncio.run(router.names("prod", iris))
    assert len(tt.queries) == 1  # op-B has no name: remembered as such


def test_names_are_left_out_when_triplestore_fails():
    import asyncio

    from rinf_routing.engine.tt_router import TripleTrailRouter

    class DownTT:
        async def select(self, *a, **k):
            raise RuntimeError("down")

    assert asyncio.run(TripleTrailRouter(DownTT()).names("prod", {"http://example.org/op-A"})) == {}
