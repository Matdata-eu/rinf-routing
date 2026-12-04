"""The track-behind-element query on the hand-made fixture (rdflib, no TripleTrail): pytest spikes/network

ADR 0012. Note: t-lt-2 lists e-station too, so e-station has two tracks here (a running track and
a Lithuania-style siding), which is the several-tracks case seen in Lithuania.
"""

from pathlib import Path

import pytest

rdflib = pytest.importorskip("rdflib")

from track_behind_edge import classify  # noqa: E402

HERE = Path(__file__).parent
EX = "http://example.org/tracks/"


def rows():
    g = rdflib.Dataset()
    graph = g.graph(rdflib.URIRef("http://data.europa.eu/949/graph/9999"))
    graph.parse(HERE / "fixtures" / "tracks.ttl")
    q = (HERE / "queries" / "track-behind-element.rq").read_text().replace("{{graph}}", "<http://data.europa.eu/949/graph/9999>")
    return [{k: str(v) for k, v in r.asdict().items()} for r in g.query(q)]


def test_categories():
    cats = {e.removeprefix(EX): v["category"] for e, v in classify(rows()).items()}
    assert cats == {
        "e-line": "one-line-track",
        "e-siding": "one-station-track",
        "e-orphan": "one-other",
        "e-both": "one-line-and-station-track",
        "e-several": "several",
        "e-station": "several",
        "e-gap": "none",
        "e-gap-a": "one-line-track",
        "e-gap-b": "one-line-track",
        "e-stub": "none",
    }


def test_platform_edges_are_not_tracks():
    tracks = {t for v in classify(rows()).values() for t in v["tracks"]}
    assert EX + "platform-1" not in tracks


def test_parent_through_has_part_only():
    el = classify(rows())[EX + "e-several"]
    assert {v[1] for v in el["tracks"].values()} == {"era:OperationalPoint"}
    assert classify(rows())[EX + "e-orphan"]["tracks"][EX + "t-orphan"] == ["era:Siding", "-"]
