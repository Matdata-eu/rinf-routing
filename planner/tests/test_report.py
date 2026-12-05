"""The candidate report (issue #24, ADR 0014): segments, levels and findings of a route."""

from __future__ import annotations

from rinf_routing.engine import Route, RouteEdge
from rinf_routing.journeys.report import SECTION_SUFFIX, finding_counts, leg
from rinf_routing.models import Finding, Level, NetworkLevel, RuleCategory, RuleResult

MICRO, SOL = NetworkLevel.MICRO, NetworkLevel.SECTION_OF_LINE


def f(key: str, result: str, cat: str = "technical", derogable: bool = False, infra: str | None = "x") -> Finding:
    return Finding(
        rule=f"urn:rule:{key}",
        key=key,
        result=RuleResult(result),
        category=RuleCategory(cat),
        derogable=derogable,
        message=f"{key} {result}.",
        infra_value=infra,
    )


OK = [f("gauge", "pass"), f("current", "pass")]
# one element per level: A, B (unknown), C (operational fail), D (derogable fail), E (fail)
FINDINGS = {
    "t:a1": {"t:a1": OK},
    "t:a2": {"t:a2": OK},
    "t:b": {"t:b": [f("gauge", "pass"), f("current", "unknown", infra=None)]},
    "t:c": {"t:c": [f("gauge", "pass"), f("decel", "fail", cat="operational")]},
    "t:d": {"t:d": [f("axle", "fail", derogable=True)]},
    "t:e": {"t:e": [f("gauge", "fail")]},
}


def edges(*elements: str, level: NetworkLevel = MICRO, country: str = "BE") -> list[RouteEdge]:
    return [RouteEdge(f"e{i}", el, float(i), float(i + 1), level, country=country) for i, el in enumerate(elements)]


def test_one_segment_per_level_and_the_route_takes_the_worst():
    route = Route(edges("t:a1", "t:a2", "t:b", "t:c", "t:d", "t:e"), 6.0, 2)
    out = leg(route, FINDINGS, "train-1")
    assert [s.level for s in out.segments] == [Level.A, Level.B, Level.C, Level.D, Level.E]
    a = out.segments[0]
    assert (a.from_km, a.to_km, a.elements, a.findings) == (0.0, 2.0, ["t:a1", "t:a2"], [])
    assert [x.key for x in out.segments[1].findings] == ["current"]  # pass results left out
    assert out.level is Level.E and out.train == "train-1" and out.length_km == 6.0
    assert [s.index for s in out.segments] == [0, 1, 2, 3, 4]
    assert [(c.level, c.count) for c in finding_counts([out])] == [(lvl, 1) for lvl in "ABCDE"]


def test_same_findings_merge_and_collect_elements():
    same = {e: {e: [f("current", "unknown", infra=None)]} for e in ("t:1", "t:2", "t:3")}
    out = leg(Route(edges("t:1", "t:2", "t:3"), 3.0, 2), same, "t")
    (seg,) = out.segments
    assert seg.level is Level.B and seg.elements == ["t:1", "t:2", "t:3"]
    assert seg.findings[0].elements == []  # findings name elements only when the reporter does


def test_a_new_country_starts_a_segment():
    route = Route(edges("t:a1") + edges("t:a2", country="NL"), 2.0, 1)
    assert [s.country for s in leg(route, FINDINGS, "t").segments] == ["BE", "NL"]


def test_a_section_of_line_takes_its_best_track():
    per_track = {"t:s1": {"t:s1": [f("gauge", "fail")], "t:s2": [f("current", "unknown", infra=None)]}}
    (seg,) = leg(Route(edges("t:s1", level=SOL), 1.0, 5), per_track, "t").segments
    assert seg.level is Level.B and seg.network_level is SOL
    assert [x.key for x in seg.findings] == ["current"]
    assert seg.findings[0].message.endswith(SECTION_SUFFIX) and seg.findings[0].elements == ["t:s1"]


