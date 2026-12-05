"""The ported evaluator (issue #22): every rule's four test cases in rules/tests/<key>.yaml."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from rdflib import Graph

from rinf_routing.engine.stopgap.reporter import Evaluator, EvaluatorError, group_kinds
from rinf_routing.levels import level_of
from rinf_routing.models import (
    CombinedTrain,
    CombinedValue,
    GroupKind,
    Level,
    Mitigation,
    RuleCategory,
    RuleResult,
    Train,
    Vehicle,
    VehicleGroup,
)
from rinf_routing.rules import parse_rules
from rinf_routing.train import combine

ROOT = Path(__file__).resolve().parents[2]
PREFIXES = """PREFIX era: <http://data.europa.eu/949/>
PREFIX lclc: <http://data.europa.eu/949/concepts/load-capability-line-categories/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
RULES = Graph().parse(ROOT / "rules" / "rules.ttl", format="turtle")
ALL = parse_rules(RULES)
CASES = [
    (doc["rule"], i, c)
    for p in sorted((ROOT / "rules" / "tests").glob("*.yaml"))
    for doc in [yaml.safe_load(p.read_text())]
    for i, c in enumerate(doc["cases"])
]


# ERA's energy-supply-systems scheme, which both RINF tracks and ERATV vehicle types use (#125)
ENERGY = "http://data.europa.eu/949/concepts/energy-supply-systems/"
ENERGY_CONCEPTS = {"AC10", "AC20", "DC30", "DC40", "DC60", "DC70", "DC80", "DC90", "notFitted"}


CURATED_Q = "GRAPH <http://w3id.org/rinf-routing/graph/curated>"
NO_ROWS = {"head": {"vars": []}, "results": {"bindings": []}}


def test_cases_use_real_energy_supply_systems():
    """The cases name the systems as RINF and ERATV publish them, so they say what real data does."""
    used = {
        m
        for p in (ROOT / "rules" / "tests").glob("*.yaml")
        for m in re.findall(re.escape(ENERGY) + r"([^>\s\"']+)", p.read_text())
    }
    assert used and used <= ENERGY_CONCEPTS, used - ENERGY_CONCEPTS


def _train(values: dict) -> CombinedTrain:
    return CombinedTrain(
        train="t", values=[CombinedValue(key=k, value=v, set_by=["Loco 1"]) for k, v in values.items()]
    )


def _run(key: str, track: str, train: dict, rules_graph: Graph = RULES):
    """The finding of rule ``key``, run with the rules the train has values for (its rr:anyOf
    alternatives among them)."""
    rules = [r for r in ALL if r.key == key or r.key in train]
    data = Graph().parse(data=PREFIXES + track, format="turtle")
    findings = Evaluator(rules_graph, rules).evaluate(data, "urn:track", _train(train))
    return next(f for f in findings if f.key == key)


@pytest.mark.parametrize(("key", "i", "case"), CASES, ids=[f"{k}-{c['expect']}" for k, _, c in CASES])
def test_rule_case(key, i, case):
    f = _run(key, case["track"], case["train"])
    assert f.result == RuleResult(case["expect"]), case["why"]
    assert f.elements == ["urn:track"] and f.message and "{" not in f.message
    if f.result is RuleResult.FAIL:
        assert f.infra_value and f.train_value and f.set_by == ["Loco 1"]


def test_fail_names_both_values_and_who_sets_them():
    f = _run("wheelSetGauge", "<urn:track> era:wheelSetGauge 1435 .", {"wheelSetGauge": 1668})
    assert f.result is RuleResult.FAIL and f.category.value == "technical" and not f.derogable
    assert f.infra_value == "1435" and f.train_value == "1668" and "1435" in f.message and "1668" in f.message


def test_a_train_with_the_none_value_is_not_concerned_by_the_rule():
    """ADR 0004: own traction (contact-line-systems/40) makes the power supply rule not applicable,
    whatever the track says; an electric-only train fails a track stated as not electrified."""
    none = "http://data.europa.eu/949/concepts/contact-line-systems/40"
    bimode = {"energySupplySystem": [none, "http://data.europa.eu/949/concepts/energy-supply-systems/AC10"]}
    na = RuleResult.NOT_APPLICABLE
    assert _run("energySupplySystem", "<urn:track> era:trackId 'x' .", bimode).result is na
    wired = "<urn:track> era:contactLineSystem [ era:energySupplySystem <urn:ac> ] ."
    assert _run("energySupplySystem", wired, {"energySupplySystem": [none]}).result is na
    finding = _run("energySupplySystem", wired, bimode)
    assert finding.result is na and "Loco 1 also runs without it" in finding.message
    unwired = f"<urn:track> era:contactLineSystem [ era:energySupplySystem <{none}> ] ."
    electric = _run("energySupplySystem", unwired, {"energySupplySystem": ["urn:ac"]})
    assert electric.result is RuleResult.FAIL
    # the levels of #103: bi-mode on /40 and diesel on AC are A, electric-only on /40 is E
    assert level_of([_run("energySupplySystem", unwired, bimode)]) is Level.A
    assert level_of([_run("energySupplySystem", wired, {"energySupplySystem": [none]})]) is Level.A
    assert level_of([electric]) is Level.E


def test_records_at_the_train_speed_and_unranked_categories():
    track = """<urn:track> era:trackLoadCapability
        [ era:loadCapabilityLineCategory lclc:90 ; era:loadCapabilitySpeed 100 ],
        [ era:loadCapabilityLineCategory lclc:40 ; era:loadCapabilitySpeed 120 ] ."""
    assert _run("axleLoad", track, {"axleLoad": 22}).result is RuleResult.PASS  # D4 at 100
    assert (
        _run(
            "axleLoad",
            "<urn:track> era:trackLoadCapability [ era:loadCapabilityLineCategory <urn:x> ] .",
            {"axleLoad": 22},
        ).result
        is RuleResult.UNKNOWN
    )


