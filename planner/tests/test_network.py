"""Network build pieces that need no TripleTrail: queries, links, tracks, data versions, refresh."""

import json

import httpx
import pytest
from rdflib.plugins.sparql import prepareQuery

from rinf_routing.config import Settings
from rinf_routing.network import build, gate, materialise, sync
from rinf_routing.network.links import DeadEnd, Link, Op, coords, haversine, infer, position
from rinf_routing.network.queries import HYBRID, NET_EDGE_QUERY, query, source_edge_query
from rinf_routing.network.tracks import TrackAssignment, assign, turtle
from rinf_routing.tripletrail import TripleTrail, TripleTrailError

# --- queries ------------------------------------------------------------------------------


COLUMNS = ("?id", "?source", "?target", "?cost", "?reverse_cost", "?c_track", "?c_country", "?c_im", "?c_level")


def test_source_edge_query_is_valid_sparql_with_every_column():
    q = source_edge_query(["http://data.europa.eu/949/graph/0076"])
    assert "{{" not in q
    prepareQuery(q)
    head = q.split("WHERE", 1)[0]
    for col in (*COLUMNS, "?element"):
        assert col in head
    for level in ('"micro"', '"connector"', '"sol"'):
        assert level in q


def test_source_edge_query_without_micro_graphs_still_parses():
    prepareQuery(source_edge_query([]))


def test_the_network_edge_query_reads_only_the_default_graph():
    prepareQuery(NET_EDGE_QUERY)
    assert "GRAPH" not in NET_EDGE_QUERY
    for col in COLUMNS:
        assert col in NET_EDGE_QUERY.split("WHERE", 1)[0]


@pytest.mark.parametrize("name", ["track-behind-element", "neighbours", "track-attributes"])
def test_helper_queries_parse(name):
    prepareQuery(query(name, micro_graphs="<http://data.europa.eu/949/graph/0076>"))


# --- links --------------------------------------------------------------------------------


def op(iri, graph, uopid, type_="10", lon=None, lat=None, micro=False):
    return Op(iri, graph, uopid, type_, lon, lat, micro)


def test_a_point_is_placed_by_its_own_geometry_else_its_net_references():
    # RINF mostly gives a point's position on its net reference (#170); never a line or a collection.
    pt = "POINT (+4.421242 51.21686)"
    assert position({"wkt": "POINT (1 2)", "wkt1": pt}) == (1.0, 2.0)
    assert position({"wkt1": pt}) == (4.421242, 51.21686)
    assert position(
        {"wkt1": "LINESTRING (1 2, 3 4)", "wkt2": f"<http://www.opengis.net/def/crs/OGC/1.3/CRS84> {pt}"}
    ) == (
        4.421242,
        51.21686,
    )
    assert position({"wkt2": "GEOMETRYCOLLECTION (POINT (1 2))"}) is None
    assert position({}) is None


def test_coords_accepts_signs_and_crs_prefix():
    assert coords("POINT (+10.5 -59.25)") == [(10.5, -59.25)]
    assert coords("<http://www.opengis.net/def/crs/OGC/1.3/CRS84> LINESTRING (1 2, 3 4)") == [(1, 2), (3, 4)]


def test_same_uopid_links_two_graphs_through_micro_departure_and_arrival():
    a = op("a", "g1", "EU1", "90", 10.0, 59.0, micro=True)
    b = op("b", "g2", "EU1", "90", 10.5, 59.0)
    links, unmatched = infer([a, b], [], 300)
    assert [lk.method for lk in links] == ["uopid"]
    assert links[0].arcs == [("a#arr", "b"), ("b", "a#dep")]
    assert unmatched == []


def test_same_uopid_in_one_graph_is_not_a_link():
    assert infer([op("a", "g1", "EU1"), op("b", "g1", "EU1")], [], 300)[0] == []


def test_border_points_within_threshold_link_once():
    x = op("x", "g2", "SE2", "90", 10.4, 59.0)
    y = op("y", "g3", "FI1", "90", 10.4021, 59.0)  # about 120 m east
    far = op("w", "g4", "DE1", "90", 10.41, 59.0)  # about 570 m
    links, unmatched = infer([x, y, far], [], 300)
    assert [(lk.method, lk.a.iri, lk.b.iri) for lk in links] == [("border", "x", "y")]
    assert 100 < links[0].distance_m < 140
    assert [u.iri for u in unmatched] == ["w"]