def test_a_section_without_tracks_reads_as_itself():
    per = {"sol:1": {"sol:1": [f("gauge", "unknown", infra=None)]}}
    (seg,) = leg(Route(edges("sol:1", level=SOL), 1.0, 5), per, "t").segments
    assert seg.level is Level.B and not seg.findings[0].message.endswith(SECTION_SUFFIX)


def test_an_element_without_findings_is_level_a():
    (seg,) = leg(Route(edges("t:x"), 1.0, 5), {}, "t").segments
    assert seg.level is Level.A and seg.findings == []


def test_suggestions_say_what_would_raise_a_segment_and_to_which_level():
    """#138: per non-pass finding, the change that would lift it and the segment's level then."""
    from rinf_routing.models import PassCondition

    gauge = f("gauge", "fail").model_copy(
        update={"passes_with": PassCondition(constraint="one_of", values=["urn:1435"])}
    )
    findings = {
        "t:e": {"t:e": [gauge, f("current", "unknown", infra=None)]},
        "t:d": {"t:d": [f("axle", "fail", derogable=True), f("decel", "fail", cat="operational")]},
        "t:n": {"t:n": [f("etcs", "not_checked", infra=None)]},
        "t:a": {"t:a": OK},
    }
    out = leg(Route(edges("t:e", "t:d", "t:n", "t:a"), 4.0, 2), findings, "t")
    e, d, n, a = out.segments
    assert [(s.key, s.kind, s.level) for s in e.suggestions] == [
        ("gauge", "vehicle", Level.B),  # the unknown current remains
        ("current", "data", Level.E),
    ]
    assert e.suggestions[0].passes_with.values == ["urn:1435"] and e.suggestions[0].rule == "urn:rule:gauge"
    # a derogable technical fail asks for a derogation, not a vehicle change (ADR 0004)
    assert [(s.key, s.kind, s.level) for s in d.suggestions] == [
        ("axle", "derogation", Level.C),
        ("decel", "vehicle", Level.D),
    ]
    assert [(s.key, s.kind, s.level) for s in n.suggestions] == [("etcs", "vehicle", Level.A)]
    assert n.suggestions[0].passes_with is None and a.suggestions == []


def test_a_rule_that_does_not_apply_is_no_finding_of_the_segment():
    """#172 (FX-10): only fail, unknown and not checked reach segment.findings, so the Plans
    card never shows "does not apply" as a plan's reason; a not-applicable result alone does not
    split a segment either."""
    na = {"t:1": {"t:1": [f("currentLimitation", "not_applicable", cat="operational"), f("gauge", "pass")]}}
    na["t:2"] = {"t:2": [f("gauge", "pass")]}
    na["t:3"] = {
        "t:3": [f("currentLimitation", "not_applicable", cat="operational"), f("current", "unknown", infra=None)]
    }
    out = leg(Route(edges("t:1", "t:2", "t:3"), 3.0, 2), na, "t")
    assert [(s.elements, s.level, [x.key for x in s.findings]) for s in out.segments] == [
        (["t:1", "t:2"], Level.A, []),
        (["t:3"], Level.B, ["current"]),
    ]


class _GraphTT:
    """A TripleTrail stand-in that answers SELECT from an rdflib graph."""

    def __init__(self, ttl: str):
        from rdflib import Graph

        self.g = Graph().parse(data=ttl, format="turtle")
        self.queries = []

    async def select(self, dataset, query, timeout=None):
        self.queries.append(dataset)
        return [{str(k): str(v) for k, v in row.asdict().items()} for row in self.g.query(query)]


