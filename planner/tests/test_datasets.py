"""GET /api/datasets: the datasets of an environment with the routing column (issue #60)."""

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from rinf_routing import datasets
from rinf_routing.config import Settings
from rinf_routing.main import app
from rinf_routing.models import DatasetList, NetworkLevel
from rinf_routing.tripletrail import TripleTrail

G = "http://data.europa.eu/949/graph/"
FIXTURE = Path(__file__).parents[2] / "web" / "src" / "api" / "fixtures" / "datasets-prod.json"
REPORT = {
    "data_version": "sha256:abc",
    "micro_graphs": [G + "0076"],
    "gate": {
        G + "0076": {"points": 734, "pairs": 100, "micro": 0.95, "sol": 0.34, "use_micro": True},
        G + "1224": {"points": 178, "pairs": 100, "micro": 0.19, "sol": 1.0, "use_micro": False},
        G + "3035": {"points": 0, "pairs": 0, "micro": 0.0, "sol": 0.0, "use_micro": False},
    },
}
MICRO = {"linear_elements": 10, "net_relations": 12}


def test_the_web_fixture_matches_the_contract():
    DatasetList.model_validate(json.loads(FIXTURE.read_text()))


def test_micro_graph_that_passes_the_gate():
    r = datasets.routing_of(G + "0076", {"sections_of_line": 717, **MICRO}, REPORT)
    assert (r.level, r.routable, r.reason) == (NetworkLevel.MICRO, True, None)
    assert (r.placed_points, r.micro_share, r.sol_share) == (734, 0.95, 0.34)


def test_micro_graph_that_fails_the_gate_says_why():
    r = datasets.routing_of(G + "1224", {"sections_of_line": 211, "sections_with_tracks": 211, **MICRO}, REPORT)
    assert (r.level, r.routable, r.micro_published) == (NetworkLevel.SECTION_OF_LINE, True, True)
    assert "19 %" in r.reason and "100 %" in r.reason


def test_micro_graph_without_placed_points():
    r = datasets.routing_of(G + "3035", {"sections_of_line": 11, **MICRO}, REPORT)
    assert r.level == NetworkLevel.SECTION_OF_LINE and "no operational point is placed" in r.reason


def test_section_of_line_cases():
    plain = datasets.routing_of(G + "0084", {"sections_of_line": 5, "sections_with_tracks": 5}, REPORT)
    assert (plain.level, plain.routable, plain.reason, plain.micro_published) == (
        NetworkLevel.SECTION_OF_LINE,
        True,
        None,
        False,
    )
    no_tracks = datasets.routing_of(G + "0084", {"sections_of_line": 5}, REPORT)
    assert no_tracks.routable and "no running tracks" in no_tracks.reason
    nothing = datasets.routing_of(G + "P02N", {"operational_points": 3}, REPORT)
    assert (nothing.routable, nothing.level) == (False, None) and "No sections of line" in nothing.reason


def test_no_network_built_yet():
    r = datasets.routing_of(G + "0084", {"sections_of_line": 5}, None)
    assert not r.routable and "not been built" in r.reason


def fake(records: list[dict] | None):
    """TripleTrail with the worker's records (None: no atlas dataset), census rows and a report."""

    def handler(request: httpx.Request) -> httpx.Response:
        ds = request.url.path.split("/")[1]
        q = httpx.QueryParams(request.content.decode())["query"]

        def rows(*bindings):
            return httpx.Response(
                200, json={"results": {"bindings": [{k: {"value": v} for k, v in b.items()} for b in bindings]}}
            )

        if ds == "atlas":
            return rows(*records) if records is not None else httpx.Response(404, text="no dataset")
        if ds == "routing":
            return rows({"report": json.dumps(REPORT), "at": "2026-12-04T21:00:00Z"})
        if "SectionOfLine" in q and "hasPart" not in q:
            return rows({"g": G + "0076", "n": "717"}, {"g": G + "0084", "n": "869"})
        if "LinearElement" in q or "NetRelation" in q:
            return rows({"g": G + "0076", "n": "9"})
        if "GRAPH ?g { ?s ?p ?o }" in q:
            return rows({"g": G + "0076", "n": "100"}, {"g": G + "0084", "n": "50"}, {"g": G + "ontology", "n": "7"})
        return rows()

    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_worker_records_give_provider_and_publication_date():
    rec = {
        "graph": G + "0076",
        "kind": "provider",
        "title": "RINF Norway",
        "provider": "Bane NOR",
        "country": "NOR",
        "modified": "2026-10-31",
        "status": "loaded",
        "triples": "1594395",
    }
    removed = rec | {"graph": G + "0084", "status": "removed"}
    out = await datasets.datasets(fake([rec, removed]), "prod", "atlas", "routing", cache_s=0)
    assert [d.graph for d in out.datasets] == [G + "0076"]
    d = out.datasets[0]
    assert (d.provider, d.published, d.triples, d.sections_of_line) == ("Bane NOR", "2026-10-31", 1594395, 717)
    assert d.routing.level == NetworkLevel.MICRO
    assert (out.network_data_version, out.network_built_at) == ("sha256:abc", "2026-12-04T21:00:00Z")


