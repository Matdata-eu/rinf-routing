"""One rules graph per search tier (ADR 0004), derived from rules/rules.ttl at each build.

Tier n leaves out the edges whose level would be worse than its limit, as far as TripleTrail's
rule filter can tell from the train and the track:

| Tier | Admits | Rules graph |
|---|---|---|
| 1 | A | every rule and record field, with ``compat:whenMissing compat:Fail``: a track without a value is left out |
| 2 | A, B | every rule as written (``RULES_GRAPH``): a track without a value passes (unknown) |
| 3 | A to C | technical rules only: an operational fail passes |
| 4 | A to D | technical rules that are not derogable: a derogable fail passes |
| 5 | all | none: no filter, the unconstrained shortest route |

A rule the train has no value for is not checked in any tier (TripleTrail), so tier 1 can admit
a level-B edge for such a rule; the Reporter computes the exact level of every route. The
graphs are written into ``net-{env}`` next to ``RULES_GRAPH`` and, like it, are left alone by
the network's move to the default graph.
"""

from __future__ import annotations

from rdflib import RDF, Graph, Literal

from .rule_data import COMPAT, RR, RULES_GRAPH

TIERS = (1, 2, 3, 4, 5)


def graph(tier: int) -> str | None:
    """The rules graph ``pgr:rules`` names for a tier; None for tier 5 (no filter)."""
    if tier not in TIERS:
        raise ValueError(f"no search tier {tier}")
    if tier == 5:
        return None
    return RULES_GRAPH if tier == 2 else f"{RULES_GRAPH}/tier-{tier}"


def _top_rules(g: Graph) -> list:
    subs = set(g.objects(None, COMPAT.field)) | set(g.objects(None, COMPAT.selectBy))
    return [r for r in g.subjects(RDF.type, COMPAT.Rule) if r not in subs]


def _drop(g: Graph, rule) -> None:
    for sub in list(g.objects(rule, COMPAT.field)) + list(g.objects(rule, COMPAT.selectBy)):
        _drop(g, sub)
    g.remove((rule, None, None))


def _keeps(g: Graph, rule, tier: int) -> bool:
    technical = (rule, RR.category, RR.Technical) in g
    derogable = (rule, RR.derogable, Literal(True)) in g
    if tier == 3:
        return technical
    if tier == 4:
        return technical and not derogable
    return True


def rules(rules_ttl: str, tier: int) -> str | None:
    """The rules graph of a tier as Turtle; None for tier 5."""
    if graph(tier) is None:
        return None
    g = Graph().parse(data=rules_ttl, format="turtle")
    for rule in _top_rules(g):
        if not _keeps(g, rule, tier):
            _drop(g, rule)
        elif tier == 1:
            # also each record field: a load capability without a line category is unknown too
            for node in [rule, *g.objects(rule, COMPAT.field)]:
                g.set((node, COMPAT.whenMissing, COMPAT.Fail))
    return g.serialize(format="turtle")


def derived_graphs(rules_ttl: str) -> dict[str, str]:
    """The tier graphs the build writes besides RULES_GRAPH (tiers 1, 3 and 4)."""
    return {graph(t): rules(rules_ttl, t) for t in (1, 3, 4)}
