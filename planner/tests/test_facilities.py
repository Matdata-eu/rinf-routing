"""Curated facilities (#205, ADR 0015): the file, and the build's match by UOPID."""

import logging
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from rdflib import RDF, Graph, URIRef

from rinf_routing.config import Settings
from rinf_routing.main import app
from rinf_routing.models import Facility, FacilityKind
from rinf_routing.network import facilities
from rinf_routing.network.rule_data import RR
from rinf_routing.tripletrail import TripleTrail

DCT = "http://purl.org/dc/terms/"
FILE = Path(__file__).resolve().parents[2] / "data" / "facilities.ttl"
KINDS = {RR.Transloading, RR.TractionChange, RR.GaugeChange}


def test_every_curated_facility_has_a_label_uopid_kind_and_public_source():
    g = facilities.read(FILE)
    fs = set(g.subjects(RDF.type, RR.Facility))
    assert len(fs) >= 7
    for f in fs:
        assert g.value(f, URIRef("http://www.w3.org/2000/01/rdf-schema#label")), f
        assert len(list(g.objects(f, RR.uopid))) == 1, f
        assert set(g.objects(f, RR.kind)) and set(g.objects(f, RR.kind)) <= KINDS, f
        assert all(str(s).startswith("https://") for s in g.objects(f, URIRef(DCT + "source"))), f
        assert list(g.objects(f, URIRef(DCT + "source"))), f
    assert {"PL06596", "PL06640", "PL07425", "SI44351"} <= set(facilities.uopids(g))


def test_the_kinds_are_in_the_vocabulary():
    onto = Graph().parse(Path(__file__).resolve().parents[2] / "ontology" / "rr.ttl")
    assert {k for k in KINDS if (k, RDF.type, RR.HandoverKind) in onto} == KINDS


def fake(ops: dict[str, list[str]], puts: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT":
            puts[request.url.params["graph"]] = request.content.decode()
            return httpx.Response(204)
        q = httpx.QueryParams(request.content.decode())["query"]
        rows = [{"u": {"value": u}, "op": {"value": op}} for u, iris in ops.items() if f'"{u}"' in q for op in iris]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_the_build_writes_every_version_of_a_matched_point_and_warns_for_the_rest(caplog):
    puts: dict = {}
    ops = {"PL06596": ["urn:op:a"], "SI44351": ["urn:op:k1", "urn:op:k2"]}
    with caplog.at_level(logging.WARNING):
        out = await facilities.load(fake(ops, puts), "prod", FILE)
    assert out["matched"] == 2 and "PL07425" in out["unmatched"] and out["facilities"] >= 7
    assert any("PL07425" in r.message for r in caplog.records)
    g = Graph().parse(data=puts[facilities.FACILITIES_GRAPH], format="nt")
    koper = URIRef("http://w3id.org/rinf-routing/facility/koper-port")
    assert set(g.objects(koper, RR.atOperationalPoint)) == {URIRef("urn:op:k1"), URIRef("urn:op:k2")}


async def test_a_missing_file_empties_the_graph_and_does_not_fail(tmp_path, monkeypatch):
    puts: dict = {}
    monkeypatch.setattr(facilities, "facilities_path", lambda: None)
    out = await facilities.load(fake({}, puts), "prod")
    assert out == {"facilities": 0, "matched": 0, "unmatched": []} and puts[facilities.FACILITIES_GRAPH] == ""
    bad = tmp_path / "bad.ttl"
    bad.write_text("this is not turtle")
    assert len(facilities.read(bad)) == 0


def test_the_match_query_quotes_uopids():
    q = facilities.match_query(['PL1" } DROP ALL #'])
    assert '"PL1\\" } DROP ALL #"' in q


def listing_tt(rows: list[dict] | None):
    """TripleTrail answering the facilities list (None: no net-{env}, a 404) and place details."""

    def handler(request: httpx.Request) -> httpx.Response:
        q = httpx.QueryParams(request.content.decode())["query"]
        if "rr:Facility" in q:
            if rows is None:
                return httpx.Response(404, text="no dataset")
            return httpx.Response(
                200, json={"results": {"bindings": [{k: {"value": v} for k, v in r.items()} for r in rows]}}
            )
        b = {
            "op": {"value": "urn:op:k"},
            "label": {"value": "Koper Luka"},
            "wkt": {"value": "POINT(13.73 45.55)"},
        }
        return httpx.Response(200, json={"results": {"bindings": [b] if "urn:op:k" in q else []}})

    return TripleTrail(Settings(tripletrail_url="http://tt"), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_the_list_gives_kinds_gauges_and_the_matched_place_with_its_position():
    rr = str(RR)
    rows = [
        {
            "f": "http://w3id.org/rinf-routing/facility/koper-port",
            "label": "Port of Koper",
            "uopid": "SI44351",
            "place": "urn:op:k",
            "kinds": f"{rr}Transloading {rr}GaugeChange",
            "gauges": "urn:g:30",
        },
        {
            "f": "http://w3id.org/rinf-routing/facility/x",
            "label": "Unmatched",
            "uopid": "XX1",
            "kinds": f"{rr}TractionChange",
        },
    ]
    out = await facilities.listed(listing_tt(rows), "prod", cache_s=0)
    koper, x = (Facility.model_validate(f) for f in out)
    assert koper.kinds == [FacilityKind.GAUGE_CHANGE, FacilityKind.TRANSLOADING] and koper.gauges == ["urn:g:30"]
    assert (koper.place.iri, koper.place.lon) == ("urn:op:k", 13.73) and koper.source == "curated"
    assert x.place is None and x.kinds == [FacilityKind.TRACTION_CHANGE]


async def test_no_network_yet_lists_no_facilities():
    assert await facilities.listed(listing_tt(None), "prod", cache_s=0) == []


def test_the_endpoint_refuses_an_unknown_environment():
    with TestClient(app) as c:
        assert c.get("/api/facilities", params={"env": "nope"}).status_code == 422


def test_uopids_are_compared_without_spaces_and_case():
    assert facilities.normal(" pl 06596 ") == "PL06596"
    g = Graph().parse(
        data='<urn:f> a <http://w3id.org/rinf-routing/ns#Facility> ; <http://w3id.org/rinf-routing/ns#uopid> "si 44351" .',
        format="turtle",
    )
    assert set(facilities.uopids(g)) == {"SI44351"}
    assert 'UCASE(REPLACE(STR(?raw), "\\\\s", ""))' in facilities.match_query(["SI44351"])
