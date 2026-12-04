"""Every rule has its four test cases (docs/qa/README.md, "Rule tests"; issue #21).

The cases in rules/tests/<key>.yaml are data: a Turtle track and a train per result. This test
checks they are complete and well formed, and that each rule's messages render with both
values. The evaluator (#22) runs them and checks each result.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from rdflib import Graph, Namespace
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
KEYS = sorted(str(RULES.value(r, RR.key)) for r in RULES.subjects(RDF.type, COMPAT.Rule))


def _rule(key: str):
    return next(r for r in RULES.subjects(RDF.type, COMPAT.Rule) if str(RULES.value(r, RR.key)) == key)


def test_every_case_file_names_a_rule():
    files = {p.stem for p in (ROOT / "rules" / "tests").glob("*.yaml")}
    assert files == set(KEYS)


@pytest.mark.parametrize("key", KEYS)
def test_four_cases(key):
    doc = yaml.safe_load((ROOT / "rules" / "tests" / f"{key}.yaml").read_text())
    assert doc["rule"] == key
    assert {c["expect"] for c in doc["cases"]} >= RESULTS
    for c in doc["cases"]:
        track = Graph().parse(data=TRACK_PREFIXES + c["track"], format="turtle")
        assert len(track) > 0, c
        assert set(c["train"]) <= {key}, c
        if c["expect"] == "not_checked":
            assert not c["train"]
        else:
            assert c["train"].get(key) not in (None, [], ""), c


@pytest.mark.parametrize("key", KEYS)
def test_messages_render_with_both_values(key):
    rule = _rule(key)
    values = {"edge": "EDGE", "vehicle": "TRAIN", "setBy": "Wagon 12", "element": "track 1"}
    msg = next(m for m in RULES.objects(rule, SH.message) if m.language == "en")
    text = str(msg).format_map(values)
    assert "EDGE" in text and "TRAIN" in text
    missing = next(m for m in RULES.objects(rule, RR.messageWhenMissing) if m.language == "en")
    assert "{" not in str(missing).format_map(values)


def test_tier_graphs():
    from rinf_routing.rules import parse_rules, tier_graph

    keys = {t: {r.key for r in parse_rules(tier_graph(RULES, t))} for t in (1, 2, 3, 4)}
    assert keys[1] == keys[2] == set(KEYS)
    assert "maxDeceleration" not in keys[3] and "axleLoad" in keys[3]  # operational, technical derogable
    assert "axleLoad" not in keys[4] and "wheelSetGauge" in keys[4]
    one = tier_graph(RULES, 1)
    assert all((r, COMPAT.whenMissing, COMPAT.Fail) in one for r in one.subjects(RDF.type, COMPAT.Rule))
    assert all((f, COMPAT.whenMissing, COMPAT.Fail) in one for f in one.objects(None, COMPAT.field))
    four = tier_graph(RULES, 4)
    assert not any(four.objects(None, COMPAT.field))  # axle load and line category dropped whole
    assert (None, None, None) in four and len(four) < len(RULES) == len(tier_graph(RULES, 2))
    with pytest.raises(ValueError):
        tier_graph(RULES, 5)
