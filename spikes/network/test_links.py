"""Link inference rules on hand-made points (no TripleTrail needed): pytest spikes/network"""

from links import DeadEnd, Op, coords, haversine, infer


def op(iri, graph, uopid, type_="10", lon=None, lat=None, micro=False):
    return Op(iri, graph, uopid, type_, lon, lat, micro)


def test_coords_accepts_signs_and_crs_prefix():
    assert coords("POINT (+10.5 -59.25)") == [(10.5, -59.25)]
    assert coords("<http://www.opengis.net/def/crs/OGC/1.3/CRS84> LINESTRING (1 2, 3 4)") == [(1, 2), (3, 4)]


def test_same_uopid_links_two_graphs_and_uses_hybrid_vertices():
    a = op("a", "g1", "EU1", "90", 10.0, 59.0, micro=True)
    b = op("b", "g2", "EU1", "90", 10.5, 59.0)
    links, unmatched = infer([a, b], [], 300)
    assert [lk.method for lk in links] == ["uopid"]
    assert links[0].arcs["hybrid"] == [("a#arr", "b"), ("b", "a#dep")]
    assert links[0].arcs["sol"] == [("a", "b"), ("b", "a")]
    assert unmatched == []


def test_same_uopid_in_one_graph_is_not_a_link():
    links, _ = infer([op("a", "g1", "EU1"), op("b", "g1", "EU1")], [], 300)
    assert links == []


def test_border_points_within_threshold_link_once():
    x = op("x", "g2", "SE2", "90", 10.4, 59.0)
    y = op("y", "g3", "FI1", "90", 10.4021, 59.0)  # about 120 m east
    far = op("w", "g4", "DE1", "90", 10.41, 59.0)  # about 570 m
    links, unmatched = infer([x, y, far], [], 300)
    assert [(lk.method, lk.a.iri, lk.b.iri) for lk in links] == [("border", "x", "y")]
    assert 100 < links[0].distance_m < 140
    assert [u.iri for u in unmatched] == ["w"]


def test_non_border_points_are_not_linked_by_distance():
    links, _ = infer([op("x", "g2", "SE2", "10", 10.4, 59.0), op("y", "g3", "FI1", "10", 10.4, 59.0)], [], 300)
    assert links == []


def test_dead_end_links_to_nearest_point_of_another_graph():
    de = DeadEnd("E3", "g1", at_origin=False, lon=10.03, lat=59.0)
    c = op("c", "g2", "SE1", "10", 10.0302, 59.0)
    links, _ = infer([c], [de], 300)
    assert [lk.method for lk in links] == ["dead-end"]
    assert links[0].arcs["hybrid"] == [("E3#fwd", "c"), ("c", "E3#bwd")]
    assert "sol" not in links[0].arcs


def test_dead_end_skips_points_already_linked():
    a = op("a", "g1", "EU1", "90", 10.03, 59.0, micro=True)
    b = op("b", "g2", "EU1", "90", 10.0301, 59.0)
    de = DeadEnd("E3", "g1", at_origin=False, lon=10.03, lat=59.0)
    links, _ = infer([a, b], [de], 300)
    assert [lk.method for lk in links] == ["uopid"]


def test_haversine_one_degree_latitude():
    assert abs(haversine(0, 0, 0, 1) - 111_195) < 10
