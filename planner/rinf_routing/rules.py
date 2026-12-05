"""The rule set: rules/rules.ttl read into plain records (ADR 0005, docs/rules.md).

Only what the planner needs to combine a train and to classify a result. The rule file is the
single source; nothing here hard-codes a rule.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, XSD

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
    RR.SpecialPermission: Mitigation.SPECIAL_PERMISSION,
    RR.ReplanTrain: Mitigation.REPLAN_TRAIN,
    RR.TractionChange: Mitigation.TRACTION_CHANGE,
    RR.Transloading: Mitigation.TRANSLOADING,
    RR.ExceptionalTransport: Mitigation.EXCEPTIONAL_TRANSPORT,
    RR.CompleteData: Mitigation.COMPLETE_DATA,
    RR.SpecificCheck: Mitigation.SPECIFIC_CHECK,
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
    requires: bool = False  # rr:requires: equipment the track may require, true or false on the train
    # rr:alsoFits: a vehicle value that implies others (a GA vehicle fits GB and GC), closed
    also_fits: tuple[tuple[str, tuple[str, ...]], ...] = ()
    input_kind: str = "number"  # an rr:Input with rr:option carries choices (terms)
    # rr:notApplicableWhen: (input key, value) pairs that make the rule not concern the train
    not_applicable_when: tuple[tuple[str, str], ...] = ()
    # rr:notApplicableWhen [ rr:rule ... ]: keys of rules that, where they give pass or fail on a
    # track, make this rule not applicable there (line category instead of axle load, rinf-atlas#166)
    judged_by: tuple[str, ...] = ()
    boolean_input: bool = False  # an rr:Input with rr:datatype xsd:boolean
    # rr:technicalUnless: the key of a boolean input; when the train says false, a failure of this
    # rule is technical, not its declared category (a brake it cannot switch off, rinf-atlas#156)
    technical_unless: str | None = None
    # On the input rr:technicalUnless names: the rule it decides and that rule's choices that mean
    # "not fitted". Only vehicles fitted with the brake count for the input (rinf-atlas#156).
    fitted_with: tuple[str, tuple[str, ...]] | None = None
    # rr:estimateWithout: the key of the rule whose value the train needs too, else the result is
    # an estimate and the finding ends with rr:estimateNote (axle load alone, rinf-atlas#166)
    estimate_without: str | None = None
    estimate_note: str | None = None

    @property
    def is_input(self) -> bool:
        """An rr:Input: combined for the train, read by other rules, never checked itself."""
        return self.constraint == "input"

    @property
    def kind(self) -> str:
        """terms, number or boolean: the shape of the train's value."""
        if self.is_input:
            return "boolean" if self.boolean_input else self.input_kind
        if self.requires:
            return "boolean"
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