def test_a_finding_names_only_the_records_at_the_train_speed():
    # rinf-routing#383: a slower record (C2 at 120) must not appear in the finding at 140
    track = """<urn:track> era:maximumPermittedSpeed 160 ; era:trackLoadCapability
        [ era:loadCapabilityLineCategory lclc:90 ; era:loadCapabilitySpeed 160 ],
        [ era:loadCapabilityLineCategory lclc:40 ; era:loadCapabilitySpeed 120 ] ."""
    finding = _run("axleLoad", track, {"axleLoad": 22, "maxSpeed": 140})
    assert finding.result is RuleResult.PASS
    assert finding.infra_value == "90"
    # none at the train's speed: the finding still names the records it found
    slow = _run("axleLoad", track.replace("Speed 160 ;", "Speed 200 ;"), {"axleLoad": 22, "maxSpeed": 200})
    assert slow.result is RuleResult.FAIL and "40" in (slow.infra_value or "")
    # no record at 200, but D4 at 160 allows 22 t: a speed restriction (see the next test)
    assert slow.category is RuleCategory.OPERATIONAL and slow.passes_with.values == ["160"]


def test_a_load_allowed_only_at_a_lower_speed_is_a_speed_restriction():
    # architect on #383: no record at 140; D4 at 100 allows 22 t, C2 at 120 does not: run at
    # 100 km/h or less. A record at the train's speed that fails stays a technical fail.
    track = """<urn:track> era:trackLoadCapability
        [ era:loadCapabilityLineCategory lclc:90 ; era:loadCapabilitySpeed 100 ],
        [ era:loadCapabilityLineCategory lclc:40 ; era:loadCapabilitySpeed 120 ] ."""
    finding = _run("axleLoad", track, {"axleLoad": 22, "maxSpeed": 140})
    assert finding.result is RuleResult.FAIL and finding.category is RuleCategory.OPERATIONAL
    assert finding.passes_with is not None and finding.passes_with.constraint == "speed_at_most"
    assert finding.passes_with.values == ["100"] and "Compatible up to 100 km/h." in finding.message
    assert finding.mitigation == [Mitigation.REPLAN_TRAIN]
    assert level_of([finding]) is Level.C
    at_speed = _run("axleLoad", track, {"axleLoad": 22, "maxSpeed": 120})
    assert at_speed.category is RuleCategory.TECHNICAL and at_speed.passes_with is None


def test_constructs_beyond_compat_are_refused():
    from rdflib import URIRef
    from rdflib.namespace import SH

    g = Graph().parse(ROOT / "rules" / "rules.ttl", format="turtle")
    rule, compat = URIRef("http://w3id.org/rinf-routing/rules#wheelSetGauge"), "http://w3id.org/tripletrail/compat#"
    g.set((rule, URIRef(compat + "constraint"), SH.pattern))
    with pytest.raises(EvaluatorError):
        _run("wheelSetGauge", "<urn:track> era:wheelSetGauge 1435 .", {"wheelSetGauge": 1435}, g)