def test_a_border_point_links_to_the_nearest_point_of_another_graph_of_any_type():
    """#269: Switzerland types none of its points at the French border as border points."""
    fr = op("fr", "g1", "EU00138", "90", 7.5663, 47.5792)
    ch = op("ch", "g2", "CH00052", "80", 7.5671, 47.5810)  # about 210 m
    far = op("far", "g2", "CH00010", "10", 7.5896, 47.5474)
    twin = op("ch", "g3", "CH00052", "80", 7.5671, 47.5810)  # the same point in a second Swiss graph
    links, unmatched = infer([fr, ch, twin, far], [], 300)
    # the uopid rule pairs the Swiss point with itself, which leaves it a valid target
    assert [(lk.method, lk.a.iri, lk.b.iri) for lk in links][-1] == ("border-op", "fr", "ch")
    assert links[-1].arcs == [("fr", "ch"), ("ch", "fr")]
    assert unmatched == []


def test_dead_end_links_to_nearest_point_of_another_graph():
    de = DeadEnd("E3", "g1", at_origin=False, lon=10.03, lat=59.0)
    links, _ = infer([op("c", "g2", "SE1", "10", 10.0302, 59.0)], [de], 300)
    assert [lk.method for lk in links] == ["dead-end"]
    assert links[0].arcs == [("E3#fwd", "c"), ("c", "E3#bwd")]


def test_haversine_one_degree_latitude():
    assert abs(haversine(0, 0, 0, 1) - 111_195) < 10


# --- tracks (ADR 0012) --------------------------------------------------------------------


def test_track_assignment_cases():
    a = assign(
        [("e1", "t1"), ("e2", "t1"), ("e2", "t2"), ("gap", None), ("lost", None), ("fork", None), ("e3", "t3")],
        [("gap", "e1"), ("fork", "e1"), ("fork", "e3"), ("e1", "gap")],
    )
    assert a.tracks == {"e1": {"t1"}, "e2": {"t1", "t2"}, "e3": {"t3"}}
    assert a.derived == {"gap": "t1"}
    assert a.missing == {"lost", "fork"}
    assert a.stats() == {"elements": 6, "one_track": 2, "several_tracks": 1, "derived": 1, "missing": 2}
    ttl = turtle(a)
    assert "<gap> rr:track <t1> ; rr:trackDerived true ." in ttl
    assert "<e2> rr:track <t1>, <t2> ." in ttl


# --- data version and refresh ---------------------------------------------------------------


def test_version_ignores_order_and_is_empty_without_records():
    assert sync.version_of([]) == sync.EMPTY
    assert sync.version_of([("g1", "a"), ("g2", "b")]) == sync.version_of([("g2", "b"), ("g1", "a")])
    assert sync.version_of([("g1", "a")]) != sync.version_of([("g1", "b")])


