"""Every rule has its four test cases (docs/qa/README.md, "Rule tests"; issue #21).

The cases in rules/tests/<key>.yaml are data: a Turtle track and a train per result. This test
checks they are complete and well formed, and that each rule's messages render with both
values. The evaluator (#22) runs them and checks each result.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from rdflib import Graph, Literal, Namespace
from rdflib.namespace import RDF, SH

ROOT = Path(__file__).resolve().parents[2]
COMPAT = Namespace("http://w3id.org/tripletrail/compat#")
RR = Namespace("http://w3id.org/rinf-routing/ns#")
TRACK_PREFIXES = """PREFIX era: <http://data.europa.eu/949/>
PREFIX lclc: <http://data.europa.eu/949/concepts/load-capability-line-categories/>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
RESULTS = {"pass", "fail", "unknown", "not_checked"}

RULES = Graph().parse(ROOT / "rules" / "rules.ttl", format="turtle")
INPUTS = {str(RULES.value(r, RR.key)) for r in RULES.subjects(RDF.type, RR.Input)}
KEYS = sorted(str(RULES.value(r, RR.key)) for r in RULES.subjects(RDF.type, COMPAT.Rule))


def _rule(key: str):
    return next(r for r in RULES.subjects(RDF.type, COMPAT.Rule) if str(RULES.value(r, RR.key)) == key)


def test_every_case_file_names_a_rule():
    files = {p.stem for p in (ROOT / "rules" / "tests").glob("*.yaml")}
    assert files == set(KEYS)


def _never_fails(rule) -> bool:
    options = list(RULES.objects(rule, RR.option))
    every = {x for o in options for p in (RR.matches, RR.maybe) for x in RULES.objects(o, p)}
    return bool(options) and all(
        RULES.value(o, RR.anyTrack) is not None
        or {x for p in (RR.matches, RR.maybe) for x in RULES.objects(o, p)} >= every
        for o in options
    )


@pytest.mark.parametrize("key", KEYS)
def test_four_cases(key):
    doc = yaml.safe_load((ROOT / "rules" / "tests" / f"{key}.yaml").read_text())
    assert doc["rule"] == key
    # a rule whose missing track value is not applicable (rr:whenMissing) shows that instead of unknown
    want = RESULTS
    if RULES.value(_rule(key), RR.whenMissing) == RR.NotApplicable:
        want = (RESULTS - {"unknown"}) | {"not_applicable"}
    if RULES.value(_rule(key), RR.checkOnly) is not None or _never_fails(_rule(key)):  # never fails (#212, #214)
        want = want - {"fail"}
    assert {c["expect"] for c in doc["cases"]} >= want
    for c in doc["cases"]:
        track = Graph().parse(data=TRACK_PREFIXES + c["track"], format="turtle")
        assert len(track) > 0, c
        # a rule with rr:noneFrom also reads the train's value for that rule (power supply)
        others = {str(RULES.value(r, RR.key)) for r in RULES.objects(_rule(key), RR.noneFrom)}
        # and a rule with rr:anyOf the values of its alternatives (ETCS or class B)
        group = RULES.value(_rule(key), RR.anyOf)
        others |= {str(RULES.value(r, RR.key)) for r in RULES.subjects(RR.anyOf, group)} if group else set()
        assert set(c["train"]) <= {key, *INPUTS} | others, c
        # a braking distance can run on the declared stopping distance alone (rr:declaredFrom, #316)
        own = [key] + [
            str(RULES.value(i, RR.key))
            for b in RULES.objects(_rule(key), RR.brakingDistance)
            for p in (RR.declaredFrom, RR.stoppingDistanceFrom)
            for i in RULES.objects(b, p)
        ]
        if c["expect"] == "not_checked":
            assert not c["train"].get(key)
        else:
            assert any(c["train"].get(k) not in (None, [], "") for k in own), c


@pytest.mark.parametrize("key", KEYS)
def test_messages_render_with_both_values(key):
    rule = _rule(key)
    values = {"edge": "EDGE", "vehicle": "TRAIN", "setBy": "Wagon 12", "element": "track 1"}
    msg = next(m for m in RULES.objects(rule, SH.message) if m.language == "en")
    text = str(msg).format_map(values)
    yes_no = (
        all(isinstance(m, Literal) for o in RULES.objects(rule, RR.option) for m in RULES.objects(o, RR.matches))
        and (rule, RR.option, None) in RULES
    )
    if (rule, RR.requires, None) in RULES:  # equipment: yes or no, the sentence says which
        assert "Wagon 12" in text
    elif yes_no:  # a yes/no track value (severe weather, #213): the sentence says which
        assert "TRAIN" in text and "Wagon 12" in text
    elif (rule, RR.brakingDistance, None) in RULES:
        # the train's side is a deceleration or a declared distance: the estimate's note names it (#316)
        assert "EDGE" in text
    else:
        assert "EDGE" in text and "TRAIN" in text
    missing = next(m for m in RULES.objects(rule, RR.messageWhenMissing) if m.language == "en")
    assert "{" not in str(missing).format_map(values)


def test_a_record_rule_takes_its_kind_from_its_field_without_a_key():
    from rinf_routing.rules import parse_rules

    rule = next(r for r in parse_rules(RULES) if r.key == "raisedPantographs")
    assert (rule.constraint, rule.kind, rule.combine_by, rule.vehicle_default) == ("minInclusive", "number", "sum", 1.0)
