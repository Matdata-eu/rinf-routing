"""ERATV endpoints (issue #43). Ported from RINF Atlas api/tests/test_app2_eratv.py at 46923b5.

Atlas runs these against a real TripleTrail seeded by its worker. Here TripleTrail is an
in-memory rdflib store behind httpx's mock transport, seeded with the records the worker writes
(atlas:EratvType, atlas:Setting), so the planner's SPARQL is still executed.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from rinf_routing.config import Settings
from rinf_routing.tripletrail import TripleTrail

IORE = "11-256-0001-3-002-001"
WAGON = "51-508-0001-8-001-001"
A = "https://rinf-atlas.matdata.eu/ns#"
SEED = f"""
@prefix a: <{A}> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
<urn:atlas:setting:eratv> a a:Setting ; a:env "eratv" ; a:key "vocab-version" ; a:value "v1" .
<urn:atlas:eratv:type:{IORE}> a a:EratvType ; a:typeId "{IORE}" ; a:source "eratv" ;
    a:name "IORE M" ; a:category "Locomotive" ; a:manufacturer "Bombardier" ;
    a:fetchedAt "2026-12-01T10:00:00+00:00"^^xsd:dateTime ; a:convertedAt "2026-12-01T10:00:01+00:00"^^xsd:dateTime ;
    a:summary {json.dumps(json.dumps({"name": "IORE M", "values": {"wheelSetGauge": ["x"]}}))} ;
    a:unmapped "[]" ; a:coverage 0.8 ; a:turtle "@prefix era: <http://data.europa.eu/949/> ." .
<urn:atlas:eratv:type:{WAGON}> a a:EratvType ; a:typeId "{WAGON}" ; a:source "upload" ; a:name "Wagon" ;
    a:fetchedAt "2026-12-02T10:00:00+00:00"^^xsd:dateTime ; a:summary "{{}}" .
"""


class FakeTripleTrail:
    """SPARQL query and update on one rdflib graph, as TripleTrail's /{ds}/query and /update."""

    def __init__(self) -> None:
        self.g = Graph().parse(data=SEED, format="turtle")

    def __call__(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if request.url.path.endswith("/update"):
            self.g.update(form["update"])
            return httpx.Response(204)
        res = self.g.query(form["query"])
        rows = [{str(v): {"value": str(b[v])} for v in res.vars if b[v] is not None} for b in res]
        return httpx.Response(200, json={"results": {"bindings": rows}})


@pytest.fixture
def client():
    from rinf_routing.main import app

    fake = FakeTripleTrail()
    with TestClient(app) as c:
        app.state.tt = TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake)))
        yield c


def test_info_and_list_leave_uploads_out(client):
    assert client.get("/api/eratv").json() == {
        "lookup": True,
        "stored": 1,
        "ready": True,
        "source": "https://eratv.era.europa.eu/",
    }
    items = client.get("/api/eratv/types", params={"q": "iore"}).json()
    assert [(x["typeId"], x["name"]) for x in items] == [(IORE, "IORE M")]
    assert [x["typeId"] for x in client.get("/api/eratv/types").json()] == [IORE]


def test_one_type(client):
    t = client.get(f"/api/eratv/types/{IORE}").json()
    assert t["summary"]["name"] == "IORE M" and t["source"] == "eratv" and "@prefix" in t["ttl"]
    assert t["url"].endswith(IORE) and 0 < t["coverage"] <= 1
    assert client.get(f"/api/eratv/types/{WAGON}").json()["source"] == "upload"  # still given by its Type ID
    assert client.get("/api/eratv/types/12-000-0000-0-000-000").status_code == 404
    assert client.get("/api/eratv/types/nonsense").status_code == 400


def test_lookups_are_queued(client):
    r = client.post(f"/api/eratv/types/{IORE}/fetch").json()
    assert (r["id"], r["status"], r["message"]) == (None, "done", "already stored")
    # an uploaded copy does not answer a lookup: the worker asks ERATV
    q = client.post(f"/api/eratv/types/{WAGON}/fetch").json()
    assert q["status"] == "queued" and len(q["id"]) == 32
    assert client.post(f"/api/eratv/types/{WAGON}/fetch").json()["id"] == q["id"]  # the same lookup
    assert client.get(f"/api/eratv/requests/{q['id']}").json()["typeId"] == WAGON
    assert client.get("/api/eratv/requests/12").status_code == 404
    u = client.post("/api/eratv/upload", params={"filename": "x.xml"}, content=b"<xml/>").json()
    assert u["status"] == "queued" and u["typeId"] is None
    bad = client.post("/api/eratv/upload", params={"filename": "VehicleType_x_DRAFT.xml"}, content=b"<x/>")
    assert bad.status_code == 400
    assert client.post("/api/eratv/upload", content=b"not xml").status_code == 400
    assert client.post("/api/eratv/upload", content=b"").status_code == 400


def test_upload_limit_and_queue_limit(client):
    from rinf_routing import eratv

    big = b"<" + b"x" * eratv.MAX_UPLOAD
    assert client.post("/api/eratv/upload", content=big).status_code == 413
    for _ in range(eratv.QUEUE_LIMIT):
        assert client.post("/api/eratv/upload", content=b"<x/>").status_code == 200
    assert client.post("/api/eratv/upload", content=b"<x/>").status_code == 429


def test_lookup_turned_off(client):
    from rinf_routing.main import app

    app.state.settings = Settings(eratv_lookup=False)
    assert client.get("/api/eratv").json()["lookup"] is False
    assert client.post(f"/api/eratv/types/{WAGON}/fetch").status_code == 503
    assert client.post(f"/api/eratv/types/{IORE}/fetch").json()["status"] == "done"  # stored: still answers