async def test_reporter_reads_the_route_elements_and_evaluates_them():
    from urllib.parse import parse_qs

    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap.reporter import StopgapReporter
    from rinf_routing.models import NetworkLevel, Train
    from rinf_routing.tripletrail import TripleTrail

    net = Graph().parse(
        data=PREFIXES
        + """<urn:t1> era:wheelSetGauge 1435 ; era:contactLineSystem [ era:energySupplySystem <urn:ac> ] ;
            era:trainDetectionSystem [ era:trainDetectionSystemType <urn:tc> ] .
        <urn:t2> era:wheelSetGauge 1668 ; era:trackLoadCapability [ era:loadCapabilityLineCategory lclc:90 ] .
        <urn:t3> era:wheelSetGauge 1000 .""",
        format="turtle",
    )
    vocab = Graph().parse(  # the ERA vocabulary, in the environment's dataset
        data='<urn:tc> <http://www.w3.org/2004/02/skos/core#prefLabel> "track circuit"@en .', format="turtle"
    )
    asked = []

    def fake(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        q = parse_qs(request.content.decode())["query"][0]
        if CURATED_Q in q:  # no curated data here (#275: the Reporter reads that graph only)
            return httpx.Response(200, json=NO_ROWS)
        if request.url.path == "/prod/query" or q.lstrip().startswith("SELECT"):
            body = (vocab if request.url.path == "/prod/query" else net).query(q).serialize(format="json")
            return httpx.Response(200, content=body, headers={"Content-Type": "application/sparql-results+json"})
        return httpx.Response(200, text=net.query(q).graph.serialize(format="nt"))

    tt = TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    reporter = StopgapReporter(tt, (ROOT / "rules" / "rules.ttl").read_text())
    edges = [RouteEdge(f"e{i}", f"urn:t{i}", 0, 1, NetworkLevel.MICRO) for i in (1, 2, 1)]
    edges.append(RouteEdge("x", "<http://ex.org/op/A>#dep", 1, 1, NetworkLevel.CONNECTOR))  # an edge id, no track
    edges.append(RouteEdge("y", "border 7", 1, 1, NetworkLevel.BORDER_LINK))
    edges.append(RouteEdge("z", "urn:rr:link:prod:5#0", 1, 1, NetworkLevel.BORDER_LINK))  # an IRI-like edge id
    train = Train(
        id="t",
        label="t",
        vehicles=[
            {
                "id": "v",
                "label": "Loco",
                "values": {"wheelSetGauge": 1435, "axleLoad": 20, "trainDetectionSystemType": ["urn:tc", "urn:ac"]},
            }
        ],
        groups=[{"vehicle": "v"}],
    )
    out = await reporter.report("prod", Route(edges, 2.0, 0), train)
    assert list(out) == ["urn:t1", "urn:t2", "<http://ex.org/op/A>#dep", "border 7", "urn:rr:link:prod:5#0"]
    data_q = [a for a in asked if a == "/net-prod/query"]
    # one query per chain, one for the curated tracks (#225), then labels
    assert len(data_q) == len(reporter.chains) + 1 and asked[-1] == "/prod/query"
    assert all(f.key != "notInRinf" for per in out.values() for fs in per.values() for f in fs)
    assert out["<http://ex.org/op/A>#dep"] == {} and out["border 7"] == {} and out["urn:rr:link:prod:5#0"] == {}
    out.pop("<http://ex.org/op/A>#dep"), out.pop("border 7"), out.pop("urn:rr:link:prod:5#0")
    assert all(list(per) == [e] for e, per in out.items())  # micro: the element's own track
    by = {e: {f.key: f.result.value for f in per[e]} for e, per in out.items()}
    assert by["urn:t1"]["wheelSetGauge"] == "pass" and by["urn:t2"]["wheelSetGauge"] == "fail"
    assert by["urn:t1"]["axleLoad"] == "unknown" and by["urn:t2"]["axleLoad"] == "pass"
    assert by["urn:t1"]["etcsLevel"] == "not_checked"
    tds = next(f for f in out["urn:t1"]["urn:t1"] if f.key == "trainDetectionSystemType")
    # #120: a concept by its label, not its code; one without a label by its code
    assert tds.infra_value == "track circuit" and tds.train_value == "track circuit, urn:ac"
    assert "track circuit" in tds.message


async def test_the_reporter_keeps_tracks_and_findings_per_network_build():
    """#365: a track is read once per network build and evaluated once per train; a rebuild
    starts again."""
    from urllib.parse import parse_qs

    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap.reporter import StopgapReporter
    from rinf_routing.models import NetworkLevel, Train
    from rinf_routing.tripletrail import TripleTrail

    net = Graph().parse(
        data=PREFIXES
        + """<urn:t1> era:wheelSetGauge 1435 ; era:contactLineSystem [ era:energySupplySystem <urn:ac> ] .
        <urn:t2> era:wheelSetGauge 1668 .
        <urn:t3> era:wheelSetGauge 1435 ; era:contactLineSystem [ era:energySupplySystem <urn:ac> ] .""",
        format="turtle",
    )
    built = ["2026-12-05T10:00:00Z"]
    data_queries = []

    def fake(request: httpx.Request) -> httpx.Response:
        q = parse_qs(request.content.decode())["query"][0]
        if "builtAt" in q:
            rows = {"head": {"vars": ["at"]}, "results": {"bindings": [{"at": {"type": "literal", "value": built[0]}}]}}
            return httpx.Response(200, json=rows)
        if CURATED_Q in q or request.url.path == "/prod/query":
            return httpx.Response(200, json=NO_ROWS)
        data_queries.append(q)
        return httpx.Response(200, text=net.query(q).graph.serialize(format="nt"))

    tt = TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    reporter = StopgapReporter(tt, (ROOT / "rules" / "rules.ttl").read_text())

    def route(*tracks):
        return Route([RouteEdge(f"e{t}", f"urn:t{t}", 0, 1, NetworkLevel.MICRO) for t in tracks], 1.0, 0)

    def train(gauge):
        values = {"wheelSetGauge": gauge}
        return Train(
            id="t", label="t", vehicles=[{"id": "v", "label": "V", "values": values}], groups=[{"vehicle": "v"}]
        )

    def gauge(out, t):
        return next(f.result.value for f in out[t][t] if f.key == "wheelSetGauge")

    first = await reporter.report("prod", route(1, 2), train(1435))
    n = len(data_queries)
    assert n == len(reporter.chains)
    again = await reporter.report("prod", route(1, 2), train(1435))
    assert len(data_queries) == n  # nothing read again
    assert again == first
    other = await reporter.report("prod", route(1, 2), train(1668))  # another train: evaluated, not read
    assert len(data_queries) == n
    assert gauge(other, "urn:t1") == "fail" and gauge(other, "urn:t2") == "pass"
    more = await reporter.report("prod", route(1, 3), train(1435))  # only the new track is read
    assert len(data_queries) == n + len(reporter.chains)
    assert all("urn:t1" not in q for q in data_queries[n:])
    # urn:t3 has urn:t1's data: the same findings, naming its own track
    assert [f.elements for f in more["urn:t3"]["urn:t3"]] == [["urn:t3"]] * len(more["urn:t3"]["urn:t3"])
    assert gauge(more, "urn:t3") == "pass"
    built[0] = "2026-12-05T11:00:00Z"  # a rebuild
    await reporter.report("prod", route(1, 2), train(1435))
    assert len(data_queries) == n + 2 * len(reporter.chains)


async def test_the_reporter_cache_keeps_to_its_bounds(monkeypatch):
    """#365: past its findings bound the reporter evaluates again without reading; past its data
    bound it reads again."""
    from urllib.parse import parse_qs

    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap import reporter as rep_mod
    from rinf_routing.models import NetworkLevel, Train
    from rinf_routing.tripletrail import TripleTrail

    net = Graph().parse(
        data=PREFIXES + "<urn:t1> era:wheelSetGauge 1435 . <urn:t2> era:wheelSetGauge 1668 .", format="turtle"
    )
    data_queries = []

    def fake(request: httpx.Request) -> httpx.Response:
        q = parse_qs(request.content.decode())["query"][0]
        if "builtAt" in q:
            at = {"at": {"type": "literal", "value": "2026-12-05T10:00:00Z"}}
            return httpx.Response(200, json={"head": {"vars": ["at"]}, "results": {"bindings": [at]}})
        if CURATED_Q in q or request.url.path == "/prod/query":
            return httpx.Response(200, json=NO_ROWS)
        data_queries.append(q)
        return httpx.Response(200, text=net.query(q).graph.serialize(format="nt"))

    reporter = rep_mod.StopgapReporter(
        TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake))),
        (ROOT / "rules" / "rules.ttl").read_text(),
    )
    route = Route([RouteEdge(f"e{t}", f"urn:t{t}", 0, 1, NetworkLevel.MICRO) for t in (1, 2)], 1.0, 0)

    def train(gauge):
        values = {"wheelSetGauge": gauge}
        return Train(
            id="t", label="t", vehicles=[{"id": "v", "label": "V", "values": values}], groups=[{"vehicle": "v"}]
        )

    rules = len(reporter.evaluator.rules)
    monkeypatch.setattr(rep_mod, "MAX_FINDINGS", 3 * rules)  # room for one train on two tracks
    await reporter.report("prod", route, train(1435))
    n = len(data_queries)
    out = await reporter.report("prod", route, train(1668))
    cache = reporter._caches["prod"]
    assert len(data_queries) == n and len(cache.found) == 2  # the first train's findings let go
    assert next(f.result.value for f in out["urn:t1"]["urn:t1"] if f.key == "wheelSetGauge") == "fail"
    monkeypatch.setattr(rep_mod, "MAX_TRIPLES", 1)
    await reporter.report("prod", Route(route.edges[:1], 1.0, 0), train(1668))
    assert len(data_queries) == n  # nothing new to read: the bound is not passed
    reporter._caches["prod"].sig.pop("urn:t2")
    await reporter.report("prod", route, train(1668))
    assert len(data_queries) > n and reporter._caches["prod"] is not cache  # started again


