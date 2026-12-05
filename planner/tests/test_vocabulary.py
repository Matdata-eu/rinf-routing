"""The rr: vocabulary and its SHACL shapes (issue #20).

`ontology/rr-shapes.ttl` says what every rule in `rules/rules.ttl` must carry. These tests check
that the vocabulary parses, that the rule file conforms, and that a broken sample rule is
rejected for each missing or malformed annotation.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pyshacl import validate
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, SH

ROOT = Path(__file__).resolve().parents[2]
RR = Namespace("http://w3id.org/rinf-routing/ns#")

PREFIXES = """
PREFIX compat: <http://w3id.org/tripletrail/compat#>
PREFIX sh:     <http://www.w3.org/ns/shacl#>
PREFIX era:    <http://data.europa.eu/949/>
PREFIX rdfs:   <http://www.w3.org/2000/01/rdf-schema#>
PREFIX rr:     <http://w3id.org/rinf-routing/ns#>
PREFIX rule:   <http://w3id.org/rinf-routing/rules#>
"""

GOOD = """
rule:sample a compat:Rule ;
    rr:key "sample" ;
    rr:group "load" ;
    rr:paramGroup "Load"@en ;
    compat:vehiclePath era:axleLoad ;
    compat:edgePath era:lineCategory ;
    rr:category rr:Technical ; rr:derogable true ;
    rr:scope rr:AllVehicles ;
    rr:mitigation rr:ExceptionalTransport, rr:OtherRoute ;
    sh:message "The line category is {edge} and the train needs {vehicle}, set by {setBy}."@en ;
    rr:messageWhenMissing "RINF has no line category for {element}."@en .
"""


def _load(path: str) -> Graph:
    return Graph().parse(ROOT / path, format="turtle")


def _shapes() -> Graph:
    return _load("ontology/rr-shapes.ttl")


def _check(data: Graph) -> tuple[bool, Graph]:
    conforms, report, _ = validate(data, shacl_graph=_shapes(), ont_graph=_load("ontology/rr.ttl"))
    return conforms, report


def _sample(turtle: str = GOOD) -> Graph:
    return Graph().parse(data=PREFIXES + turtle, format="turtle")


def test_vocabulary_parses_and_defines_the_terms():
    g = _load("ontology/rr.ttl")
    for term in (
        "combineBy",
        "vehicleDefault",
        "lengthFrom",
        "category",
        "derogable",
        "scope",
        "mitigation",
        "messageWhenMissing",
        "key",
        "group",
        "paramGroup",
        "unit",
        "datatype",
        "withoutLabel",
    ):
        assert (RR[term], None, None) in g, term
    scopes = set(g.subjects(RDF.type, RR.Scope))
    assert scopes == {
        RR.AllVehicles,
        RR.TractionUnits,
        RR.LeadingCab,
        RR.RaisedPantographs,
        RR.TailVehicle,
        RR.WholeTrain,
    }
    for s in scopes | set(g.subjects(RDF.type, RR.Mitigation)) | set(g.subjects(RDF.type, RR.OutcomeLevel)):
        assert g.value(s, RDFS.label) is not None, s


def test_outcome_levels_are_described_in_order():
    g = _load("ontology/rr.ttl")
    levels = sorted(g.subjects(RDF.type, RR.OutcomeLevel), key=lambda s: int(g.value(s, RR.rank)))
    assert [str(g.value(s, RR.code)) for s in levels] == ["A", "B", "C", "D", "E"]
    for s in levels:
        assert g.value(s, RR.appliesWhen) is not None
        assert g.value(s, RR.nextStep) is not None


def test_mitigations_have_a_unique_rank():
    g = _load("ontology/rr.ttl")
    ranks = [int(g.value(m, RR.rank)) for m in g.subjects(RDF.type, RR.Mitigation)]
    assert len(ranks) == 8 and len(set(ranks)) == len(ranks)


def test_rule_file_conforms():
    conforms, report = _check(_load("rules/rules.ttl"))
    assert conforms, report.serialize(format="turtle")


def test_sample_rule_conforms():
    conforms, report = _check(_sample())
    assert conforms, report.serialize(format="turtle")


def _broken(old: str, new: str) -> Graph:
    assert old in GOOD
    return _sample(GOOD.replace(old, new))


@pytest.mark.parametrize(
    ("old", "new", "path"),
    [
        ('rr:key "sample" ;', "", RR.key),
        ("rr:category rr:Technical ;", "rr:category rr:Fast ;", RR.category),
        ("rr:category rr:Technical ;", "", RR.category),
        ("rr:derogable true ;", "", RR.derogable),
        ("rr:derogable true ;", 'rr:derogable "yes" ;', RR.derogable),
        ("rr:scope rr:AllVehicles ;", "rr:scope rr:Locomotive ;", RR.scope),
        ("rr:mitigation rr:ExceptionalTransport, rr:OtherRoute ;", "", RR.mitigation),
        ('rr:group "load" ;', 'rr:group "weight" ;', RR.group),
        ('set by {setBy}."@en', 'set by {wagon}."@en', SH.message),
        ('{vehicle}, set by {setBy}."@en', '{vehicle}."', SH.message),
        ("rr:scope rr:AllVehicles ;", "rr:scope rr:AllVehicles ; rr:combineBy rr:Average ;", RR.combineBy),
        ("rr:scope rr:AllVehicles ;", "rr:scope rr:AllVehicles ; rr:combineBy rr:PantographSpacing ;", RR.lengthFrom),
        ('"RINF has no line category for {element}."@en', '"Geen lijncategorie."@nl', RR.messageWhenMissing),
    ],
)
def test_broken_rule_is_rejected(old, new, path):
    conforms, report = _check(_broken(old, new))
    assert not conforms
    paths = set(report.objects(None, SH.resultPath))
    assert path in paths, report.serialize(format="turtle")


def test_operational_rule_needs_no_derogable_flag():
    g = _broken("rr:category rr:Technical ; rr:derogable true ;", "rr:category rr:Operational ;")
    conforms, report = _check(g)
    assert conforms, report.serialize(format="turtle")


def test_operational_rule_cannot_be_derogable():
    g = _broken("rr:category rr:Technical ;", "rr:category rr:Operational ;")
    conforms, _ = _check(g)
    assert not conforms


def test_messages_allow_translations():
    g = _sample()
    rule = URIRef("http://w3id.org/rinf-routing/rules#sample")
    g.add((rule, SH.message, Literal("Het spoor is {edge} en de trein vraagt {vehicle}.", lang="nl")))
    conforms, report = _check(g)
    assert conforms, report.serialize(format="turtle")


def test_spacing_rule_with_length_conforms():
    g = _broken(
        "rr:scope rr:AllVehicles ;",
        'rr:scope rr:RaisedPantographs ; rr:combineBy rr:PantographSpacing ; rr:lengthFrom "trainLength" ;',
    )
    conforms, report = _check(g)
    assert conforms, report.serialize(format="turtle")
