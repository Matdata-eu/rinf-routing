"""/api/meta: rules with the vehicle parameters the vehicle editor draws (issue #90)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi.testclient import TestClient
from rdflib import Graph
from rdflib.namespace import RDF

from rinf_routing.config import Settings
from rinf_routing.meta import MetaBuilder
from rinf_routing.rules import COMPAT, RR
from rinf_routing.tripletrail import TripleTrail

ROOT = Path(__file__).resolve().parents[2]
RULES_TTL = (ROOT / "rules" / "rules.ttl").read_text()
ERA = "http://data.europa.eu/949/"
VOCAB = f"""
@prefix era: <{ERA}> . @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix owl: <http://www.w3.org/2002/07/owl#> .
era:wheelSetGauge era:inSkosConceptScheme <urn:gauges> ; rdfs:comment "Nominal track gauge of the wheelset."@en .
<{ERA}concepts/nominal-track-gauges/30> skos:inScheme <urn:gauges> ; skos:prefLabel "1435 mm"@en, "1435 mm"@de .
<{ERA}concepts/nominal-track-gauges/50> skos:inScheme <urn:gauges> ; skos:prefLabel "1668 mm"@en .
<{ERA}concepts/nominal-track-gauges/99> skos:inScheme <urn:gauges> ; owl:deprecated true .
era:contactLineSystem era:inSkosConceptScheme <urn:none> .
<{ERA}concepts/contact-line-systems/40> skos:prefLabel "Not electrified"@en .
era:etcsLevelType era:inSkosConceptScheme <urn:etcs> .
<{ERA}concepts/etcs-levels/10> skos:inScheme <urn:etcs> ; skos:prefLabel "N"@en .
<{ERA}concepts/etcs-levels/30> skos:inScheme <urn:etcs> ; skos:prefLabel "2"@en .
"""


def fake_tt(graph: Graph | None) -> TripleTrail:
    def handler(request: httpx.Request) -> httpx.Response:
        if graph is None:
            return httpx.Response(503, text="down")
        q = parse_qs(request.content.decode())["query"][0]
        res = graph.query(q)
        rows = [{str(v): {"value": str(b[v])} for v in res.vars if b[v] is not None} for b in res]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    return TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def _infos(graph: Graph | None):
    b = MetaBuilder(RULES_TTL)
    ok = await b.load_vocabulary(fake_tt(graph), "prod")
    return ok, {r.key: r for r in b.rule_infos()}


async def test_every_rule_with_a_vehicle_input_has_a_parameter():
    _, infos = await _infos(Graph().parse(data=VOCAB, format="turtle"))
    g = Graph().parse(data=RULES_TTL, format="turtle")
    for rule in g.subjects(RDF.type, COMPAT.Rule):
        key = str(g.value(rule, RR.key))
        reads = (rule, COMPAT.vehiclePath, None) in g or any(
            (f, COMPAT.vehiclePath, None) in g for f in g.objects(rule, COMPAT.field)
        )
        assert bool(infos[key].vehicle) == reads, key
        # an rr:Input the rule reads (compat:selectBy or compat:field with its rr:key) is a parameter too (#124)
        subs = [*g.objects(rule, COMPAT.field), *g.objects(rule, COMPAT.selectBy)]
        subs += [s for f in list(subs) for s in g.objects(f, COMPAT.selectBy)]
        inputs = {str(k) for s in subs if (k := g.value(s, RR.key)) is not None}
        assert inputs <= {p.key for p in infos[key].vehicle}, key


async def test_an_input_is_a_parameter_of_the_rules_that_read_it():
    _, infos = await _infos(Graph().parse(data=VOCAB, format="turtle"))
    assert "maxSpeed" not in infos  # an input is no rule of its own
    speed = next(p for p in infos["lineCategory"].vehicle if p.key == "maxSpeed")
    assert (speed.path, speed.datatype, speed.unit, speed.group) == (
        ERA + "vehicleTypeMaximumSpeed",
        "integer",
        "km/h",
        "Speed and braking",
    )
    assert [p.key for p in infos["axleLoad"].vehicle] == ["axleLoad", "maxSpeed"]
    # the braking distance takes the train's own maximum speed (rr:speedFrom) and its declared
    # stopping distance (rr:declaredFrom, #316)
    assert [p.key for p in infos["brakingDeceleration"].vehicle] == [
        "brakingDeceleration",
        "maxSpeed",
        "emergencyStoppingDistance",
    ]


async def test_parameters_carry_datatype_unit_group_and_code_list():
    ok, infos = await _infos(Graph().parse(data=VOCAB, format="turtle"))
    assert ok
    (gauge,) = infos["wheelSetGauge"].vehicle
    assert (gauge.key, gauge.path, gauge.datatype, gauge.multiple) == (
        "wheelSetGauge",
        ERA + "wheelSetGauge",
        "concept",
        True,
    )
    assert [(v.label, v.none) for v in gauge.values] == [("1435 mm", False), ("1668 mm", False)]  # deprecated left out
    assert gauge.comment == "Nominal track gauge of the wheelset." and gauge.group == "Gauge and dimensions"
    (current,) = infos["maxTrainCurrent"].vehicle
    assert (current.datatype, current.unit, current.multiple, current.values) == ("integer", "A", False, [])
    axle, _speed = infos["axleLoad"].vehicle
    assert (axle.path, axle.datatype, axle.unit, axle.group) == (
        ERA + "staticAxleLoadNormalPayload",
        "decimal",
        "t",
        "Load",
    )
    assert axle.era_factor == 0.001 and current.era_factor is None  # ERATV gives kg, the rule t (#143)
    (supply,) = infos["energySupplySystem"].vehicle
    assert supply.values[0].none and supply.values[0].label == "Not electrified"
    (head,) = infos["pantographHead"].vehicle
    assert head.path == ERA + "vehiclePantographHead"  # the last step of the vehicle path
    # how several values make one, for the web's nested ERATV values (rr:combineBy or its default)
    assert (gauge.combine_by, current.combine_by, axle.combine_by) == ("intersection", "sum", "max")


async def test_the_without_choice_comes_first_and_once():
    """#110: "No ETCS installed" is the rule's rr:withoutValue (level N), not a level of its own."""
    _, infos = await _infos(Graph().parse(data=VOCAB, format="turtle"))
    (etcs,) = infos["etcsLevel"].vehicle
    assert [(v.iri.rsplit("/", 1)[-1], v.label, v.without) for v in etcs.values] == [
        ("10", "No ETCS installed", True),
        ("30", "2", False),
    ]
    _, bare = await _infos(None)
    assert [v.label for v in bare["etcsLevel"].vehicle[0].values] == ["No ETCS installed"]