async def test_the_reporter_evaluates_all_again_when_it_lets_findings_go(monkeypatch):
    """#450: a request that passes the findings bound starts a new dict; the tracks whose findings
    the old dict held are evaluated again too, not looked up in the new one (a 500, KeyError)."""
    from urllib.parse import parse_qs

    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap import reporter as rep_mod
    from rinf_routing.models import NetworkLevel, Train
    from rinf_routing.tripletrail import TripleTrail

    net = Graph().parse(
        data=PREFIXES + "<urn:t1> era:wheelSetGauge 1435 . <urn:t2> era:wheelSetGauge 1668 .", format="turtle"
    )

    def fake(request: httpx.Request) -> httpx.Response:
        q = parse_qs(request.content.decode())["query"][0]
        if "builtAt" in q:
            at = {"at": {"type": "literal", "value": "2026-12-05T10:00:00Z"}}
            return httpx.Response(200, json={"head": {"vars": ["at"]}, "results": {"bindings": [at]}})
        if CURATED_Q in q or request.url.path == "/prod/query":
            return httpx.Response(200, json=NO_ROWS)
        return httpx.Response(200, text=net.query(q).graph.serialize(format="nt"))

    reporter = rep_mod.StopgapReporter(
        TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake))),
        (ROOT / "rules" / "rules.ttl").read_text(),
    )
    edges = [RouteEdge(f"e{t}", f"urn:t{t}", 0, 1, NetworkLevel.MICRO) for t in (1, 2)]
    train = Train(
        id="t",
        label="t",
        vehicles=[{"id": "v", "label": "V", "values": {"wheelSetGauge": 1435}}],
        groups=[{"vehicle": "v"}],
    )
    rules = len(reporter.evaluator.rules)
    monkeypatch.setattr(rep_mod, "MAX_FINDINGS", rules + rules // 2)  # room for one track
    await reporter.report("prod", Route(edges[:1], 1.0, 0), train)
    out = await reporter.report("prod", Route(edges, 1.0, 0), train)  # urn:t1 kept, urn:t2 passes the bound
    gauge = {t: next(f.result.value for f in out[t][t] if f.key == "wheelSetGauge") for t in ("urn:t1", "urn:t2")}
    assert gauge == {"urn:t1": "pass", "urn:t2": "fail"}
    assert len(reporter._caches["prod"].found) == 2


async def test_reporter_reads_every_track_of_a_section():
    from urllib.parse import parse_qs

    import httpx

    from rinf_routing.config import Settings
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap.reporter import StopgapReporter
    from rinf_routing.models import NetworkLevel, Train
    from rinf_routing.tripletrail import TripleTrail

    net = Graph().parse(
        data=PREFIXES
        + """PREFIX rr: <http://w3id.org/rinf-routing/ns#>
        <urn:e1> a rr:Edge ; rr:source "A" ; rr:target "B" ; rr:level "sol" ; rr:track <urn:t1> .
        <urn:e2> a rr:Edge ; rr:source "A" ; rr:target "B" ; rr:level "sol" ; rr:track <urn:t2> .
        <urn:e3> a rr:Edge ; rr:source "B" ; rr:target "C" ; rr:level "sol" ; rr:track <urn:t3> .
        <urn:t1> era:wheelSetGauge 1668 . <urn:t2> era:wheelSetGauge 1435 . <urn:t3> era:wheelSetGauge 1435 .""",
        format="turtle",
    )

    def fake(request: httpx.Request) -> httpx.Response:
        q = parse_qs(request.content.decode())["query"][0]
        if CURATED_Q in q:
            return httpx.Response(200, json=NO_ROWS)
        res = net.query(q)
        if res.type == "CONSTRUCT":
            return httpx.Response(200, text=res.graph.serialize(format="nt"))
        rows = [{str(v): {"value": str(b[v])} for v in res.vars if b[v] is not None} for b in res]
        return httpx.Response(200, json={"results": {"bindings": rows}})

    tt = TripleTrail(Settings(), httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    reporter = StopgapReporter(tt, (ROOT / "rules" / "rules.ttl").read_text())
    sol = NetworkLevel.SECTION_OF_LINE
    route = Route([RouteEdge("e1", "urn:t1", 0, 1, sol), RouteEdge("e3", "urn:t3", 1, 2, sol)], 2.0, 5)
    train = Train(
        id="t",
        label="t",
        vehicles=[{"id": "v", "label": "L", "values": {"wheelSetGauge": 1435}}],
        groups=[{"vehicle": "v"}],
    )
    out = await reporter.report("prod", route, train)
    assert sorted(out["urn:t1"]) == ["urn:t1", "urn:t2"] and list(out["urn:t3"]) == ["urn:t3"]
    gauge = {t: next(f.result.value for f in fs if f.key == "wheelSetGauge") for t, fs in out["urn:t1"].items()}
    assert gauge == {"urn:t1": "fail", "urn:t2": "pass"}


async def test_reporter_without_any_track_asks_nothing():
    from rinf_routing.engine import Route, RouteEdge
    from rinf_routing.engine.stopgap.reporter import StopgapReporter
    from rinf_routing.models import NetworkLevel, Train

    class NoCalls:
        async def construct(self, *a, **k):
            raise AssertionError("no query for a route without tracks")

    reporter = StopgapReporter(NoCalls(), (ROOT / "rules" / "rules.ttl").read_text())
    train = Train(id="t", label="t", vehicles=[{"id": "v", "label": "L", "values": {}}], groups=[{"vehicle": "v"}])
    route = Route([RouteEdge("x", "op A#dep", 0, 0, NetworkLevel.CONNECTOR)], 0.0, 5)
    assert await reporter.report("prod", route, train) == {"op A#dep": {}}


def test_a_deceleration_of_zero_is_the_trains_fault():
    """#75 review: the request's value, a 422 in /api/journeys, not a broken rule."""
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    with pytest.raises(TrainValueError):
        _run("brakingDeceleration", "<urn:track> era:maximumBrakingDistance 1000 .", {"brakingDeceleration": 0})


def test_tracks_with_the_same_rule_data_share_a_signature():
    from rdflib import URIRef

    from rinf_routing.engine.stopgap.reporter import _signature

    data = Graph().parse(
        data=PREFIXES
        + """<urn:a> era:wheelSetGauge 1435 ; era:contactLineSystem <urn:ca> . <urn:ca> era:maxTrainCurrent 1000 .
        <urn:b> era:wheelSetGauge 1435 ; era:contactLineSystem <urn:cb> . <urn:cb> era:maxTrainCurrent 1000 .
        <urn:c> era:wheelSetGauge 1435 ; era:contactLineSystem <urn:cc> . <urn:cc> era:maxTrainCurrent 800 .
        <urn:d> era:wheelSetGauge 1435 ; era:contactLineSystem <urn:cd> . <urn:cd> era:maxTrainCurrent 1000 .
        <urn:tun> era:isPartOf <urn:d> ; era:rollingStockFireCategory <urn:20> .""",
        format="turtle",
    )
    sig = {t: _signature(data, URIRef(f"urn:{t}")) for t in "abcd"}
    assert sig["a"] == sig["b"]  # other contact line node, same values
    assert sig["a"] != sig["c"]  # another current
    assert sig["a"] != sig["d"]  # a tunnel linked to the track


def test_a_rule_whose_scope_selects_no_vehicle_is_not_applicable():
    """#115, ADR 0004: a diesel train (no raised pantograph) and the contact line rules."""
    diesel = Vehicle(id="d", label="Diesel", values={"maxTrainCurrent": 0, "trainLength": 20})
    train = Train(id="t", label="T", vehicles=[diesel], groups=[VehicleGroup(vehicle="d", count=1)])
    rules = [r for r in ALL if r.key in ("maxTrainCurrent", "trainLength")]
    combined = combine(rules, train)
    assert {v.key: v.applicable for v in combined.values} == {"maxTrainCurrent": False, "trainLength": True}
    data = Graph().parse(data=PREFIXES + "<urn:track> era:contactLineSystem [ era:maxTrainCurrent 1000 ] .")
    by_key = {f.key: f for f in Evaluator(RULES, rules).evaluate(data, "urn:track", combined)}
    assert by_key["maxTrainCurrent"].result is RuleResult.NOT_APPLICABLE
    assert "has no vehicle this rule is about" in by_key["maxTrainCurrent"].message
    # in scope: checked; the track has no freight length limit, which RINF does not require everywhere
    assert by_key["trainLength"].result is RuleResult.NOT_APPLICABLE
    assert "RINF publishes no freight length limit here" in by_key["trainLength"].message


def test_no_contact_line_is_the_reason_a_contact_line_rule_does_not_apply():
    """#142 (architect): a track stated as not electrified, not missing data."""
    none = "http://data.europa.eu/949/concepts/contact-line-systems/40"
    track = f"<urn:track> era:contactLineSystem <urn:cls> . <urn:cls> era:contactLineSystemType <{none}> ."
    f = _run("maxTrainCurrent", track, {"maxTrainCurrent": 800, "energySupplySystem": ["urn:ac"]})
    assert f.result is RuleResult.NOT_APPLICABLE and "No contact line" in f.message
    missing = _run("maxTrainCurrent", "<urn:track> era:trackId '1' .", {"maxTrainCurrent": 800})
    assert missing.result is RuleResult.UNKNOWN and "No contact line" not in missing.message


@pytest.mark.parametrize(
    ("key", "track", "train", "constraint", "values"),
    [
        (
            "wheelSetGauge",
            "<urn:track> era:wheelSetGauge <urn:g1435> .",
            {"wheelSetGauge": ["urn:g1668"]},
            "one_of",
            ["urn:g1435"],
        ),
        (
            "maxTrainCurrent",
            "<urn:track> era:contactLineSystem [ era:maxTrainCurrent 1000 ] .",
            {"maxTrainCurrent": 1500},
            "at_most",
            ["1000"],
        ),
        (
            "currentLimitation",
            "<urn:track> era:contactLineSystem [ era:currentLimitationRequired true ] .",
            {"currentLimitation": False},
            "equipped",
            [],
        ),
    ],
)
def test_a_fail_says_what_would_pass(key, track, train, constraint, values):
    """#138: the evaluator names the train values that would pass the track."""
    f = _run(key, track, train)
    assert f.result is RuleResult.FAIL, f.message
    assert (f.passes_with.constraint, f.passes_with.values) == (constraint, values)
    assert _run(key, track, {}).passes_with is None  # not failed: nothing to say


def test_messages_name_the_vehicles_by_label_and_set_by_keeps_the_ids():
    """#153: "set by Electric locomotive 25 kV", not "set by loco-e25"."""
    rules = [r for r in ALL if r.key == "minWheelDiameter"]
    data = Graph().parse(data=PREFIXES + "<urn:track> era:minimumWheelDiameter 900 .", format="turtle")
    train = CombinedTrain(train="t", values=[CombinedValue(key="minWheelDiameter", value=840, set_by=["loco-e25"])])
    f = Evaluator(RULES, rules).evaluate(data, "urn:track", train, vehicles={"loco-e25": "Electric locomotive 25 kV"})[
        0
    ]
    assert f.set_by == ["loco-e25"]
    assert "Electric locomotive 25 kV" in f.message and "loco-e25" not in f.message


def _gauge_fail(set_by: list[str], kinds: dict) -> list:
    """The wheelSetGauge fail case, its train value set by ``set_by``; its mitigations."""
    data = Graph().parse(
        data=PREFIXES + "<urn:track> era:wheelSetGauge <http://data.europa.eu/949/concepts/nominal-track-gauges/30> .",
        format="turtle",
    )
    train = CombinedTrain(
        train="t",
        values=[
            CombinedValue(
                key="wheelSetGauge", value=["http://data.europa.eu/949/concepts/nominal-track-gauges/40"], set_by=set_by
            )
        ],
    )
    rules = [r for r in ALL if r.key == "wheelSetGauge"]
    (f,) = Evaluator(RULES, rules).evaluate(data, "urn:track", train, kinds=kinds)
    assert f.result is RuleResult.FAIL
    return f.mitigation


def test_a_fail_set_only_by_traction_suggests_a_traction_change_first():
    """#212: a value set only by traction groups points to a traction change (staged search)."""
    traction, load = frozenset({GroupKind.TRACTION}), frozenset({GroupKind.LOAD})
    assert _gauge_fail(["loco"], {"loco": traction, "wagon": load}) == [
        Mitigation.TRACTION_CHANGE,
        Mitigation.OTHER_ROUTE,
        Mitigation.TRANSLOADING,
    ]
    # set only by load groups: transloading first (the rule lists it second)
    assert _gauge_fail(["wagon"], {"loco": traction, "wagon": load}) == [
        Mitigation.TRANSLOADING,
        Mitigation.OTHER_ROUTE,
    ]
    # both kinds, a vehicle in both, or no group known: the rule's own mitigations
    own = [Mitigation.OTHER_ROUTE, Mitigation.TRANSLOADING]
    assert _gauge_fail(["loco", "wagon"], {"loco": traction, "wagon": load}) == own
    assert _gauge_fail(["loco"], {"loco": traction | load}) == own
    assert _gauge_fail(["loco"], {}) == own
    assert _gauge_fail([], {"loco": traction}) == own


def test_group_kinds_per_vehicle():
    train = Train(
        id="t",
        label="t",
        vehicles=[],
        groups=[
            VehicleGroup(vehicle="loco", kind=GroupKind.TRACTION),
            VehicleGroup(vehicle="wagon", count=10),
            VehicleGroup(vehicle="loco", kind=GroupKind.LOAD),
        ],
    )
    assert group_kinds(train) == {
        "loco": frozenset({GroupKind.TRACTION, GroupKind.LOAD}),
        "wagon": frozenset({GroupKind.LOAD}),
    }


def test_a_passenger_train_is_not_concerned_by_the_freight_length():
    """rinf-atlas#161 (architect): rr:notApplicableWhen on the input service; TripleTrail gets
    nothing for the rule either, and an empty service keeps the rule."""
    from rinf_routing.engine.stopgap.profiles import profile
    from rinf_routing.network.rule_data import vehicle_paths

    passenger = "http://w3id.org/rinf-routing/ns#PassengerService"
    f = _run(
        "trainLength", "<urn:track> era:maxPermittedTrainLength 400 .", {"trainLength": 600, "service": [passenger]}
    )
    assert f.result is RuleResult.NOT_APPLICABLE and f.set_by == []
    assert "It is a passenger train, so the rule does not apply" in f.message
    paths = vehicle_paths((ROOT / "rules" / "rules.ttl").read_text())
    length = "http://data.europa.eu/949/lengthOfVehicle"
    assert not [t for t in profile({"trainLength": 600, "service": [passenger]}, paths).triples if length in t]
    assert [t for t in profile({"trainLength": 600}, paths).triples if length in t]
    bad = _run("trainLength", "<urn:track> era:maxPermittedTrainLength 400 .", {"trainLength": 600})
    assert bad.result is RuleResult.FAIL
    assert bad.mitigation[:2] == [Mitigation.OTHER_ROUTE, Mitigation.SPECIAL_PERMISSION]
    assert "needs a special permission" in bad.message


def test_the_braking_estimate_says_its_distance_and_the_speed_that_fits():
    """rinf-atlas#164: a pass is compatible on this estimate, a failure names the speed at
    which the train meets the track's distance."""
    ok = _run(
        "brakingDeceleration",
        "<urn:track> era:maximumBrakingDistance 1100 ; era:maximumPermittedSpeed 160 .",
        {"brakingDeceleration": 1.0},
    )
    assert ok.result is RuleResult.PASS
    assert "1077 m (2 s response time): compatible on this estimate" in ok.message
    bad = _run(
        "brakingDeceleration",
        '<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 ; era:gradientProfile "-10.0(+1.0)" .',
        {"brakingDeceleration": 1.0, "brakeResponseTime": 3},
    )
    assert bad.result is RuleResult.FAIL
    # a' = 1 - 0.0981; v = 3.6·a'(√(t² + 2d/a') - t) = 143.5 km/h
    assert "(3 s response time, 10 mm/m gradient). It meets the 1000 m at up to 143 km/h." in bad.message


def test_a_negative_brake_response_time_is_the_trains_fault():
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    with pytest.raises(TrainValueError):
        _run(
            "brakingDeceleration",
            "<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 .",
            {"brakingDeceleration": 1.0, "brakeResponseTime": -1},
        )


@pytest.mark.parametrize(
    ("loco", "wagon", "category", "derogable", "set_by", "note"),
    [
        ({"magneticBrakePrevention": False}, {}, "technical", False, ["loco"], False),
        # operational: set by the brake rule's own value (both vehicles state theirs)
        ({"magneticBrakePrevention": True}, {}, "operational", False, ["loco", "wagon"], False),
        ({}, {}, "operational", False, ["loco", "wagon"], True),
        # the wagon has no magnetic brake: its "cannot switch off" does not count
        (
            {"magneticBrakePrevention": True},
            {"magneticBrakePrevention": False},
            "operational",
            False,
            ["loco", "wagon"],
            False,
        ),
    ],
)
def test_a_brake_the_train_cannot_switch_off_fails_technically(loco, wagon, category, derogable, set_by, note):
    """rinf-atlas#156: magnetic brake used where the track forbids it is operational when the
    vehicles can switch it off, technical (level E) when a fitted one cannot."""
    service = "http://w3id.org/rinf-routing/ns#BrakeService"
    fitted = Vehicle(id="loco", label="Loco", values={"magneticBrake": [service], **loco})
    plain = Vehicle(
        id="wagon", label="Wagon", values={"magneticBrake": ["http://w3id.org/rinf-routing/ns#BrakeNotFitted"], **wagon}
    )
    train = Train(
        id="t",
        label="T",
        vehicles=[fitted, plain],
        groups=[VehicleGroup(vehicle="loco", count=1), VehicleGroup(vehicle="wagon", count=1)],
    )
    rules = [r for r in ALL if r.key == "magneticBrake"]
    data = Graph().parse(
        data=PREFIXES + "<urn:track> era:magneticBraking <http://data.europa.eu/949/concepts/magnetic-braking/50> .",
        format="turtle",
    )
    f = Evaluator(RULES, rules).evaluate(data, "urn:track", combine(ALL, train))[0]
    assert f.result is RuleResult.FAIL
    assert (f.category.value, f.derogable, f.set_by) == (category, derogable, set_by)
    assert ("Brake isolation not stated" in f.message) is note
    assert level_of([f]) is (Level.E if category == "technical" else Level.C)


def test_a_specific_check_turns_a_pass_into_unknown():
    """rinf-atlas#162 (architect): rr:checkPath; the values match but the infrastructure manager
    asks for a specific check, so B with the mitigation specific_check, not missing data."""
    ga = "http://data.europa.eu/949/concepts/gaugings/10"
    f = _run(
        "gaugingProfile",
        f'<urn:track> era:gaugingProfile <{ga}> ; era:gaugingCheckLocation "12.000" .',
        {"gaugingProfile": [ga]},
    )
    assert f.result is RuleResult.UNKNOWN and f.mitigation == [Mitigation.SPECIFIC_CHECK]
    assert f.message.startswith("Specific check needed: the infrastructure manager names gauging check locations")
    assert "12.000" in f.message
    plain = _run("gaugingProfile", f"<urn:track> era:gaugingProfile <{ga}> .", {"gaugingProfile": [ga]})
    assert plain.result is RuleResult.PASS


def test_a_specific_check_leaves_a_failure_and_ignores_placeholders():
    td = "http://data.europa.eu/949/concepts/train-detection/"
    chk = "http://data.europa.eu/949/concepts/train-detection-specific-checks/"
    track = "<urn:track> era:trainDetectionSystem <urn:tds> . <urn:tds> era:trainDetectionSystemType <{t}> ; era:trainDetectionSystemSpecificCheck <{c}> ."
    ok = _run(
        "trainDetectionSystemType",
        track.format(t=td + "20", c=chk + "NotApplicable"),
        {"trainDetectionSystemType": [td + "20"]},
    )
    assert ok.result is RuleResult.PASS
    check = _run(
        "trainDetectionSystemType",
        track.format(t=td + "20", c=chk + "DE_TC_140"),
        {"trainDetectionSystemType": [td + "20"]},
    )
    assert check.result is RuleResult.UNKNOWN and check.mitigation == [Mitigation.SPECIFIC_CHECK]
    bad = _run(
        "trainDetectionSystemType",
        track.format(t=td + "20", c=chk + "DE_TC_140"),
        {"trainDetectionSystemType": [td + "30"]},
    )
    assert bad.result is RuleResult.FAIL and Mitigation.SPECIFIC_CHECK not in bad.mitigation


def test_braking_requirements_false_ask_for_nothing():
    f = _run(
        "brakingDeceleration",
        "<urn:track> era:maximumBrakingDistance 1100 ; era:maximumPermittedSpeed 160 ; era:hasAdditionalBrakingInformation false .",
        {"brakingDeceleration": 1.0},
    )
    assert f.result is RuleResult.PASS


@pytest.mark.parametrize(
    ("train", "track", "note"),
    [
        ({"axleLoad": 20}, "lclc:90", True),
        ({"axleLoad": 25}, "lclc:90", True),
        ({"axleLoad": 20, "massPerMetre": 6.4}, "lclc:90", False),
        ({"axleLoad": 20}, None, False),  # unknown: nothing to call an estimate
    ],
)
def test_axle_load_alone_is_an_estimate(train, track, note):
    """rinf-atlas#166: EN 15528 needs the mass per metre too, so axle load alone says so."""
    lc = f"<urn:lc> era:loadCapabilityLineCategory {track} ; era:loadCapabilitySpeed 100 ." if track else ""
    f = _run("axleLoad", f"<urn:track> era:trackLoadCapability <urn:lc> . {lc}", train)
    assert ("only an estimate" in f.message) is note, f.message


def test_the_declared_stopping_distance_comes_before_the_estimate():
    """#316 (architect): the declared emergency stopping distance (ERATV 4.7.5) is one point, at
    the train's maximum speed. At that speed on the level it decides; from a lower speed a pass is
    safe and a fail unproven (unknown); the mean deceleration is the fallback only without it."""
    track = "<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 ."
    train = {"maxSpeed": 160, "brakingDeceleration": 0.5}
    ok = _run("brakingDeceleration", track, {**train, "emergencyStoppingDistance": 950})
    assert ok.result is RuleResult.PASS
    assert "Declared emergency stopping distance from 160 km/h: 950 m: compatible." in ok.message
    bad = _run("brakingDeceleration", track, {**train, "brakingDeceleration": 2, "emergencyStoppingDistance": 1100})
    assert bad.result is RuleResult.FAIL and "1100 m, over the track's 1000 m." in bad.message
    # a 200 km/h train on a 120 km/h line: 950 m from 200 km/h is less from 120 km/h, a safe pass
    slow = "<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 120 ."
    fast = {"maxSpeed": 200, "emergencyStoppingDistance": 950}
    low = _run("brakingDeceleration", slow, fast)
    assert low.result is RuleResult.PASS and "so less from 120 km/h: compatible." in low.message
    # ... but over the track's distance it proves nothing: unknown, and it says why
    short = "<urn:track> era:maximumBrakingDistance 500 ; era:maximumPermittedSpeed 120 ."
    unk = _run("brakingDeceleration", short, fast)
    assert unk.result is RuleResult.UNKNOWN
    assert "the stopping distance is not given for that speed" in unk.message
    # on a gradient: an estimate from the deceleration that gives D, a pass only
    grad = '<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 ; era:gradientProfile "-10.0(+1.0)" .'
    est = _run("brakingDeceleration", grad, {"maxSpeed": 160, "emergencyStoppingDistance": 800})
    assert est.result is RuleResult.PASS and "compatible on this estimate" in est.message
    steep = _run("brakingDeceleration", grad, {"maxSpeed": 160, "emergencyStoppingDistance": 990})
    assert steep.result is RuleResult.UNKNOWN and "10 mm/m gradient" in steep.message
    # without a maximum speed the declared distance says nothing: the deceleration counts
    dec = _run("brakingDeceleration", track, {"emergencyStoppingDistance": 950, "brakingDeceleration": 1.0})
    assert dec.result is RuleResult.FAIL and "at a mean deceleration of 1 m/s²" in dec.message
    # neither: not checked
    none = _run("brakingDeceleration", track, {"emergencyStoppingDistance": 950})
    assert none.result is RuleResult.NOT_CHECKED


def test_an_entered_stopping_distance_comes_first():
    """#349 (architect): the operator's own stopping distance and the speed it is from replace the
    declared one, with the same conditions, and only where the train runs at that speed or
    slower; a fail is operational and names the entered value and who entered it."""
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    track = "<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 ."
    train = {"maxSpeed": 160, "emergencyStoppingDistance": 950}
    bad = _run("brakingDeceleration", track, {**train, "stoppingDistance": 1100, "stoppingDistanceSpeed": 160})
    assert bad.result is RuleResult.FAIL and bad.category is RuleCategory.OPERATIONAL
    assert "Entered stopping distance from 160 km/h: 1100 m, over the track's 1000 m." in bad.message
    assert bad.train_value == "1100 m from 160 km/h" and bad.set_by == ["Loco 1"]
    ok = _run("brakingDeceleration", track, {**train, "stoppingDistance": 900, "stoppingDistanceSpeed": 200})
    assert ok.result is RuleResult.PASS and "so less from 160 km/h" in ok.message
    low = _run("brakingDeceleration", track, {**train, "stoppingDistance": 500, "stoppingDistanceSpeed": 100})
    assert low.result is RuleResult.UNKNOWN and "runs up to 160 km/h here" in low.message
    # the declared one counts again without an entered value
    assert _run("brakingDeceleration", track, train).result is RuleResult.PASS
    with pytest.raises(TrainValueError, match="needs both"):
        _run("brakingDeceleration", track, {**train, "stoppingDistance": 900})


def test_a_declared_distance_shorter_than_the_response_is_the_trains_fault():
    from rinf_routing.engine.stopgap.reporter import TrainValueError

    with pytest.raises(TrainValueError):
        _run(
            "brakingDeceleration",
            '<urn:track> era:maximumBrakingDistance 1000 ; era:maximumPermittedSpeed 160 ; era:gradientProfile "-5.0(+1.0)" .',
            {"emergencyStoppingDistance": 50, "maxSpeed": 160},
        )


def test_the_declared_distance_counts_only_when_every_vehicle_has_one():
    """#316: a unit declares its own distance; a train counts the longest, and only when each
    vehicle declares one (a locomotive and wagons keep the estimate)."""
    from rinf_routing.train import combine

    rules = [r for r in ALL if r.key == "emergencyStoppingDistance"]
    emu = Vehicle(id="emu", label="EMU", values={"emergencyStoppingDistance": 950})
    emu2 = Vehicle(id="emu2", label="EMU 2", values={"emergencyStoppingDistance": 1020})
    wagon = Vehicle(id="wagon", label="Wagon", values={})
    two = Train(
        id="t", label="t", vehicles=[emu, emu2], groups=[VehicleGroup(vehicle="emu"), VehicleGroup(vehicle="emu2")]
    )
    assert combine(rules, two).values[0].value == 1020
    mixed = Train(
        id="t", label="t", vehicles=[emu, wagon], groups=[VehicleGroup(vehicle="emu"), VehicleGroup(vehicle="wagon")]
    )
    assert combine(rules, mixed).values[0].value is None


def test_snow_ice_and_hail_writes_a_boolean_for_tripletrail():
    """rinf-atlas#213: a nominal train may only run where the track says false, written as an
    xsd:boolean so it compares with RINF's value; a severe train gets nothing (any track)."""
    from rinf_routing.engine.stopgap.profiles import profile
    from rinf_routing.network.rule_data import vehicle_paths

    ice = "http://data.europa.eu/949/concepts/ice-conditions/"
    paths = vehicle_paths((ROOT / "rules" / "rules.ttl").read_text())
    path = "<http://data.europa.eu/949/snowIceHailConditions>"
    nominal = [t for t in profile({"snowIceHail": [ice + "S1"]}, paths).triples if path in t]
    assert len(nominal) == 1 and nominal[0].endswith('"false"^^<http://www.w3.org/2001/XMLSchema#boolean> .')
    assert not [t for t in profile({"snowIceHail": [ice + "Severe"]}, paths).triples if path in t]


@pytest.mark.parametrize(
    ("track", "line", "expect"),
    [
        ("lclc:90", "40", RuleResult.NOT_APPLICABLE),  # line category passes: it checked the axle load
        ("lclc:40", "120", RuleResult.NOT_APPLICABLE),  # line category fails: the same
        (None, "40", RuleResult.UNKNOWN),  # line category unknown: axle load still applies
        ("lclc:90", None, RuleResult.PASS),  # no line category: axle load alone
    ],
)
def test_axle_load_gives_way_where_the_line_category_is_judged(track, line, expect):
    """rinf-atlas#166 (architect): rr:notApplicableWhen [ rr:rule rule:lineCategory ]: axle load
    is not applicable only where the line category gives pass or fail; the profile writes
    nothing for axle load when the train has a line category, and the Reporter decides."""
    from rinf_routing.engine.stopgap.profiles import profile
    from rinf_routing.network.rule_data import vehicle_paths

    lclc = "http://data.europa.eu/949/concepts/load-capability-line-categories/"
    lc = f"<urn:lc> era:loadCapabilityLineCategory {track} ; era:loadCapabilitySpeed 100 ." if track else ""
    train = {"axleLoad": 20} | ({"lineCategory": [lclc + line]} if line else {})
    f = _run("axleLoad", f"<urn:track> era:trackLoadCapability <urn:lc> . {lc}", train)
    assert f.result is expect
    if expect is RuleResult.NOT_APPLICABLE:
        assert "The train's line category is checked instead" in f.message and f.set_by == []
    paths = vehicle_paths((ROOT / "rules" / "rules.ttl").read_text())
    axle = "http://data.europa.eu/949/staticAxleLoadNormalPayload"
    assert bool([t for t in profile(train, paths).triples if axle in t]) is (line is None)