def fake_tripletrail(state: dict) -> TripleTrail:
    """Answers the few queries refresh() asks; counts the graphs build() writes."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "PUT":
            state.setdefault("puts", []).append((path.split("/")[1], request.url.params["graph"]))
            return httpx.Response(204)
        if request.method == "POST" and "graph" in request.url.params:
            state.setdefault("posts", []).append((path.split("/")[1], request.url.params["graph"]))
            return httpx.Response(204)
        form = dict(httpx.QueryParams(request.content.decode()))
        if "update" in form:
            state.setdefault("updates", []).append((path.split("/")[1], form["update"]))
            return httpx.Response(204)
        q = form["query"]
        rows: list[dict] = []
        if path.startswith("/atlas/"):
            if state.get("atlas_status", 200) != 200:
                return httpx.Response(state["atlas_status"], text="atlas says no")
            rows = [{"graph": {"value": g}, "fp": {"value": f}} for g, f in state.get("loaded", [])]
        elif "COUNT(*) AS ?n" in q:
            rows = [{"g": {"value": g}, "n": {"value": str(n)}} for g, n in state.get("graphs", [])]
        elif "rr:dataVersion" in q:
            schema = state.get("schema", build.SCHEMA_VERSION)
            built = state.get("built")
            rows = (
                [{"v": {"value": built}} | ({"s": {"value": str(schema)}} if schema is not None else {})]
                if built
                else []
            )
        elif "pgr:networkInfo" in q:
            rows = [{"vertices": {"value": "21"}, "edges": {"value": "40"}, "build_time": {"value": "0.01"}}]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_refresh_builds_when_the_data_changed_and_not_otherwise():
    state = {"loaded": [("http://data.europa.eu/949/graph/0082", "fp1")]}
    tt = fake_tripletrail(state)
    report = await sync.refresh(tt, "atlas", "prod")
    assert report is not None and report.data_version == sync.version_of(state["loaded"])
    assert report.network["vertices"] == 21
    # Never a write to prod: derived graphs go to routing, the network to net-prod's default graph.
    assert set(state["puts"]) == {
        ("routing", "urn:rr:links:prod"),
        ("routing", "urn:rr:element-tracks:prod"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/rules"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/derived"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/facilities"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/curated"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/rules/tier-1"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/rules/tier-3"),
        ("net-prod", "http://w3id.org/rinf-routing/graph/rules/tier-4"),
        ("net-prod", "urn:rr:build"),
        ("routing", "urn:rr:network:prod"),
    }
    assert state["puts"][-1] == ("routing", "urn:rr:network:prod")
    # The rule data is added to the build graph per query, not held whole (#136).
    assert state["posts"] and set(state["posts"]) == {("net-prod", "urn:rr:build")}
    assert state["updates"] == [("net-prod", "MOVE <urn:rr:build> TO DEFAULT")]

    state["built"] = report.data_version
    assert await sync.refresh(tt, "atlas", "prod") is None

    state["loaded"] = [("http://data.europa.eu/949/graph/0082", "fp2")]
    assert await sync.refresh(tt, "atlas", "prod") is not None


async def test_a_network_built_by_other_build_code_is_rebuilt_on_the_same_data():
    # A deploy that changes what the build writes bumps SCHEMA_VERSION (#171).
    state = {"loaded": [("http://data.europa.eu/949/graph/0082", "fp1")]}
    tt = fake_tripletrail(state)
    state["built"] = sync.version_of(state["loaded"])
    assert await sync.refresh(tt, "atlas", "prod") is None
    for old in (build.SCHEMA_VERSION - 1, None):  # older code, or code before the version existed
        state["schema"] = old
        assert await build.built_version(tt, "prod") != state["built"]
        report = await sync.refresh(tt, "atlas", "prod")
        assert report is not None and report.schema_version == build.SCHEMA_VERSION


def test_the_report_keeps_the_build_time_and_the_network_its_edge_query():
    report = build.BuildReport(env="prod", data_version="sha256:x", started_at="2026-12-04T20:00:00+00:00", seconds=1.5)
    ttl = build.report_turtle(report)
    assert f"rr:schemaVersion {build.SCHEMA_VERSION} ;" in ttl
    assert json.loads(json.loads(ttl.split("rr:buildReport ", 1)[1].rsplit(" .", 1)[0]))["seconds"] == 1.5
    net = build.network_turtle(report)
    assert f"<{HYBRID}> a pgr:Network" in net and "rr:Edge" in net


def test_edges_take_the_tracks_of_the_element_they_enter():
    a = TrackAssignment(tracks={"e:1": {"t:1", "t:2"}}, derived={"e:2": "t:1"}, missing={"e:3"})
    attrs = {"t:1": {"country": "c:NOR", "im": "im:NO", "speed": "160"}}
    rows = [
        {"id": f"r-{e}#ab", "source": "x", "target": "y", "cost": "5", "c_level": "micro", "element": e}
        for e in ("e:1", "e:2", "e:3")
    ] + [
        {
            "id": "s:1",
            "source": "a",
            "target": "b",
            "cost": "1000",
            "reverse_cost": "1000",
            "c_level": "sol",
            "c_track": "t:9",
            "c_speed": "120",
        }
    ]
    edges = materialise.edges_from_rows(rows, a, attrs)
    assert [(e.track, e.speed) for e in edges] == [
        ("t:1", 160.0),
        ("t:2", None),
        ("t:1", 160.0),
        (None, None),
        ("t:9", 120.0),
    ]
    assert len({e.node for e in edges}) == len(edges)
    ttl = materialise.subgraph(edges, "")
    assert "rr:speed 160 " in ttl and "rr:reverseCost 1000 " in ttl
    from rdflib import Graph

    assert len(Graph().parse(data=ttl, format="turtle")) > 0


def test_only_one_process_holds_the_watcher_lock(tmp_path):
    first = sync.single_watcher(str(tmp_path / "lock"))
    assert first is not None
    # flock locks are per open file description: a second open in this process conflicts too.
    assert sync.single_watcher(str(tmp_path / "lock")) is None
    first.close()
    again = sync.single_watcher(str(tmp_path / "lock"))
    assert again is not None
    again.close()


async def test_hand_loaded_data_is_rebuilt_after_a_new_load():
    # No worker dataset (404): the compose stack starts before the fixtures are loaded.
    state = {"atlas_status": 404}
    tt = fake_tripletrail(state)
    assert await sync.refresh(tt, "atlas", "test") is None  # nothing loaded yet: no build
    assert "puts" not in state

    state["graphs"] = [("http://data.europa.eu/949/graph/9001", 151)]
    report = await sync.refresh(tt, "atlas", "test")
    assert report is not None and report.data_version.startswith("hand:")
    state["built"] = report.data_version
    assert await sync.refresh(tt, "atlas", "test") is None

    state["graphs"].append(("http://data.europa.eu/949/graph/9002", 32))
    assert await sync.refresh(tt, "atlas", "test") is not None


async def test_a_failing_worker_dataset_does_not_trigger_a_build():
    state = {"atlas_status": 503, "graphs": [("http://data.europa.eu/949/graph/0082", 10)]}
    tt = fake_tripletrail(state)
    with pytest.raises(TripleTrailError):
        await sync.refresh(tt, "atlas", "prod")
    assert "puts" not in state


# --- micro quality gate (ADR 0009 after the PROD spike) -----------------------------------


def _row(g, level, s, t, rc=None):
    return {"g": g, "c_level": level, "source": s, "target": t, "reverse_cost": rc}


def _station(g, op, e):
    return [_row(g, "connector", f"{op}#dep", f"{e}#fwd"), _row(g, "connector", f"{e}#fwd", f"{op}#arr")]


def test_gate_keeps_micro_where_it_connects_at_least_as_well():
    g = "g:micro-good"
    rows = _station(g, "op:A", "e:1") + _station(g, "op:B", "e:2") + [_row(g, "micro", "e:1#fwd", "e:2#fwd", 1)]
    rows += [_row(g, "sol", "op:A", "op:C", 1)]  # sections of line do not join A and B
    result = gate.evaluate(rows, [g], sample=20)[g]
    assert result.points == 2 and result.micro_share == 1.0 and result.use_micro


def test_gate_falls_back_to_sections_of_line_when_micro_is_worse_or_unplaced():
    bad, unplaced = "g:micro-bad", "g:unplaced"
    rows = _station(bad, "op:A", "e:1") + _station(bad, "op:B", "e:2")  # no relation joins e:1 and e:2
    rows += [_row(bad, "sol", "op:A", "op:B", 1)]
    rows += [_row(unplaced, "micro", "e:8#fwd", "e:9#fwd", 1), _row(unplaced, "sol", "op:X", "op:Y", 1)]
    result = gate.evaluate(rows, [bad, unplaced], sample=20)
    assert result[bad].sol_share == 1.0 and not result[bad].use_micro
    assert result[unplaced].pairs == 0 and not result[unplaced].use_micro
    kept = gate.keep(rows, set())
    assert {r["c_level"] for r in kept} == {"sol"} and len(kept) == 2


def test_reversal_is_capped_by_element_length():
    q = source_edge_query(["http://data.europa.eu/949/graph/0076"], reversal_max_m=2000)
    assert "FILTER(?l <= 2000)" in q
    assert "FILTER(?g IN" not in q  # TripleTrail 0.3.4 stalls on it around property paths


def test_a_link_between_one_vertex_gives_no_edge():
    a = Op("op:1", "g:1", "XX1", "10", micro=False)
    b = Op("op:1", "g:2", "XX1", "10", micro=False)
    link = Link("uopid", a, b, None, arcs=[(a.out_vertex, b.in_vertex), (b.out_vertex, a.in_vertex)])
    edges = materialise.edges_from_links([link], {0: "urn:rr:link:prod:0"})
    assert edges == []


def test_the_graph_union_workaround_can_be_switched_off(monkeypatch):
    """tripletrail#970 (#433): RR_TT_SPLIT_GRAPH_UNION=0 sends the plain shape."""
    graphs = ["http://data.europa.eu/949/graph/0076", "http://data.europa.eu/949/graph/0080"]
    split = source_edge_query(graphs)
    monkeypatch.setenv("RR_TT_SPLIT_GRAPH_UNION", "0")
    plain = source_edge_query(graphs)
    prepareQuery(plain)
    assert "FILTER(?g IN (" not in split
    assert f"FILTER(?g IN (<{graphs[0]}>, <{graphs[1]}>))" in plain
