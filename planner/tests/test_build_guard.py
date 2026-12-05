"""The build guard (#431): what it measures and when a build counts as clearly worse."""

import json

from rinf_routing.network import guard
from rinf_routing.network.links import Op
from rinf_routing.network.materialise import Edge

G1, G2 = "http://data.europa.eu/949/graph/1", "http://data.europa.eu/949/graph/2"
T = guard.Thresholds(max_drop_pct=5, max_share_drop=2, force=False, sample_path="/nonexistent")


def edge(s: str, t: str, ops: tuple[str, ...] = ()) -> Edge:
    return Edge(f"{s}>{t}", s, t, 1.0, 1.0, "micro", ops=ops)


def op(iri: str, graph: str, uopid: str) -> Op:
    return Op(iri, graph, uopid, "10")


def measures(edges: int = 1000, links: int = 100, graphs=(G1, G2), micro=(G1,), share=100.0) -> dict:
    return {
        "edges": edges,
        "links": links,
        "graphs": list(graphs),
        "micro_graphs": list(micro),
        "sample": {"pairs": 50, "id": "s", "connected": int(share / 2), "share": share},
    }


def test_the_sample_counts_pairs_the_edges_connect_through_an_operational_points_vertices():
    ops = [op("ex:A", G1, "AA"), op("ex:B", G1, "BB"), op("ex:C", G2, "CC"), op("ex:D", G2, "DD")]
    edges = [
        edge("ex:A#dep", "e1#fwd"),
        edge("e1#fwd", "e2#fwd", ops=("ex:B",)),  # B stands on the element, no vertex of its own
        edge("e2#fwd", "ex:C"),  # C on a section of line is its own vertex
        edge("ex:D", "ex:X"),  # D only reaches X
    ]
    out = guard.connected_share(edges, ops, [("AA", "CC"), ("BB", "AA"), ("AA", "DD"), ("AA", "ZZ")])
    assert out["pairs"] == 4 and out["connected"] == 2 and out["share"] == 50.0


def test_the_first_build_and_a_small_change_are_accepted():
    assert guard.compare(None, measures(), T) == []
    assert guard.compare(measures(), measures(edges=960, links=96, share=98.0), T) == []
    assert guard.compare(measures(), measures(edges=2000, graphs=(G1, G2, "g3")), T) == []


def test_fewer_edges_or_links_than_the_threshold_reject_the_build():
    reasons = guard.compare(measures(), measures(edges=940, links=80), T)
    assert len(reasons) == 2
    assert reasons[0].startswith("6.0 % fewer edges (1000 → 940)")
    assert "links between infrastructure managers" in reasons[1]


def test_a_graph_that_disappeared_or_lost_its_micro_topology_rejects_the_build():
    assert guard.compare(measures(), measures(graphs=(G1,), micro=(G1,)), T) == [f"graph {G2} is gone"]
    assert guard.compare(measures(), measures(micro=()), T) == [f"graph {G1} lost its micro topology (quality gate)"]
    # A gone graph is reported once, not also as lost micro topology.
    assert guard.compare(measures(), measures(graphs=(G2,), micro=()), T) == [f"graph {G1} is gone"]


def test_a_sample_share_that_falls_by_more_than_the_threshold_rejects_the_build():
    assert guard.compare(measures(), measures(share=97.0), T)[0].startswith("sample pairs connected fell from 100 %")
    other_sample = measures(share=50.0)
    other_sample["sample"]["id"] = "other"
    assert guard.compare(measures(), other_sample, T) == []  # a new sample is a new baseline


def test_a_report_from_before_the_guard_is_compared_on_what_it_holds():
    old = {
        "network": {"materialised_edges": 1000},
        "links": {"links": {"uopid": 60, "border": 40}},
        "micro_graphs": [G1],
    }
    before = guard.previous(old)
    assert before == {"edges": 1000, "links": 100, "micro_graphs": [G1]}
    assert guard.compare(before, measures(edges=1000, links=100), T) == []
    assert guard.compare(before, measures(edges=900, links=100, micro=()), T) == [
        "10.0 % fewer edges (1000 → 900), more than 5 %",
        f"graph {G1} lost its micro topology (quality gate)",
    ]


def test_thresholds_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("RR_BUILD_FORCE")
    assert not guard.Thresholds().force
    monkeypatch.setenv("RR_BUILD_MAX_DROP_PCT", "10")
    monkeypatch.setenv("RR_BUILD_FORCE", "1")
    t = guard.Thresholds()
    assert t.max_drop_pct == 10 and t.max_share_drop == 2 and t.force


def test_the_sample_file_names_pairs_by_uopid(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"pairs": [["noosl", "NOBRG", "Oslo S – Bergen"], ["A", "B"]]}))
    assert guard.sample_pairs(str(p)) == [("NOOSL", "NOBRG"), ("A", "B")]
    assert guard.sample_pairs(str(tmp_path / "missing.json")) == []