async def test_without_tripletrail_the_parameters_come_without_code_lists():
    ok, infos = await _infos(None)
    assert not ok
    (gauge,) = infos["wheelSetGauge"].vehicle
    assert gauge.values == [] and gauge.label == "Track gauge"


@pytest.fixture
def client():
    from rinf_routing.main import app

    with TestClient(app) as c:
        app.state.tt = fake_tt(Graph().parse(data=VOCAB, format="turtle"))
        app.state.meta = None
        yield c
        app.state.meta = None


def test_meta_has_an_etag(client):
    r = client.get("/api/meta")
    assert r.status_code == 200 and r.headers["etag"]
    assert {x["key"] for x in r.json()["rules"]} >= {"wheelSetGauge", "axleLoad"}
    again = client.get("/api/meta", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and again.headers["etag"] == r.headers["etag"]


def test_meta_says_axle_load_alone_is_an_estimate(client):
    """rinf-atlas#166: the editor warns when axle load is filled in without mass per metre."""
    rules = {x["key"]: x for x in client.get("/api/meta").json()["rules"]}
    assert rules["axleLoad"]["estimate_without"] == "massPerMetre"
    assert "EN 15528" in rules["axleLoad"]["estimate_note"]
    assert rules["massPerMetre"]["estimate_without"] is None


async def test_rules_come_in_their_shared_order():
    """rr:order (rinf-atlas#176): the vehicle editor lists the rules as RINF Atlas does."""
    _, infos = await _infos(Graph().parse(data=VOCAB, format="turtle"))
    orders = [i.order for i in infos.values()]
    assert None not in orders and orders == sorted(orders)
    assert list(infos)[:2] == ["wheelSetGauge", "gaugingProfile"]


async def test_inputs_no_rule_reads_are_listed_for_the_editors():
    """#349: braked mass, its percentage and the brake position are read by no rule yet; meta
    lists them (and the service) in inputs, a choice with its rr:option values."""
    from rinf_routing.meta import MetaBuilder

    b = MetaBuilder((ROOT / "rules" / "rules.ttl").read_text())
    ins = {p.key: p for p in b.input_infos()}
    assert {"brakedMass", "brakedMassPercentage", "brakePosition", "service"} <= set(ins)
    assert "maxSpeed" not in ins  # the load capability rules list it
    bm = ins["brakedMassPercentage"]
    assert (bm.path, bm.unit, bm.datatype, bm.scope) == (
        "http://data.europa.eu/949/withBrakedMassPercentage",
        "%",
        "decimal",
        "all",
    )
    assert [v.label for v in ins["brakePosition"].values] == ["G (goods)", "P (passenger)", "R (rapid)"]
    orders = [p.order for p in b.input_infos()]
    assert orders == sorted(orders)