def _also_fits(g: Graph, s: URIRef, key: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """rr:alsoFits [ rr:value v ; rr:fits w, ... ], closed under itself: a vehicle with v also
    has every value v fits, and what those fit in turn."""
    direct: dict[str, set[str]] = {}
    for node in g.objects(s, RR.alsoFits):
        v, fits = g.value(node, RR.value), [str(w) for w in g.objects(node, RR.fits)]
        if not isinstance(v, URIRef) or not fits:
            raise RuleError(f"{key}: rr:alsoFits needs an rr:value IRI and rr:fits")
        direct.setdefault(str(v), set()).update(fits)
    closed = {}
    for v in direct:
        seen: set[str] = set()
        todo = list(direct[v])
        while todo:
            w = todo.pop()
            if w not in seen and w != v:
                seen.add(w)
                todo += direct.get(w, ())
        closed[v] = tuple(sorted(seen))
    return tuple(sorted(closed.items()))


def _technical_unless(g: Graph, s) -> str | None:
    node = _one(g, s, RR.technicalUnless)
    if node is None:
        return None
    key = _one(g, node, RR.key)
    if key is None or (node, RDF.type, RR.Input) not in g or _one(g, node, RR.datatype) != XSD.boolean:
        raise RuleError(f"{s}: rr:technicalUnless names a boolean rr:Input with an rr:key")
    return str(key)


def _estimate_without(g: Graph, s) -> str | None:
    node = _one(g, s, RR.estimateWithout)
    if node is None:
        return None
    key = _one(g, node, RR.key)
    if key is None or _one(g, s, RR.estimateNote) is None:
        raise RuleError(f"{s}: rr:estimateWithout names a rule with an rr:key, and goes with rr:estimateNote")
    return str(key)


def _en_literal(g: Graph, s, p) -> str | None:
    """The English (or untagged) literal of ``p``."""
    vals = list(g.objects(s, p))
    for v in vals:
        if getattr(v, "language", None) == "en":
            return str(v)
    return str(vals[0]) if vals else None


def parse_rules(g: Graph) -> list[Rule]:
    """Every compat:Rule and rr:Input of `g`, sorted by key."""
    out = []
    inputs = set(g.subjects(RDF.type, RR.Input))
    for s in [*g.subjects(RDF.type, COMPAT.Rule), *inputs]:
        key = _one(g, s, RR.key)
        if key is None:
            raise RuleError(f"{s} has no rr:key")
        cat = _one(g, s, RR.category) if s not in inputs else RR.Operational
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
        # A rule over records (compat:field) takes the train's value in its one field without an
        # rr:key of its own (the others read inputs, such as the pantograph spacing).
        fields = [f for f in g.objects(s, COMPAT.field) if g.value(f, RR.key) is None]
        own = fields[0] if len(fields) == 1 else s
        constraint = _one(g, own, COMPAT.constraint)
        decides = next(iter(g.subjects(RR.technicalUnless, s)), None) if s in inputs else None
        fitted_with = None
        if decides is not None:
            none = tuple(
                sorted(str(g.value(o, RR.choice)) for o in g.objects(decides, RR.option) if g.value(o, RR.anyTrack))
            )
            fitted_with = (str(_one(g, decides, RR.key)), none)
        out.append(
            Rule(
                iri=str(s),
                key=str(key),
                label=str(label) if label is not None else str(key),
                category=RuleCategory.TECHNICAL if cat == RR.Technical else RuleCategory.OPERATIONAL,
                derogable=bool(getattr(_one(g, s, RR.derogable), "toPython", lambda: False)()),
                scope=scope,
                constraint="input" if s in inputs else _local(constraint) if constraint is not None else "",
                combine_by=COMBINATIONS[by] if by is not None else None,
                vehicle_default=float(dv) if dv is not None else None,
                length_from=str(lf) if lf is not None else None,
                group=str(_one(g, s, RR.group) or ""),
                mitigation=tuple(mit),
                ranks=len(list(g.objects(own, COMPAT.rank))),
                requires=bool(getattr(_one(g, s, RR.requires), "toPython", lambda: False)()),
                also_fits=_also_fits(g, s, str(key)),
                input_kind="terms" if s in inputs and (s, RR.option, None) in g else "number",
                not_applicable_when=tuple(
                    sorted(
                        (str(g.value(n, RR.key)), str(g.value(n, RR.value)))
                        for n in g.objects(s, RR.notApplicableWhen)
                        if g.value(n, RR.rule) is None
                    )
                ),
                judged_by=tuple(
                    sorted(
                        str(g.value(r, RR.key))
                        for n in g.objects(s, RR.notApplicableWhen)
                        if (r := g.value(n, RR.rule)) is not None
                    )
                ),
                boolean_input=s in inputs and _one(g, s, RR.datatype) == XSD.boolean,
                technical_unless=_technical_unless(g, s),
                fitted_with=fitted_with,
                estimate_without=_estimate_without(g, s),
                estimate_note=_en_literal(g, s, RR.estimateNote),
            )
        )
    return sorted(out, key=lambda r: r.key)


@cache
def load_rules(path: str) -> tuple[Rule, ...]:
    """The rules of the file at `path`, read once per process."""
    return tuple(parse_rules(Graph().parse(Path(path), format="turtle")))