async def test_sections_of_tracks_and_sections_with_their_national_lines():
    """#211: hasPart (every country) or isPartOf (some), a section of line as its own element,
    a station track without section, the line number from era:nationalLine/era:lineId."""
    from pathlib import Path

    from rinf_routing.engine.stopgap.reporter import StopgapReporter

    ttl = """PREFIX era: <http://data.europa.eu/949/>
PREFIX x: <http://x/>
x:sol1 a era:SectionOfLine ; era:hasPart x:t1 ; era:nationalLine x:l1 .
x:t2 era:isPartOf x:sol2 .
x:sol2 a era:SectionOfLine ; era:nationalLine x:l2 .
x:sol3 a era:SectionOfLine .
x:op era:hasPart x:station .
x:l1 era:lineId "6343" . x:l2 era:lineId "035000-1" .
"""
    tt = _GraphTT(ttl)
    rules = (Path(__file__).resolve().parents[2] / "rules" / "rules.ttl").read_text()
    reporter = StopgapReporter(tt, rules)
    x = "http://x/"
    got = await reporter.sections("prod", [x + "t1", x + "t2", x + "sol3", x + "station", "urn:rr:link:prod:1"])
    assert got == {
        x + "t1": ([x + "sol1"], ["6343"]),
        x + "t2": ([x + "sol2"], ["035000-1"]),
        x + "sol3": ([x + "sol3"], []),
    }
    assert tt.queries == ["prod"]


def test_parse_nt_reads_what_rdflib_reads():
    """#285: the Reporter's own N-Triples reader gives the same graph as rdflib's parser."""
    from rdflib import Graph
    from rdflib.compare import isomorphic

    from rinf_routing.engine.stopgap.reporter import parse_nt

    text = (
        '<http://a/x> <http://a/p> "a \\"q\\" \\u00e9\\n"@fr .\n'
        '_:b1 <http://a/p> "1.5"^^<http://www.w3.org/2001/XMLSchema#decimal> .\n'
        "<http://a/x> <http://a/q> _:b1 .\n"
        '<http://a/x> <http://a/r> "<not an IRI> _:nor a node" .\n'
        "\n"
    )
    ours = Graph(store="SimpleMemory")
    parse_nt(text, ours)
    assert isomorphic(ours, Graph().parse(data=text, format="nt"))


async def test_a_section_takes_only_the_tracks_valid_on_the_plan_date():
    """#303: two versions of a section (RINF republishes a network) are no parallel tracks."""
    from pathlib import Path

    from rinf_routing.engine.stopgap.reporter import StopgapReporter

    ttl = """PREFIX rr: <http://w3id.org/rinf-routing/ns#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
<urn:e1> rr:level "sol" ; rr:source "a" ; rr:target "b" ; rr:track <urn:t-old> ;
    rr:validUntil "2098-12-31"^^xsd:date .
<urn:e2> rr:level "sol" ; rr:source "a" ; rr:target "b" ; rr:track <urn:t-new> ;
    rr:validFrom "2099-01-01"^^xsd:date .
<urn:e3> rr:level "sol" ; rr:source "a" ; rr:target "b" ; rr:track <urn:t-always> .
"""
    rules = (Path(__file__).resolve().parents[2] / "rules" / "rules.ttl").read_text()
    reporter = StopgapReporter(_GraphTT(ttl), rules)
    assert await reporter._section_tracks("prod", ["urn:t-new"], "2099-06-01") == {
        "urn:t-new": ["urn:t-always", "urn:t-new"]
    }
    assert await reporter._section_tracks("prod", ["urn:t-old"], "2026-12-05") == {
        "urn:t-old": ["urn:t-always", "urn:t-old"]
    }
    assert await reporter._section_tracks("prod", ["urn:t-old"]) == {
        "urn:t-old": ["urn:t-always", "urn:t-new", "urn:t-old"]
    }


def test_the_values_union_workaround_can_be_switched_off(monkeypatch):
    """tripletrail#987 (#433): one CONSTRUCT per rule chain by default, one with every chain
    when RR_TT_SPLIT_VALUES_UNION=0."""
    from rinf_routing import tt_compat

    assert tt_compat.split_values_union()
    monkeypatch.setenv("RR_TT_SPLIT_VALUES_UNION", "0")
    assert not tt_compat.split_values_union()
    assert tt_compat.settings() == {"RR_TT_SPLIT_VALUES_UNION": False, "RR_TT_SPLIT_GRAPH_UNION": True}
