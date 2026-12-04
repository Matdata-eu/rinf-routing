"""The rule set: rules/rules.ttl read into plain records (ADR 0005, docs/rules.md).

Only what the planner needs to combine a train and to classify a result. The rule file is the
single source; nothing here hard-codes a rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from rdflib import BNode, Graph, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

from .models import Mitigation, RuleCategory

COMPAT = Namespace("http://w3id.org/tripletrail/compat#")
RR = Namespace("http://w3id.org/rinf-routing/ns#")

SCOPES = {
    RR.AllVehicles: "all",
    RR.TractionUnits: "traction",
    RR.LeadingCab: "leading",
    RR.RaisedPantographs: "pantograph",
    RR.TailVehicle: "tail",
    RR.WholeTrain: "train",
}
COMBINATIONS = {
    RR.Sum: "sum",
    RR.Max: "max",
    RR.Min: "min",
    RR.Intersection: "intersection",
    RR.Union: "union",
    RR.All: "all",
    RR.PantographSpacing: "spacing",
}
MITIGATIONS = {
    RR.OtherRoute: Mitigation.OTHER_ROUTE,
    RR.ReplanTrain: Mitigation.REPLAN_TRAIN,
    RR.TractionChange: Mitigation.TRACTION_CHANGE,
    RR.Transloading: Mitigation.TRANSLOADING,
    RR.ExceptionalTransport: Mitigation.EXCEPTIONAL_TRANSPORT,
    RR.CompleteData: Mitigation.COMPLETE_DATA,
}
# compat:constraint local name -> kind of value the train carries
_TERMS = {"hasValue", "in"}
_NUMBER = {"minInclusive", "minExclusive", "maxInclusive", "maxExclusive"}


class RuleError(ValueError):
    """The rule file says something the planner cannot use."""


@dataclass(frozen=True)
class Rule:
    iri: str
    key: str
    label: str
    category: RuleCategory
    derogable: bool
    scope: str  # all, traction, leading, pantograph, tail, train
    constraint: str  # local name of compat:constraint, e.g. minInclusive
    combine_by: str | None = None  # sum, max, min, intersection, union, all, spacing; None = default
    vehicle_default: float | None = None
    length_from: str | None = None
    group: str = ""
    mitigation: tuple[Mitigation, ...] = field(default_factory=tuple)
    ranks: int = 0  # compat:rank paths: with more than one the train gives categories, not a number

    @property
    def kind(self) -> str:
        """terms, number or boolean: the shape of the train's value."""
        if self.constraint in _NUMBER and self.ranks <= 1:
            return "number"
        if self.constraint in _TERMS or self.constraint in _NUMBER:
            return "terms"
        return "boolean"


def _local(iri: URIRef | None) -> str:
    s = str(iri or "")
    return s.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def _one(g: Graph, s: URIRef, p: URIRef) -> object:
    return g.value(s, p)


def parse_rules(g: Graph) -> list[Rule]:
    """Every compat:Rule of `g`, sorted by key."""
    out = []
    for s in g.subjects(RDF.type, COMPAT.Rule):
        key = _one(g, s, RR.key)
        if key is None:
            raise RuleError(f"{s} has no rr:key")
        cat = _one(g, s, RR.category)
        if cat not in (RR.Technical, RR.Operational):
            raise RuleError(f"{key}: rr:category must be rr:Technical or rr:Operational")
        scope = SCOPES.get(_one(g, s, RR.scope))
        if scope is None:
            raise RuleError(f"{key}: unknown rr:scope")
        by = _one(g, s, RR.combineBy)
        if by is not None and by not in COMBINATIONS:
            raise RuleError(f"{key}: unknown rr:combineBy {by}")
        dv = _one(g, s, RR.vehicleDefault)
        lf = _one(g, s, RR.lengthFrom)
        label = g.value(s, RDFS.label)
        mit = sorted(
            (MITIGATIONS[m] for m in g.objects(s, RR.mitigation) if m in MITIGATIONS),
            key=list(MITIGATIONS.values()).index,
        )
        # A rule over records (compat:field) takes the train's value in its one field.
        fields = list(g.objects(s, COMPAT.field))
        own = fields[0] if len(fields) == 1 else s
        constraint = _one(g, own, COMPAT.constraint)
        out.append(
            Rule(
                iri=str(s),
                key=str(key),
                label=str(label) if label is not None else str(key),
                category=RuleCategory.TECHNICAL if cat == RR.Technical else RuleCategory.OPERATIONAL,
                derogable=bool(getattr(_one(g, s, RR.derogable), "toPython", lambda: False)()),
                scope=scope,
                constraint=_local(constraint) if constraint is not None else "",
                combine_by=COMBINATIONS[by] if by is not None else None,
                vehicle_default=float(dv) if dv is not None else None,
                length_from=str(lf) if lf is not None else None,
                group=str(_one(g, s, RR.group) or ""),
                mitigation=tuple(mit),
                ranks=len(list(g.objects(own, COMPAT.rank))),
            )
        )
    return sorted(out, key=lambda r: r.key)


@cache
def load_rules(path: str) -> tuple[Rule, ...]:
    """The rules of the file at `path`, read once per process."""
    return tuple(parse_rules(Graph().parse(Path(path), format="turtle")))


TIERS = (1, 2, 3, 4)  # tier 5 routes without rules


def tier_graph(g: Graph, tier: int) -> Graph:
    """The rule graph of search tier ``tier`` (ADR 0014), loaded as ``urn:rr:rules:tier<n>``:

    1. every rule, and a missing track value fails (``compat:whenMissing compat:Fail`` on every
       rule and record field, so an unknown leaves the edge out);
    2. every rule as written (a missing value passes);
    3. technical rules only;
    4. technical rules that are not derogable.

    Everything else of the file (ranks, labels) is kept."""
    if tier not in TIERS:
        raise ValueError(f"tier {tier}: rule graphs exist for tiers 1 to 4")
    out = Graph()
    for t in g:
        out.add(t)
    for rule in list(out.subjects(RDF.type, COMPAT.Rule)):
        technical = out.value(rule, RR.category) == RR.Technical
        derogable = bool(getattr(out.value(rule, RR.derogable), "toPython", lambda: False)())
        if (tier == 3 and not technical) or (tier == 4 and (not technical or derogable)):
            _drop(out, rule)
        elif tier == 1:
            for node in [rule, *out.objects(rule, COMPAT.field)]:
                out.set((node, COMPAT.whenMissing, COMPAT.Fail))
    return out


def _drop(g: Graph, node) -> None:
    """``node``'s triples and the blank nodes only it reaches."""
    for _, _, o in list(g.triples((node, None, None))):
        g.remove((node, None, o))
        if isinstance(o, BNode) and not any(g.subjects(None, o)):
            _drop(g, o)