async def test_without_worker_records_the_provider_graphs_are_listed():
    out = await datasets.datasets(fake(None), "prod", "atlas", "routing", cache_s=0)
    assert [(d.graph, d.triples, d.provider) for d in out.datasets] == [(G + "0076", 100, None), (G + "0084", 50, None)]


def test_unknown_environment_is_404():
    with TestClient(app) as c:
        assert c.get("/api/datasets", params={"env": "nope"}).status_code == 404
        spec = c.get("/api/openapi.json").json()
        assert "/api/datasets" in spec["paths"] and "DatasetList" in spec["components"]["schemas"]


async def test_a_tripletrail_error_leaves_the_datasets_used_empty():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="query failed")

    tt = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await datasets.used(tt, "prod", "atlas", ["http://data.europa.eu/949/functionalInfrastructure/x"]) == []


async def test_change_dates_come_from_the_build_report_between_from_and_until(monkeypatch):
    changes = [["2026-01-01", 3, 0], ["2027-01-01", 40, 38], ["2033-01-01", 1, 0]]

    async def report(tt, ds, env):
        return {"data_version": "v1", "validity": {"changes": changes}}, None

    async def load(*a, **k):
        raise AssertionError("the report has the dates")

    monkeypatch.setattr(datasets, "_build_report", report)
    monkeypatch.setattr(datasets.validity, "load", load)
    out = await datasets.change_dates(None, "prod", "routing", "2026-12-05")
    assert out.model_dump(by_alias=True) == {
        "env": "prod",
        "from": "2026-12-05",
        "until": "2032-12-31",
        "dates": [{"date": "2027-01-01", "starts": 40, "ends": 38}],
    }


async def test_a_network_built_before_the_report_kept_dates_reads_them_from_rinf_once(monkeypatch):
    from rinf_routing.network.validity import Period

    calls = []

    async def report(tt, ds, env):
        return {"data_version": "v2"}, None

    async def load(tt, env, timeout=None):
        calls.append(env)
        return {"urn:a": Period("2026-01-01", "2026-12-31"), "urn:b": Period("2027-01-01")}

    monkeypatch.setattr(datasets, "_build_report", report)
    monkeypatch.setattr(datasets.validity, "load", load)
    monkeypatch.setattr(datasets, "_changes", {})
    for _ in range(2):
        out = await datasets.change_dates(object(), "prod", "routing", "2026-12-05")
        assert [(d.date, d.starts, d.ends) for d in out.dates] == [("2027-01-01", 1, 1)]
    assert calls == ["prod"]


def test_change_dates_refuse_an_unknown_environment_and_a_bad_date():
    with TestClient(app) as c:
        assert c.get("/api/datasets/nope/change-dates").status_code == 404
        assert c.get("/api/datasets/prod/change-dates", params={"from": "5 Dec"}).status_code == 422
        assert "ChangeDates" in c.get("/api/openapi.json").json()["components"]["schemas"]


async def test_findings_take_the_graph_that_publishes_their_element():
    """#269: every finding says which dataset it comes from; a curated element its curated graph."""
    from rinf_routing.network.curated import CURATED_GRAPH

    t1, t2, lhs = "http://ex/t1", "http://ex/t2", "http://ex/lhs"

    def handler(request):
        if request.url.path.startswith("/net-test"):
            rows = [{"e": {"value": lhs}}, {"e": {"value": "http://ex/elsewhere"}}]  # the whole curated graph
        else:
            rows = [
                {"e": {"value": t1}, "g": {"value": "http://data.europa.eu/949/graph/0085"}},
                {"e": {"value": t2}, "g": {"value": "http://w3id.org/rinf-routing/graph/derived"}},
                {"e": {"value": t2}, "g": {"value": "http://data.europa.eu/949/graph/0083"}},
            ]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    tt = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    got = await datasets.of_elements(tt, "test", "net-test", [t1, t2, lhs, "urn:rr:link:test:1#0"])
    assert got == {
        t1: "http://data.europa.eu/949/graph/0085",
        t2: "http://data.europa.eu/949/graph/0083",
        lhs: CURATED_GRAPH,
    }


async def test_finding_datasets_fail_soft():
    def handler(request):
        raise httpx.ConnectError("down")

    tt = TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await datasets.of_elements(tt, "test", "net-test", ["http://ex/t1"]) == {}
