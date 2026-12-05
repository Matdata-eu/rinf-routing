"""The Network view (#158): bbox, geometry, SHACL report and the tier cascade, without TripleTrail."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rinf_routing import main
from rinf_routing.main import app
from rinf_routing.models import Level, NetworkLevels
from rinf_routing.network import view

SH = "http://www.w3.org/ns/shacl#"


def test_a_bbox_is_west_south_east_north():
    assert view.bbox_polygon([4, 50, 5, 51]) == "POLYGON((4 50, 5 50, 5 51, 4 51, 4 50))"
    for bad in ([5, 50, 4, 51], [4, 51, 5, 50], [4, 50, 5], [-200, 0, 0, 1]):
        with pytest.raises(view.BadBox):
            view.bbox_polygon(bad)


def test_edges_query_filters_on_bbox_and_date_and_asks_one_more_than_the_limit():
    q = view.edges_query([4, 50, 5, 51], "2026-12-05", 10)
    assert "sfIntersects" in q and '"2026-12-05"^^' in q and q.rstrip().endswith("LIMIT 11")
    with pytest.raises(ValueError):
        view.edges_query([4, 50, 5, 51], '2026-12-05"', 10)


def test_wkt_linestrings_become_geojson():
    assert view.geojson("LINESTRING(4.1 50.2, 4.3 50.25)") == {
        "type": "LineString",
        "coordinates": [[4.1, 50.2], [4.3, 50.25]],
    }
    assert view.geojson("LINESTRING (1e1 -2.5,3 4)")["coordinates"] == [[10.0, -2.5], [3.0, 4.0]]
    assert view.geojson("POINT(4 50)") is None and view.geojson("LINESTRING(4 50)") is None


def test_failed_focus_nodes_are_read_from_the_report():
    report = (
        f"_:r <{SH}focusNode> <urn:t1> .\n_:r2 <{SH}focusNode> <urn:t2> .\n"
        f"_:r <{SH}resultPath> <urn:p> .\n_:r3 <{SH}focusNode> _:b .\n"
    )
    assert view.failed_focus_nodes(report) == {"urn:t1", "urn:t2"}


class FakeTT:
    """Tier n fails the tracks in fails[n]; counts the SHACL calls and the tracks they target."""

    def __init__(self, fails):
        self.fails, self.targets = fails, []

    async def construct(self, ds, q, timeout=None):
        tier = 2 if "tier-" not in q else int(q.split("tier-")[1][0])
        return f"_:s{tier} <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{SH}NodeShape> .\n"

    async def shacl(self, ds, shapes, timeout=None):
        tier = int(shapes.split(" ", 1)[0].removeprefix("_:s"))
        targets = [line.split()[2][1:-1] for line in shapes.splitlines() if "targetNode" in line]
        self.targets.append((tier, sorted(targets)))
        return "".join(f"_:r <{SH}focusNode> <{t}> .\n" for t in targets if t in self.fails.get(tier, ()))


async def test_a_track_takes_the_first_tier_it_passes_and_is_kept():
    view._levels.clear()
    view._shapes.clear()
    tt = FakeTT(
        {1: {"urn:b", "urn:c", "urn:d", "urn:e"}, 2: {"urn:c", "urn:d", "urn:e"}, 3: {"urn:d", "urn:e"}, 4: {"urn:e"}}
    )
    got = await view.track_levels(tt, "prod", "urn:p", ["urn:a", "urn:b", "urn:c", "urn:d", "urn:e", "not an iri"])
    assert got == {"urn:a": Level.A, "urn:b": Level.B, "urn:c": Level.C, "urn:d": Level.D, "urn:e": Level.E}
    assert sorted(t for t, _ in tt.targets) == [1, 2, 3, 4] and tt.targets[3][1] == [
        "urn:a",
        "urn:b",
        "urn:c",
        "urn:d",
        "urn:e",
    ]
    tt.targets.clear()
    await view.track_levels(tt, "prod", "urn:p", ["urn:a", "urn:f"])
    assert sorted(tt.targets) == [(tier, ["urn:f"]) for tier in (1, 2, 3, 4)]


def test_the_endpoint_refuses_a_bad_bbox_and_is_in_the_contract():
    with TestClient(app) as c:
        assert c.post("/api/network/levels", json={"bbox": [5, 50, 4, 51]}).status_code == 422
        assert c.post("/api/network/levels", json={"bbox": [4, 50, 5]}).status_code == 422
        assert c.post("/api/network/levels", json={"bbox": [4, 50, 5, 51], "date": "2026-02-30"}).status_code == 422
        spec = c.get("/api/openapi.json").json()
        assert "/api/network/levels" in spec["paths"] and "NetworkLevels" in spec["components"]["schemas"]


def test_the_web_fixture_matches_the_contract():
    fixture = Path(__file__).parents[2] / "web" / "src" / "api" / "fixtures" / "network-levels-fixtureland.json"
    out = NetworkLevels.model_validate_json(fixture.read_text())
    assert {f.properties.level for f in out.features} == set(Level)


def test_a_tripletrail_error_is_a_502(monkeypatch):
    from rinf_routing.tripletrail import TripleTrailError

    async def fail(*a, **k):
        raise TripleTrailError("500: validation failed", 500)

    monkeypatch.setattr(view, "levels", fail)
    with TestClient(app) as c:
        r = c.post("/api/network/levels", json={"bbox": [4, 50, 5, 51]})
        assert r.status_code == 502 and "TripleTrail" in r.json()["detail"]


def test_an_unknown_edge_is_a_404_and_the_edge_is_in_the_contract(monkeypatch):
    async def none(*a, **k):
        raise view.NoSuchEdge("no edge 'x' in prod on 2026-12-05")

    monkeypatch.setattr(view, "edge", none)
    monkeypatch.setattr(main, "_engine", lambda: (None, None, None))
    train = {"id": "t", "label": "T", "vehicles": [{"id": "v", "label": "V"}], "groups": [{"vehicle": "v"}]}
    with TestClient(app) as c:
        assert c.post("/api/network/edge", json={"id": "x", "train": train}).status_code == 404
        assert c.post("/api/network/edge", json={"id": "", "train": train}).status_code == 422
        spec = c.get("/api/openapi.json").json()
        assert "/api/network/edge" in spec["paths"] and "NetworkEdge" in spec["components"]["schemas"]


def test_the_edge_query_quotes_the_id():
    q = view.edge_query('a" } DROP ALL #')
    assert 'rr:edgeId "a\\" } DROP ALL #"' in q
