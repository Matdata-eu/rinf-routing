"""Network build pieces that need no TripleTrail: queries, links, tracks, data versions, refresh."""

import json

import httpx
import pytest
from rdflib.plugins.sparql import prepareQuery

from rinf_routing.config import Settings
from rinf_routing.network import build, sync
from rinf_routing.network.links import DeadEnd, Op, coords, haversine, infer
from rinf_routing.network.queries import HYBRID, PREFIXES, hybrid_edge_query, query
from rinf_routing.network.tracks import assign, turtle
from rinf_routing.tripletrail import TripleTrail, TripleTrailError

# --- queries ------------------------------------------------------------------------------


def test_hybrid_edge_query_is_valid_sparql_with_every_column():
    q = hybrid_edge_query(["http://data.europa.eu/949/graph/0076"])
    assert "{{" not in q
    prepareQuery(PREFIXES + q)
    head = q.split("WHERE", 1)[0]
    for col in ("?id", "?source", "?target", "?cost", "?reverse_cost", "?c_track", "?c_country", "?c_im", "?c_level"):
        assert col in head
    for level in ('"micro"', '"connector"', '"sol"', '"border"'):
        assert level in q


def test_hybrid_edge_query_without_micro_graphs_still_parses():
    prepareQuery(PREFIXES + hybrid_edge_query([]))


@pytest.mark.parametrize("name", ["track-behind-element", "neighbours"])
def test_helper_queries_parse(name):
    prepareQuery(query(name, micro_graphs="<http://data.europa.eu/949/graph/0076>"))


# --- links --------------------------------------------------------------------------------


def op(iri, graph, uopid, type_="10", lon=None, lat=None, micro=False):
    return Op(iri, graph, uopid, type_, lon, lat, micro)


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
            state.setdefault("puts", []).append(request.url.params["graph"])
            return httpx.Response(204)
        q = dict(httpx.QueryParams(request.content.decode()))["query"]
        rows: list[dict] = []
        if path.startswith("/atlas/"):
            if state.get("atlas_status", 200) != 200:
                return httpx.Response(state["atlas_status"], text="atlas says no")
            rows = [{"graph": {"value": g}, "fp": {"value": f}} for g, f in state.get("loaded", [])]
        elif "COUNT(*) AS ?n" in q:
            rows = [{"g": {"value": g}, "n": {"value": str(n)}} for g, n in state.get("graphs", [])]
        elif "rr:dataVersion" in q:
            rows = [{"v": {"value": state["built"]}}] if state.get("built") else []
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
    assert state["puts"][-1].endswith("/graph/network")
    assert {p.rsplit("/", 1)[-1] for p in state["puts"]} == {"links", "element-tracks", "network"}

    state["built"] = report.data_version
    assert await sync.refresh(tt, "atlas", "prod") is None

    state["loaded"] = [("http://data.europa.eu/949/graph/0082", "fp2")]
    assert await sync.refresh(tt, "atlas", "prod") is not None


def test_description_keeps_the_report_and_the_edge_query():
    report = build.BuildReport(env="prod", data_version="sha256:x", started_at="2026-12-04T20:00:00+00:00", seconds=1.5)
    ttl = build.description(report, hybrid_edge_query([]))
    assert f"<{HYBRID}> a pgr:Network" in ttl
    assert json.loads(json.loads(ttl.split("rr:buildReport ", 1)[1].rsplit(" .", 1)[0]))["seconds"] == 1.5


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
