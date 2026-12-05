"""tripletrail#864 (rail:compatibilityReport, enterprise decision 0015) replaces this module: then
the Reporter asks TripleTrail for every rule's result per element and this evaluator goes.

Until then TripleTrail's routing filter only says whether a track is left out, not why, so the
planner evaluates the same rules (``rules/rules.ttl``, the ``compat:`` vocabulary as
TripleTrail's ``crates/tripletrail-shacl/src/compat.rs`` compiles it) in Python, the way RINF
Atlas's evaluator (``api/app2/compat2.py``) does, and returns five results instead of
TripleTrail's two (ADR 0004):

- ``not_checked``: the train has no value for the rule;
- ``not_applicable``: the rule's scope selects no vehicle of the train (no raised pantograph);
- ``unknown``: the track has none (where TripleTrail lets it pass), or only unranked
  categories, or only records without the compared field;
- ``fail``: both have a value and the constraint does not hold, or ``compat:whenMissing
  compat:Fail`` and the track has none;
- ``pass``: both have a value and it holds;
- ``not_applicable``: the train's values include the rule's ``compat:noneValue`` (own traction:
  a diesel or bi-mode train and the power supply), so the rule does not concern it (ADR 0004).

A route is never filtered here; what passes and fails agrees with TripleTrail's filter
(``unknown`` is a pass there). Train values are the combined train's (``train.combine``), in
the units the track uses, so ``compat:factor`` is not applied: it converts the ERATV vehicle's
units for TripleTrail. A sub-rule (``compat:field``, ``compat:selectBy``) reads the train value
under its own ``rr:key``; a rule's only field without one reads the rule's (raised pantographs:
the number of pantographs, beside the field that reads the spacing input).
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, RDFS, SH
from rdflib.paths import AlternativePath, InvPath, MulPath, Path, SequencePath, ZeroOrMore, ZeroOrOne
from rdflib.plugins.parsers.ntriples import unquote

from ... import tt_compat
from ...models import (
    CombinedTrain,
    CombinedValue,
    Finding,
    GroupKind,
    Mitigation,
    NetworkLevel,
    PassCondition,
    RuleCategory,
    RuleResult,
    Train,
)
from ...network import rule_data, validity
from ...network.curated import CURATED_GRAPH
from ...network.queries import HYBRID, is_iri, net_dataset, network_graph
from ...network.queries import RR as RR_NS
from ...rules import Rule, parse_rules
from ...train import combine
from ...tripletrail import TripleTrail
from .. import Route


class _Terms:
    """A namespace whose terms are made once (rdflib's Namespace makes a new one per lookup)."""

    def __init__(self, base: str):
        self._ns = Namespace(base)

    def __getattr__(self, name: str) -> URIRef:
        term = self._ns[name]
        setattr(self, name, term)
        return term

    def __getitem__(self, name: str) -> URIRef:
        return self._ns[name]

    def __str__(self) -> str:
        return str(self._ns)


COMPAT = _Terms("http://w3id.org/tripletrail/compat#")
RR = _Terms("http://w3id.org/rinf-routing/ns#")
ERA_NOT_APPLICABLE = URIRef(rule_data.NOT_APPLICABLE)
SKOS_PREF = "http://www.w3.org/2004/02/skos/core#prefLabel"
RDFS_LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
log = logging.getLogger(__name__)
PASS, FAIL, UNKNOWN, NOT_CHECKED = RuleResult.PASS, RuleResult.FAIL, RuleResult.UNKNOWN, RuleResult.NOT_CHECKED
NOT_APPLICABLE = RuleResult.NOT_APPLICABLE
_RANK = {RuleResult.PASS: 0, RuleResult.UNKNOWN: 1, RuleResult.FAIL: 2}  # alternatives: the best counts
_WORST = (PASS, UNKNOWN, FAIL)  # a record is its worst field, a train its worst rule
_ADMITS = {
    "minInclusive": lambda e, v: e >= v,
    "minExclusive": lambda e, v: e > v,
    "maxInclusive": lambda e, v: e <= v,
    "maxExclusive": lambda e, v: e < v,
}
_HIGHEST = {"minInclusive", "minExclusive"}  # compared with the train's highest value, else its lowest


class EvaluatorError(ValueError):
    """A rule the evaluator cannot run (a construct beyond compat:, or a malformed value)."""


class TrainValueError(EvaluatorError):
    """The train's value for a rule is not one it can take (a deceleration of 0, a choice the
    rule does not have): the request's fault, a 422, not the rules file's."""


class _RulesGraph(Graph):
    """The rules graph, read only: its lookups are remembered, since the evaluator asks the same
    ones for every track of a route (a few thousand on a long route)."""

    def __init__(self, g: Graph):
        super().__init__(store=g.store, identifier=g.identifier, namespace_manager=g.namespace_manager)
        self._values: dict = {}
        self._objects: dict = {}
        self.paths: dict = {}

    def value(self, subject=None, predicate=RDF.value, object=None, default=None, any=True):  # noqa: A002
        key = (subject, predicate, object, default, any)
        if key not in self._values:
            self._values[key] = super().value(subject, predicate, object, default, any)
        return self._values[key]

    def objects(self, subject=None, predicate=None, unique=False):
        key = (subject, predicate, unique)
        if key not in self._objects:
            self._objects[key] = tuple(super().objects(subject, predicate, unique))
        return iter(self._objects[key])


def shacl_path(g: Graph, node) -> URIRef | Path:
    """A SHACL path node of ``g`` as an rdflib path."""
    if isinstance(g, _RulesGraph):
        if node not in g.paths:
            g.paths[node] = _shacl_path(g, node)
        return g.paths[node]
    return _shacl_path(g, node)


def _shacl_path(g: Graph, node) -> URIRef | Path:
    if isinstance(node, URIRef):
        return node
    if (node, RDF.first, None) in g:
        return SequencePath(*(shacl_path(g, x) for x in Collection(g, node)))
    if (x := g.value(node, SH.inversePath)) is not None:
        return InvPath(shacl_path(g, x))
    if (x := g.value(node, SH.alternativePath)) is not None:
        return AlternativePath(*(shacl_path(g, y) for y in Collection(g, x)))
    for p, mod in ((SH.zeroOrMorePath, ZeroOrMore), (SH.oneOrMorePath, "+"), (SH.zeroOrOnePath, ZeroOrOne)):
        if (x := g.value(node, p)) is not None:
            return MulPath(shacl_path(g, x), mod)
    raise EvaluatorError(f"not a SHACL path: {node}")


def _py(t) -> Any:
    """A term as the train carries it: an IRI as its string, a literal as its Python value."""
    if isinstance(t, Literal):
        v = t.toPython()
        return float(v) if isinstance(v, int | float | Decimal) and not isinstance(v, bool) else v
    return str(t)


_HINTS = {
    frozenset({GroupKind.TRACTION}): Mitigation.TRACTION_CHANGE,
    frozenset({GroupKind.LOAD}): Mitigation.TRANSLOADING,
}


def group_kinds(train: Train) -> dict[str, frozenset[GroupKind]]:
    """Per vehicle id the kinds of the train's groups it is in (traction, load)."""
    out: dict[str, set[GroupKind]] = {}
    for g in train.groups:
        out.setdefault(g.vehicle, set()).add(g.kind)
    return {v: frozenset(k) for v, k in out.items()}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


_GRADIENT = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*\(")


def _gradients(terms: Iterable) -> list[float]:
    """The gradients (mm/m, as magnitudes) of RINF gradient profiles: numbers, or literals
    "+4.0(+38.115)", a gradient and the km where it starts (1.1.1.1.3.6)."""
    out = []
    for t in terms:
        v = _py(t)
        if (n := _num(v)) is not None:
            out.append(abs(n))
        elif isinstance(v, str):
            out += [abs(float(m)) for m in _GRADIENT.findall(v)]
    return out


def _input(g: Graph, b, prop, values: Mapping, positive: bool = False) -> list[float]:
    """The numbers of the train's value for the rr:Input that ``prop`` on ``b`` names."""
    source = g.value(b, prop)
    cv = values.get(str(g.value(source, RR.key))) if source is not None else None
    nums = [n for n in map(_num, _list(cv.value if cv is not None else None)) if n is not None]
    return [n for n in nums if n > 0] if positive else nums


@dataclass(frozen=True)
class Declared:
    """A stopping distance (m) from a speed (km/h) for the braking distance: entered by the
    operator from their own brake calculation (#349) or declared for the vehicle types (#316)."""

    dist: float
    top: float
    entered: bool
    set_by: tuple[str, ...] = ()

    @property
    def shown(self) -> str:
        return f"{self.dist:g} m from {self.top:g} km/h"


def _declared(g: Graph, b, values: Mapping, key: str | None = None) -> Declared | None:
    """The stopping distance the braking distance uses before the train's mean deceleration: the
    one entered for the train (rr:stoppingDistanceFrom, with rr:stoppingSpeedFrom the speed it is
    from, #349), else the declared emergency stopping distance (rr:declaredFrom) from the train's
    maximum speed (rr:speedFrom, #316). The longest distance counts, from the lowest speed."""
    dist = _input(g, b, RR.stoppingDistanceFrom, values, positive=True)
    speed = _input(g, b, RR.stoppingSpeedFrom, values, positive=True)
    if dist or speed:
        if not (dist and speed):
            raise TrainValueError(
                f"{key or 'stoppingDistance'}: an entered stopping distance needs both the distance (m) "
                "and the speed it is from (km/h)"
            )
        return Declared(max(dist), min(speed), True, _setters(g, b, RR.stoppingDistanceFrom, values))
    dist = _input(g, b, RR.declaredFrom, values, positive=True)
    top = _input(g, b, RR.speedFrom, values, positive=True)
    return Declared(max(dist), min(top), False, _setters(g, b, RR.declaredFrom, values)) if dist and top else None


def _setters(g: Graph, b, prop, values: Mapping) -> tuple[str, ...]:
    """Who set the train's value for the rr:Input that ``prop`` on ``b`` names."""
    source = g.value(b, prop)
    cv = values.get(str(g.value(source, RR.key))) if source is not None else None
    return tuple(cv.set_by) if cv is not None else ()


def _declared_result(
    declared: Declared, speed: float, steepest: float, response: float, limit: float, edge, terms, key
) -> Outcome:
    """The braking distance from a stopping distance D from a speed V (rinf-routing#316, #349,
    architect): one point, so the train must run at ``speed`` <= V here, else unknown (an entered
    distance from a lower speed). At V on the level D decides. From a lower speed D is an upper
    bound: a pass is safe, a fail is not proven (unknown). On a gradient D says nothing directly:
    the deceleration that gives D after the response time (D = V·t + V²/2a), less g·i/1000, gives
    an estimate that can pass; otherwise unknown."""
    dist, top = declared.dist, declared.top
    what = "Entered stopping distance" if declared.entered else "Declared emergency stopping distance"
    said = f"{what} from {top:g} km/h: {dist:g} m"
    if speed > top:
        return Outcome(
            UNKNOWN,
            edge,
            note=f"{said}, but the train runs up to {speed:g} km/h here: enter a stopping distance from "
            "that speed or more.",
        )
    if not steepest:
        if speed == top:
            if dist <= limit:
                return Outcome(PASS, edge, note=f"{said}: compatible.")
            return Outcome(FAIL, edge, note=f"{said}, over the track's {limit:g} m.")
        if dist <= limit:
            return Outcome(PASS, edge, note=f"{said}, so less from {speed:g} km/h: compatible.")
        return Outcome(
            UNKNOWN,
            edge,
            note=f"{said}, over the track's {limit:g} m, but the train runs at most {speed:g} km/h here "
            "and the stopping distance is not given for that speed.",
        )
    vt = top / 3.6
    if dist <= vt * response:
        raise TrainValueError(
            f"{key}: the {what.lower()} ({dist:g} m) is shorter than the "
            f"{vt * response:.0f} m the train runs in its {response:g} s response time"
        )
    dec = vt * vt / (2 * (dist - vt * response)) - 9.81 * steepest / 1000
    v = speed / 3.6
    need = v * response + v * v / (2 * dec) if dec > 0 else math.inf
    if need <= limit:
        return Outcome(
            PASS,
            edge,
            note=f"Estimated braking distance from {speed:g} km/h from the {what.lower()} "
            f"({dist:g} m from {top:g} km/h): {need:.0f} m ({terms}): compatible on this estimate.",
        )
    return Outcome(
        UNKNOWN,
        edge,
        note=f"{said} on the level; on this track's {steepest:g} mm/m gradient it may exceed the track's "
        f"{limit:g} m, and the stopping distance is not given for a gradient.",
    )


def _declared_outcome(
    declared: Declared, speed: float, steepest: float, response: float, limit: float, edge, terms, key
) -> Outcome:
    out = _declared_result(declared, speed, steepest, response, limit, edge, terms, key)
    out.train, out.set_by = declared.shown, declared.set_by
    return out


def _list(v: Any) -> list:
    return [] if v is None or v == "" else list(v) if isinstance(v, list | tuple) else [v]


@dataclass
class Outcome:
    result: RuleResult
    edge: list[Any]  # the track values compared (records: the field values)
    reason: str | None = None  # not applicable because of the track: its rr:missingReason ("No contact line")
    note: str | None = None  # appended to a pass or failure message (the braking estimate)
    # the train's value the result comes from when not the rule's own (a stopping distance, #349)
    train: str | None = None
    set_by: tuple[str, ...] = ()
    # records only at a lower speed allow the train: an operational fail, run at this speed (#383)
    up_to: float | None = None
    no_check: bool = False  # every picked rr:option says rr:noCheck: rr:checkPath does not concern it


class Evaluator:
    """The rules of a rules graph, run against tracks in a data graph."""

    def __init__(self, rules_graph: Graph, rules: Sequence[Rule]):
        self.g = rules_graph if isinstance(rules_graph, _RulesGraph) else _RulesGraph(rules_graph)
        self.rules = [r for r in rules if not r.is_input]  # inputs are read by rules, not checked
        self._labels: Mapping[str, str] = {}
        self._vehicles: Mapping[str, str] = {}
        self._kinds: Mapping[str, frozenset[GroupKind]] = {}
        # rr:option choices by their label, per rule
        self.labels = {
            r.iri: {str(rules_graph.value(o, RR.choice)): _en(rules_graph, o, RDFS.label) for o in opts}
            for r in self.rules
            if (opts := list(rules_graph.objects(URIRef(r.iri), RR.option)))
        }

    def evaluate(
        self,
        data: Graph,
        element: str,
        train: CombinedTrain,
        labels: Mapping[str, str] | None = None,
        vehicles: Mapping[str, str] | None = None,
        kinds: Mapping[str, frozenset[GroupKind]] | None = None,
    ) -> list[Finding]:
        """Every rule's finding for one track (or section) ``element`` of ``data``; ``labels``
        names the concepts in the sentences and values (IRI to English label), ``vehicles`` the
        vehicles that set a value (id to label; ``set_by`` keeps the ids), ``kinds`` the kinds of
        group each vehicle is in (``group_kinds``), for the mitigation hint."""
        self._labels = labels or {}
        self._vehicles = vehicles or {}
        self._kinds = kinds or {}
        values = {v.key: v for v in train.values}
        focus = URIRef(element)
        found = [self._finding(r, data, focus, values.get(r.key), values) for r in self.rules]
        result = {f.key: f.result for f in found}
        found = [
            self._finding(r, data, focus, values.get(r.key), values, judged=True)
            if any(result.get(k) in (PASS, FAIL) for k in r.judged_by)
            else f
            for r, f in zip(self.rules, found, strict=True)
        ]
        return self._alternatives(found, values)

    def _alternatives(self, findings: list[Finding], values: Mapping[str, CombinedValue]) -> list[Finding]:
        """rr:anyOf: per group of alternative rules (ETCS or class B) the best result of those the
        train has a value for counts for each of them: a train is compatible when the track has one
        of the systems it carries. A rule whose rr:withoutValue the train picked (No ETCS installed)
        carries no system: it is no alternative for the others, and it passes only when another
        passes, so a track listing only ETCS fails such a train (architect, #110). Rules with the
        same rr:allOf make one alternative, the worst of them (ETCS level and ESC, #175)."""
        g = self.g
        groups: dict[str, list[tuple[int, bool, str]]] = {}  # (finding, its withoutValue picked, alternative)
        for i, f in enumerate(findings):
            node = URIRef(f.rule)
            name = g.value(node, RR.anyOf)
            if name is None or f.result not in _RANK:
                continue
            without = g.value(node, RR.withoutValue)
            cv = values.get(f.key)
            picked = without is not None and cv is not None and _py(without) in _list(cv.value)
            alt = str(g.value(node, RR.allOf) or f.key)  # rr:allOf: rules that make one alternative
            groups.setdefault(str(name), []).append((i, picked, alt))
        out = list(findings)
        for members in groups.values():
            # an alternative counts as the worst of its rules, and is none when one of them is
            # the train's withoutValue (no ETCS); the best alternative counts for every member
            alts: dict[str, list[int]] = {}
            for i, _, alt in members:
                alts.setdefault(alt, []).append(i)
            out_of = {alt for _, picked, alt in members if picked}
            sources = [max(ids, key=lambda i: _RANK[findings[i].result]) for a, ids in alts.items() if a not in out_of]
            if not sources:
                continue
            best = min(sources, key=lambda i: _RANK[findings[i].result])
            b = findings[best]
            for i, picked, _ in members:
                f = findings[i]
                if _RANK[b.result] < _RANK[f.result] and (b.result is PASS or not picked):
                    other = next(r.label for r in self.rules if r.iri == b.rule)
                    note = (
                        f"compatible through {other.lower()}"
                        if b.result is PASS
                        else f"not compatible on its own, and {other.lower()} is unknown"
                    )
                    out[i] = f.model_copy(update={"result": b.result, "message": f"{f.message} Not needed: {note}."})
        return out

    def _finding(
        self, rule: Rule, data: Graph, focus: URIRef, cv: CombinedValue | None, values, judged: bool = False
    ) -> Finding:
        """``judged``: a rule named by this rule's rr:notApplicableWhen [ rr:rule ] gave pass or
        fail on the track, so this one is not applicable there (line category, rinf-atlas#166)."""
        node = URIRef(rule.iri)
        excluded = [
            (k, v) for k, v in rule.not_applicable_when if v in map(str, _list(getattr(values.get(k), "value", None)))
        ]
        if judged:
            excluded.append(("", ""))
        if excluded:  # rr:notApplicableWhen: a passenger train and the freight length (rinf-atlas#161)
            out = Outcome(
                NOT_APPLICABLE, [], _en(self.g, node, RR.notApplicableReason) or "It does not concern the train"
            )
        elif cv is not None and not cv.applicable:  # the rule's scope selects no vehicle of the train
            out = Outcome(NOT_APPLICABLE, [])
        else:
            out = self._rule(node, data, focus, values, rule.key)
        check = self._check(node, data, focus) if out.result is PASS and not out.no_check else []
        train_value = _list(cv.value) if cv is not None else []
        labels = self.labels.get(rule.iri, {})
        train_value = [labels.get(str(v)) or v for v in train_value]  # an option by its label
        category, derogable, note, setters = rule.category, rule.derogable, "", None
        if out.train is not None:  # decided by a stopping distance, not the rule's own value (#349)
            train_value, setters = [out.train], list(out.set_by)
        if rule.technical_unless and out.result is FAIL:  # rinf-atlas#156
            prevent = values.get(rule.technical_unless)
            said = _list(prevent.value) if prevent is not None else []
            if said == [False]:  # a fitted vehicle cannot switch the brake off
                category, derogable, setters = RuleCategory.TECHNICAL, False, list(prevent.set_by)
            elif not said:
                note = " Brake isolation not stated: whether the vehicles can switch the brake off decides between operational and technical."
        if out.up_to is not None:  # a slower record allows the train: run slower (architect, #383)
            category = RuleCategory.OPERATIONAL
        if rule.estimate_without and rule.estimate_note and out.result in (PASS, FAIL):
            other = values.get(rule.estimate_without)
            if other is None or not _list(other.value):  # axle load without mass per metre (#166)
                note += f" {rule.estimate_note}"
        return Finding(
            rule=rule.iri,
            key=rule.key,
            result=UNKNOWN if check else out.result,
            category=category,
            derogable=derogable,
            mitigation=[Mitigation.SPECIFIC_CHECK]
            if check
            else [Mitigation.REPLAN_TRAIN]
            if out.up_to is not None
            else self._mitigation(rule, out, cv),
            message=self._check_message(node, check)
            if check
            else self._message(node, rule, out, train_value, cv) + note,
            infra_value=_show(out.edge, self._labels) or None,
            train_value=_show(train_value, self._labels) or None,
            set_by=setters
            if setters is not None
            else list(cv.set_by)
            if cv is not None and out.result is not NOT_CHECKED and not excluded
            else [],
            elements=[str(focus)],
            passes_with=self._passes_with(node, out) if out.result is FAIL else None,
        )

    def _check(self, node, data: Graph, focus) -> list:
        """rr:checkPath: the track values that ask for a specific check, rr:checkIgnore left out.
        A pass with any of them is unknown: the values match, the infrastructure manager wants a
        specific check (architect, rinf-atlas#162)."""
        g = self.g
        ignore = {_key(_py(v)) for v in g.objects(node, RR.checkIgnore)}
        found = []
        # rr:checkWhere: only the values (linked detectors) that state rr:value at rr:path
        where = [(shacl_path(g, g.value(w, RR.path)), g.value(w, RR.value)) for w in g.objects(node, RR.checkWhere)]
        for p in g.objects(node, RR.checkPath):
            for t in data.objects(focus, shacl_path(g, p)):
                if where and not all(_py(w) in {_py(x) for x in data.objects(t, wp)} for wp, w in where):
                    continue
                if _key(_py(t)) not in ignore:
                    found.append(_py(t))
        return list(dict.fromkeys(found))

    def _check_message(self, node, check: list) -> str:
        text = _en(self.g, node, RR.checkMessage) or "Specific check needed: {check}."
        return text.replace("{check}", _show(check, self._labels))

    def _mitigation(self, rule: Rule, out: Outcome, cv: CombinedValue | None) -> list[Mitigation]:
        """The rule's mitigations; on a fail set only by traction groups a traction change comes
        first, on one set only by load groups transloading (ADR 0015, staged search). A value set
        by both kinds, or by the whole train, gives no hint."""
        own = list(rule.mitigation)
        set_by = cv.set_by if cv is not None else []
        if out.result is not FAIL or not set_by or any(v not in self._kinds for v in set_by):
            return own
        kinds = frozenset().union(*(self._kinds[v] for v in set_by))
        hint = _HINTS.get(kinds)
        return own if hint is None else [hint, *(m for m in own if m is not hint)]

    def _passes_with(self, node, out: Outcome) -> PassCondition | None:
        """The train values that would pass the track values a rule failed on (#138); None where
        the rule cannot say in one condition (records, ranks, braking distance)."""
        g = self.g
        if out.up_to is not None:
            return PassCondition(constraint="speed_at_most", values=[_show([out.up_to])])
        if any((node, p, None) in g for p in (COMPAT.field, COMPAT.rank, RR.brakingDistance)):
            return None
        if g.value(node, RR.requires) == Literal(True):
            return PassCondition(constraint="equipped")
        vals = {_opt(e) for e in out.edge}
        if (node, RR.option, None) in g:  # the choices whose matches hold every track value
            ok = [
                str(g.value(o, RR.choice))
                for o in sorted(g.objects(node, RR.option), key=lambda o: int(g.value(o, SH.order) or 0))
                if g.value(o, RR.anyTrack) == Literal(True) or vals <= {str(x) for x in g.objects(o, RR.matches)}
            ]
            return PassCondition(constraint="one_of", values=ok)
        kind = str(g.value(node, COMPAT.constraint) or "").rsplit("#", 1)[-1]
        if kind in _ADMITS:
            nums = [n for n in map(_num, out.edge) if n is not None]
            if not nums:
                return None
            # the track's bound on the train: minInclusive (track >= train) caps the train at the lowest
            bound = min(nums) if kind in _HIGHEST else max(nums)
            word = {
                "minInclusive": "at_most",
                "minExclusive": "below",
                "maxInclusive": "at_least",
                "maxExclusive": "above",
            }
            return PassCondition(constraint=word[kind], values=[_show([bound])])
        values = list(dict.fromkeys(str(e) for e in out.edge))
        return PassCondition(constraint="one_of" if kind == "hasValue" else "all_of", values=values)

    def _message(self, node, rule: Rule, out: Outcome, train_value: list, cv: CombinedValue | None) -> str:
        if out.result is NOT_CHECKED:
            return f"The train has no value for {rule.label.lower()}, so it is not checked."
        if out.result is NOT_APPLICABLE and out.reason:
            return f"{rule.label}: {out.reason.rstrip('.')}, so the rule does not apply."
        if out.result is NOT_APPLICABLE and cv is not None and not cv.applicable:
            return f"{rule.label}: the train has no vehicle this rule is about, so it does not apply."
        if out.result is NOT_APPLICABLE:
            who = (
                ", ".join(self._vehicles.get(v, v) for v in cv.set_by) if cv is not None and cv.set_by else "the train"
            )
            return f"{rule.label}: {who} also runs without it, so the rule does not apply."
        if out.result is UNKNOWN:
            if out.note:  # the train's declared value cannot decide (rinf-routing#316)
                return f"{rule.label}: {out.note}"
            text = _en(self.g, node, RR.messageWhenMissing)
            return text or f"RINF has no value for {rule.label.lower()} on this track."
        if out.result is PASS:
            text = f"{rule.label}: the track ({_show(out.edge, self._labels) or 'no value'}) accepts the train ({_show(train_value, self._labels)})."
            return f"{text} {out.note}" if out.note else text
        text = _en(self.g, node, SH.message) or "{label}: the track has {edge} and the train {vehicle}."
        fill = {
            "edge": _show(out.edge, self._labels) or "no value",
            "vehicle": _show(train_value, self._labels),
            "label": rule.label,
        }
        fill["setBy"] = (
            ", ".join(self._vehicles.get(v, v) for v in cv.set_by) if cv is not None and cv.set_by else "the train"
        )
        text = text.format_map(fill)
        return f"{text} {out.note}" if out.note else text

    # --- one rule ---------------------------------------------------------------------

    def _rule(self, node, data: Graph, focus, values: Mapping[str, CombinedValue], key: str | None) -> Outcome:
        g = self.g
        constraint = g.value(node, COMPAT.constraint)
        kind = str(constraint).rsplit("#", 1)[-1] if constraint is not None else ""
        if kind not in _ADMITS and kind not in ("hasValue", "in"):
            raise EvaluatorError(f"{node}: compat:constraint {constraint} is not supported")
        path = shacl_path(g, g.value(node, COMPAT.edgePath))
        fail_missing = g.value(node, COMPAT.whenMissing) == COMPAT.Fail
        fields = list(g.objects(node, COMPAT.field))
        if fields:
            return self._records(node, data, focus, path, kind, fail_missing, fields, values, key)
        cv = values.get(key) if key else None
        train = _list(cv.value) if cv is not None else []
        braking = g.value(node, RR.brakingDistance)
        if braking is not None and _declared(g, braking, values, key):
            return self._braking(braking, data, focus, path, train, values, fail_missing, key)
        if not train:
            return Outcome(NOT_CHECKED, [])
        if g.value(node, RR.checkOnly) == Literal(True):
            # nothing RINF gives can be compared (free text): a track with a value passes, and
            # rr:checkPath turns a value worth a look into unknown (architect, rinf-atlas#212)
            edge = self._edge(node, data, focus, path)
            return Outcome(PASS, edge) if edge else self._missing(node, data, focus, fail_missing)
        # rr:valueAlias: a vehicle value that stands for a track value (axle counters, wheel detector)
        have = {str(v) for v in train}
        train += [s for a, s in rule_data.value_aliases(g, node) if a in have and s not in have]
        if braking is not None:
            return self._braking(braking, data, focus, path, train, values, fail_missing, key)
        if (link := g.value(node, RR.linked)) is not None and not self._linked(link, data, focus):
            return Outcome(PASS, [])  # nothing linked to compare with (a track without a tunnel)
        if g.value(node, RR.requires) == Literal(True):
            # equipment: a train with it accepts every track value, one without it only false
            if any(not isinstance(v, bool) for v in train):
                raise TrainValueError(f"{key}: expected true or false")
            if True in train:
                return Outcome(PASS, self._edge(node, data, focus, path))
            train = [False]
        without = g.value(node, RR.withoutValue)
        if without is not None and _py(without) in train:
            # "No ETCS installed": it also runs where the track has the values of no system
            train = train + [m for m in map(_py, g.objects(node, RR.withoutMatches)) if m not in train]
        if (node, RR.option, None) in g:
            return self._optioned(node, data, focus, path, train, values, fail_missing, key)
        nones = {_py(n) for n in g.objects(node, COMPAT.noneValue)}
        if any(v in nones for v in train):
            # it also runs without the system (own traction): the rule does not concern it (ADR 0004)
            return Outcome(NOT_APPLICABLE, [_py(t) for t in data.objects(focus, path)])
        edge = self._edge(node, data, focus, path)
        if not edge:
            return self._missing(node, data, focus, fail_missing)
        ranks = [shacl_path(g, r) for r in g.objects(node, COMPAT.rank)]
        if ranks:
            return Outcome(self._ranked(node, ranks, kind, train, edge), edge)
        if kind in _ADMITS:
            nums = [_num(v) for v in train]
            if None in nums:
                raise TrainValueError(f"{key}: the train's value {train} is not a number")
            bound = max(nums) if kind in _HIGHEST else min(nums)
            edge_nums = [n for n in map(_num, edge) if n is not None]
            if not edge_nums:
                return Outcome(UNKNOWN, edge)
            return Outcome(PASS if all(_ADMITS[kind](e, bound) for e in edge_nums) else FAIL, edge)
        want = set(map(_key, train))
        if kind == "hasValue":
            return Outcome(PASS if any(_key(e) in want for e in edge) else FAIL, edge)
        return Outcome(PASS if all(_key(e) in want for e in edge) else FAIL, edge)  # sh:in

    def _optioned(self, node, data: Graph, focus, path, train: list, values, fail_missing: bool, key) -> Outcome:
        """rr:option: the train carries the choices of its vehicles; each must suit the track."""
        g = self.g
        options = {str(g.value(o, RR.choice)): o for o in g.objects(node, RR.option)}
        picked = []
        for v in train:
            if str(v) not in options:
                raise TrainValueError(f"{key}: {v!r} is not one of the rule's options")
            picked.append(options[str(v)])
        edge = self._edge(node, data, focus, path)
        anyt = [g.value(o, RR.anyTrack) == Literal(True) for o in picked]
        free = bool(picked) and all(g.value(o, RR.noCheck) == Literal(True) for o in picked)
        if all(anyt):
            return Outcome(PASS, edge, no_check=free)
        every = {str(x) for o in options.values() for p in (RR.matches, RR.maybe) for x in g.objects(o, p)}
        ok: set[str] | None = None
        maybe: set[str] | None = None
        for o, a in zip(picked, anyt, strict=True):
            m = every if a else {str(x) for x in g.objects(o, RR.matches)}
            mm = m | {str(x) for x in g.objects(o, RR.maybe)}
            ok = m if ok is None else ok & m
            maybe = mm if maybe is None else maybe & mm
        if not edge:
            return self._missing(node, data, focus, fail_missing)
        vals = {_opt(e) for e in edge}
        return Outcome(PASS if vals <= (ok or set()) else UNKNOWN if vals <= (maybe or set()) else FAIL, edge)

    def _missing(self, node, data: Graph, focus, fail_missing: bool) -> Outcome:
        """A track without a value: with rr:noneFrom, a track that states the system is absent (the
        other rule's noneValue, "not electrified") makes the rule not applicable, for the reason
        rr:missingReason ("No contact line"; architect, #142). A track that says nothing there
        stays unknown, as missing data does, unless the rule says rr:whenMissing rr:NotApplicable:
        RINF requires its value on part of the network only (freight train length, rinf-atlas#161)."""
        g = self.g
        if g.value(node, RR.whenMissing) == RR.NotApplicable:
            return Outcome(NOT_APPLICABLE, [], _en(g, node, RR.missingReason) or "RINF publishes no value here")
        if self._stated_not_applicable(node, data, focus):
            return Outcome(NOT_APPLICABLE, [], "RINF states this parameter does not apply here")
        for other in g.objects(node, RR.noneFrom):
            nones = {_py(n) for n in g.objects(other, COMPAT.noneValue)}
            # the other rule's track values, its rr:impliedValue too (contact line type /40)
            there = set(self._edge(other, data, focus, shacl_path(g, g.value(other, COMPAT.edgePath))))
            if there and there <= nones:  # explicitly not electrified; no data is unknown
                reason = _en(g, node, RR.missingReason) or "The system is absent on this track"
                return Outcome(NOT_APPLICABLE, [], reason)
        return Outcome(FAIL if fail_missing else UNKNOWN, [])

    def _stated_not_applicable(self, node, data: Graph, focus) -> bool:
        """The track, or the node the rule's path reads its value from (the contact line), states
        era:notApplicable for the path's last property: RINF's own statement, not missing data
        (architect, rinf-atlas#212). An rr:impliedValue for that case is read first, in _edge."""
        path = self.g.value(node, COMPAT.edgePath)
        if path is None:
            return False
        for chain in rule_data._alternatives(self.g, path):
            if not chain or chain[-1].inverse:
                continue
            nodes = [focus]
            for step in chain[:-1]:
                nodes = [
                    o
                    for n in nodes
                    for o in (
                        data.subjects(URIRef(step.predicate), n)
                        if step.inverse
                        else data.objects(n, URIRef(step.predicate))
                    )
                ]
            if any((n, ERA_NOT_APPLICABLE, URIRef(chain[-1].predicate)) in data for n in nodes):
                return True
        return False

    def _linked(self, link, data: Graph, focus) -> list:
        """rr:linked: the features of rr:featureClass linked to the track by rr:path (its tunnels)."""
        g = self.g
        cls = g.value(link, RR.featureClass)
        found = data.objects(focus, shacl_path(g, g.value(link, RR.path)))
        return [f for f in dict.fromkeys(found) if cls is None or (f, RDF.type, cls) in data]

    def _edge(self, node, data: Graph, focus, path) -> list:
        """The track values a rule compares: on its compat:edgePath, else its rr:impliedValue; with
        rr:linked, those of each linked feature (rr:valuePath), the implied value per feature."""
        g = self.g
        void = [_py(t) for t in g.objects(node, RR.unknownValue)]  # values that say nothing

        def said(ts) -> list:
            return [v for v in map(_py, ts) if not any(v == x and type(v) is type(x) for x in void)]

        if (link := g.value(node, RR.linked)) is None:
            return said(data.objects(focus, path)) or self._implied(node, data, focus)
        vp = shacl_path(g, g.value(link, RR.valuePath))
        out = []
        for f in self._linked(link, data, focus):
            out += said(data.objects(f, vp)) or self._implied(node, data, f)
        return out

    def _implied(self, node, data: Graph, focus) -> list:
        """rr:impliedValue: the values a track without one says another way (not applicable)."""
        out = []
        for imp in self.g.objects(node, RR.impliedValue):
            path, when = shacl_path(self.g, self.g.value(imp, RR.path)), self.g.value(imp, RR.when)
            if (focus, path, when) in data if isinstance(path, URIRef) else when in set(data.objects(focus, path)):
                out.append(_py(self.g.value(imp, RR.value)))
        return out

    def _ranks_of(self, ranks, value) -> list[list[float]] | None:
        out = []
        for r in ranks:
            ns = [n for n in (_num(_py(t)) for t in self.g.objects(URIRef(value), r)) if n is not None]
            if not ns:
                return None
            out.append(ns)
        return out

    def _ranked(self, node, ranks, kind: str, train: list, edge: list) -> RuleResult:
        if kind not in _ADMITS:
            raise EvaluatorError(f"{node}: compat:rank goes with a range constraint")
        wanted = []
        for v in train:
            if (n := _num(v)) is not None:
                if len(ranks) != 1:
                    raise EvaluatorError(f"{node}: a number needs a single compat:rank")
                wanted.append([[n]])
            elif isinstance(v, str) and (r := self._ranks_of(ranks, v)) is not None:
                wanted.append(r)
        if not wanted:
            return NOT_CHECKED
        admits = _ADMITS[kind]
        seen = []
        for e in edge:
            have = self._ranks_of(ranks, e) if isinstance(e, str) else None
            if have is None:
                continue  # an unranked track value is like a missing one
            seen.append(
                any(
                    all(all(admits(h, w) for h in hs for w in ws) for hs, ws in zip(have, want, strict=True))
                    for want in wanted
                )
            )
        if not seen:
            return UNKNOWN
        return PASS if all(seen) else FAIL

    def _braking(self, b, data: Graph, focus, path, train: list, values, fail_missing: bool, key) -> Outcome:
        """rr:brakingDistance: the train's value is a mean deceleration a (m/s²); the distance
        v·t + v²/2a' from v, the lower of the line speed and the train's maximum speed, must not
        exceed the track's maximum braking distance. t is the brake response time, a' the
        deceleration less g·i/1000 on the track's steepest gradient i (rinf-atlas#164)."""
        g = self.g
        declared = _declared(g, b, values, key)
        decs = [n for n in map(_num, train) if n is not None]
        if not declared and (not decs or min(decs) <= 0):
            raise TrainValueError(f"{key}: the deceleration must be a number above 0")
        edge = [_py(t) for t in data.objects(focus, path)]
        dists = [n for n in map(_num, edge) if n is not None]
        if not dists:
            return Outcome(FAIL if fail_missing else UNKNOWN, edge)
        speed_path = shacl_path(g, g.value(b, RR.speedPath))
        # a line speed of 0 (or none) says nothing about the speed trains run at: left out
        line = [n for n in (_num(_py(t)) for t in data.objects(focus, speed_path)) if n]
        speed = min(([max(line)] if line else []) + _input(g, b, RR.speedFrom, values, positive=True), default=None)
        if speed is None:
            return Outcome(UNKNOWN, edge)
        given = _input(g, b, RR.responseFrom, values)
        if given and min(given) < 0:
            raise TrainValueError(f"{key}: the brake response time must not be negative")
        response = max(given) if given else _num(_py(g.value(b, RR.responseDefault))) or 0.0
        grad_node = g.value(b, RR.gradientPath)
        grads = [] if grad_node is None else _gradients(data.objects(focus, shacl_path(g, grad_node)))
        steepest = max(grads, default=0.0)
        limit = min(dists)
        terms = f"{response:g} s response time" + (f", {steepest:g} mm/m gradient" if steepest else "")
        if declared:
            return _declared_outcome(declared, speed, steepest, response, limit, edge, terms, key)
        dec = min(decs) - 9.81 * steepest / 1000
        if dec <= 0:
            return Outcome(
                FAIL, edge, note=f"On a {steepest:g} mm/m gradient the train's deceleration does not stop it."
            )
        v = speed / 3.6
        need = v * response + v * v / (2 * dec)
        est = f"Estimated braking distance from {speed:g} km/h at a mean deceleration of {min(decs):g} m/s²: {need:.0f} m ({terms})"
        if need <= limit:
            return Outcome(PASS, edge, note=f"{est}: compatible on this estimate.")
        meets = math.floor(3.6 * dec * (math.sqrt(response * response + 2 * limit / dec) - response))
        return Outcome(FAIL, edge, note=f"{est}. It meets the {limit:g} m at up to {meets} km/h.")

    def _records(self, node, data, focus, path, kind, fail_missing, fields, values, key) -> Outcome:
        if kind not in ("hasValue", "in"):
            raise EvaluatorError(f"{node}: a rule with compat:field has sh:hasValue or sh:in")

        keyless = [f for f in fields if self.g.value(f, RR.key) is None]

        def sub_key(sub) -> str | None:
            own = self.g.value(sub, RR.key)
            return str(own) if own is not None else key if keyless == [sub] else None

        selects = list(self.g.objects(node, COMPAT.selectBy))
        records = list(data.objects(focus, path))
        results, shown, skipped, slower = [], [], [], []
        for rec in records:
            outs = [self._rule(f, data, rec, values, sub_key(f)) for f in fields]
            checked = [o for o in outs if o.result is not NOT_CHECKED]
            if not checked:
                return Outcome(NOT_CHECKED, [])
            edge = [v for o in checked for v in o.edge]
            sel = [
                self._rule(s, data, rec, self._capped(s, data, focus, values, sub_key(s)), sub_key(s)).result
                for s in selects
            ]
            if FAIL in sel:
                skipped += edge  # the record does not apply to this train (a lower speed)
                if max((o.result for o in checked), key=_WORST.index) is PASS:
                    slower += self._select_values(selects, data, rec)
                continue
            shown += edge  # only the records that apply are named in the finding
            results.append(max((o.result for o in checked), key=_WORST.index))
        if not records:
            if not any(_list(getattr(values.get(sub_key(f) or ""), "value", None)) for f in fields):
                return Outcome(NOT_CHECKED, [])
            return Outcome(FAIL if fail_missing else UNKNOWN, [])
        if not results:  # records, none at the train's speed
            if slower:  # RINF permits the train up to a lower speed: a speed restriction (#383)
                up_to = max(slower)
                return Outcome(FAIL, skipped, note=f"Compatible up to {_show([up_to])} km/h.", up_to=up_to)
            return Outcome(FAIL, skipped)
        pick = min if kind == "hasValue" else max
        return Outcome(pick(results, key=_WORST.index), shown)

    def _select_values(self, selects, data, rec) -> list[float]:
        """The numbers a record is selected by (its load capability speed)."""
        out = []
        for sub in selects:
            path = self.g.value(sub, COMPAT.edgePath)
            if path is not None:
                out += [n for t in data.objects(rec, shacl_path(self.g, path)) if (n := _num(_py(t))) is not None]
        return out

    def _capped(self, sub, data, focus, values, key):
        """rr:capPath on a compat:selectBy: the train value it selects records by is capped at the
        track's value at that path (a train never runs faster than the track allows)."""
        cap_node = self.g.value(sub, RR.capPath)
        cv = values.get(key) if key else None
        if cap_node is None or cv is None:
            return values
        caps = [n for o in data.objects(focus, shacl_path(self.g, cap_node)) if (n := _num(_py(o))) is not None]
        own = [n for v in _list(cv.value) if (n := _num(v)) is not None]
        if not caps or not own:
            return values
        capped = min(min(own), min(caps))
        return {**values, key: cv.model_copy(update={"value": capped})}


def _key(v: Any) -> tuple:
    """A value compared as the store does: true is not 1, 2 is 2.0."""
    n = _num(v)
    return ("n", n) if n is not None else (type(v).__name__, v)


def _en(g: Graph, node, p) -> str | None:
    texts = [o for o in g.objects(node, p) if isinstance(o, Literal)]
    best = [t for t in texts if t.language == "en"] or texts
    return str(best[0]) if best else None


def _show(vals: Iterable[Any], labels: Mapping[str, str] | None = None) -> str:
    """Values for a sentence: an IRI by its label (skos:prefLabel, "1435 mm"), else its last
    segment; a whole number without .0."""

    def one(v: Any) -> str:
        if isinstance(v, str) and ("://" in v or v.startswith("urn:")):
            if labels and v in labels:
                return labels[v]
            return v.rstrip("/").rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v)

    return ", ".join(dict.fromkeys(one(v) for v in vals))


def _signature(data: Graph, focus: URIRef) -> tuple:
    """What the rules can read of ``focus`` in ``data`` (the triples ``data_query`` copied), with
    its intermediate nodes (contact line, load capabilities) replaced by what hangs off them,
    so that two tracks with the same values have the same signature. Features linked to the
    track by an inverse step (its tunnels) count by what they carry too."""

    def node(n, seen: frozenset) -> tuple:
        out = []
        for p, o in data.predicate_objects(n):
            if isinstance(o, Literal) or o in seen or (o, None, None) not in data:
                out.append((p, o))
            else:
                out.append((p, node(o, seen | {o})))
        return tuple(sorted(out, key=repr))

    inverse = tuple(sorted(((p, node(s, frozenset({focus, s}))) for s, p in data.subject_predicates(focus)), key=repr))
    return node(focus, frozenset({focus})), inverse


def sections_query(values: str) -> str:
    """The sections of line of the elements in ``values`` (IRIs), with their national line ids."""
    return f"""PREFIX era: <http://data.europa.eu/949/>
SELECT DISTINCT ?e ?sol ?line WHERE {{
  {{ VALUES ?e {{ {values} }} ?sol era:hasPart ?e }}
  UNION {{ VALUES ?e {{ {values} }} ?e era:isPartOf ?sol }}
  UNION {{ VALUES ?sol {{ {values} }} BIND(?sol AS ?e) }}
  ?sol a era:SectionOfLine .
  OPTIONAL {{ ?sol era:nationalLine/era:lineId ?line }}
}}"""


def data_query(elements: Sequence[str], rule_chains: Sequence[Sequence[Any]]) -> str:
    """One CONSTRUCT of every triple the rules read from ``elements`` (``rule_data.chains``);
    each chain has its own variables, so a branch only fills its own triples."""
    template, branches = [], []
    for c, chain in enumerate(rule_chains):

        def var(i: int, c: int = c) -> str:
            return "?f" if i == 0 else f"?c{c}_{i}"

        steps = [
            f"{var(i + 1)} <{s.predicate}> {var(i)} ." if s.inverse else f"{var(i)} <{s.predicate}> {var(i + 1)} ."
            for i, s in enumerate(chain)
        ]
        template += steps
        branches.append("{ " + " ".join(steps) + " }")
    focus = " ".join(f"<{e}>" for e in elements)
    return f"CONSTRUCT {{ {' '.join(template)} }} WHERE {{ VALUES ?f {{ {focus} }} {' UNION '.join(branches)} }}"


# One N-Triples term: an IRI, a blank node, or a literal with its language or datatype.
_NT_TERM = re.compile(r'<([^>]*)>|_:(\S+)|"((?:[^"\\]|\\.)*)"(?:@([A-Za-z0-9-]+)|\^\^<([^>]*)>)?')


def parse_nt(text: str, graph: Graph, iris: dict[str, URIRef] | None = None) -> None:
    """Add the N-Triples ``text`` (TripleTrail's CONSTRUCT answers) to ``graph``. About five
    times faster than rdflib's parser on the Reporter's data (#285: 9 MB in 0.2 s, not 1.1 s);
    blank node labels are scoped to this ``text``."""
    iris = {} if iris is None else iris
    bnodes: dict[str, BNode] = {}

    def term(m: re.Match):
        iri, bn, lit, lang, dt = m.groups()
        if iri is not None:
            u = iris.get(iri)
            if u is None:
                u = iris[iri] = URIRef(unquote(iri) if "\\" in iri else iri)
            return u
        if bn is not None:
            return bnodes.setdefault(bn, BNode())
        if "\\" in lit:
            lit = unquote(lit)
        return Literal(lit, lang=lang, datatype=URIRef(dt) if dt else None)

    def triples():
        for line in text.split("\n"):
            if not line or line.lstrip().startswith("#"):
                continue
            ts = [term(m) for m in _NT_TERM.finditer(line)]
            if len(ts) != 3:
                raise ValueError(f"not an N-Triples line: {line[:200]}")
            yield ts[0], ts[1], ts[2], graph

    graph.addN(triples())


BATCH = 500  # elements per CONSTRUCT
MAX_LABELS = 50_000  # concept labels kept between requests
# Kept between requests per network build (#365): the rule data of the tracks read, each track's
# signature, and the findings per signature and train. Data that would pass its bound starts the
# cache again; findings that would pass theirs start the findings again.
# Measured on PROD (#365): a triple of rule data takes about 870 bytes and a kept finding about
# 1.5 kB, so these keep a worker's cache near 280 MB: 120,000 triples is some 3,000 tracks
# (Antwerp to Milan reads 75,000), 120,000 findings are two trains on that route.
MAX_TRIPLES = 120_000
MAX_FINDINGS = 120_000
# Queries in flight per report. TripleTrail 0.3.4 does not push the VALUES of the focus into a
# UNION of the chains: one CONSTRUCT with every chain took 1.7 s on PROD whatever the number of
# tracks (even none), one CONSTRUCT per chain about 5 ms, so the chains go one per query.
PARALLEL = 16


NOT_IN_RINF = "http://w3id.org/rinf-routing/ns#NotInRinf"


def not_in_rinf(track: str, sources: Sequence[str] = ()) -> Finding:
    """The finding on a curated track (#225): RINF does not publish it, so its values come from
    public sources and every rule they leave out answers unknown. Unknown, so the track is level
    B at best, and the plan says that part of it is not RINF data."""
    cited = f" ({', '.join(sources)})" if sources else ""
    return Finding(
        rule=NOT_IN_RINF,
        key="notInRinf",
        result=RuleResult.UNKNOWN,
        category=RuleCategory.OPERATIONAL,
        derogable=False,
        message=f"Not in RINF: curated from public sources{cited}.",
        elements=[track],
    )


_new, _set = object.__new__, object.__setattr__


@dataclass
class _Cache:
    """What the reporter keeps of one environment's network build (#365)."""

    built: str | None
    # the rule data of every track read so far: SimpleMemory, a third of the default store's time
    # to fill and no slower to read here (#285)
    graph: Graph = field(default_factory=lambda: Graph(store="SimpleMemory"))
    sig: dict[str, tuple] = field(default_factory=dict)  # track IRI to its signature
    rep: dict[tuple, str] = field(default_factory=dict)  # signature to the track evaluated for it
    found: dict[tuple, list[Finding]] = field(default_factory=dict)  # (signature, train) to findings
    findings: int = 0  # in found


def _opt(v) -> str:
    """A track value as an rr:option's matches name it: a boolean as its literal, true or false
    (severe weather, rinf-atlas#213), anything else as its string."""
    return str(v).lower() if isinstance(v, bool) else str(v)


def _per_track(cache: _Cache) -> int:
    """Triples a track adds to the cache, on average so far (40 on PROD, #365)."""
    return max(1, len(cache.graph) // len(cache.sig)) if cache.sig else 40


def _objects(data: Graph, focus: URIRef) -> Iterable:
    """Every object reachable from ``focus`` in ``data``, and of the features that point at it."""
    seen, todo = {focus}, [focus, *data.subjects(None, focus)]
    while todo:
        n = todo.pop()
        for o in data.objects(n):
            yield o
            if o not in seen and (o, None, None) in data:
                seen.add(o)
                todo.append(o)


def _for_track(f: Finding, track: str) -> Finding:
    """A copy of the validated finding ``f`` on ``track``, made the way pydantic's __copy__ makes
    one (a shallow copy), in a fifth of its time: 68,000 copies on Antwerp to Milan (#365), where
    model_copy took 1 s for fewer (#275)."""
    g = _new(type(f))
    d = f.__dict__.copy()
    d["elements"] = [track]
    _set(g, "__dict__", d)
    _set(g, "__pydantic_fields_set__", f.__pydantic_fields_set__.copy())
    _set(g, "__pydantic_extra__", None)
    _set(g, "__pydantic_private__", None)
    return g


class StopgapReporter:
    """The Reporter (engine.Reporter) until rail:compatibilityReport: reads what the rules need of
    a route's elements from ``net-{env}`` in one query and evaluates them here."""

    def __init__(self, tt: TripleTrail, rules_ttl: str, routing_dataset: str = "routing"):
        self.tt = tt
        self.routing_dataset = routing_dataset
        self._caches: dict[str, _Cache] = {}
        self.graph = Graph().parse(data=rules_ttl, format="turtle")
        self.rules = parse_rules(self.graph)
        self.evaluator = Evaluator(self.graph, self.rules)
        self.chains = rule_data.chains(rules_ttl)
        self.labels: dict[str, str | None] = {}  # concept IRI to its English label (None: has none)

    async def report(self, env: str, route: Route, train: Train) -> dict[str, dict[str, list[Finding]]]:
        return (await self.report_many(env, [route], train))[0]

    async def report_many(
        self, env: str, routes: Sequence[Route], train: Train
    ) -> list[dict[str, dict[str, list[Finding]]]]:
        """``report`` for several routes of one train at once: the routes of one search share most
        of their tracks, so each track's data is read and evaluated once (#275: two plans from
        Antwerp to Milan, 3,255 tracks of which 1,848 distinct)."""
        sol = list(
            dict.fromkeys(
                e.element
                for route in routes
                for e in route.edges
                if e.network_level is NetworkLevel.SECTION_OF_LINE and is_iri(e.element)
            )
        )
        days = {r.meta.get("date") for r in routes}
        day = days.pop() if len(days) == 1 else None  # one search, one date
        section_tracks = await self._section_tracks(env, sol, day) if sol else {}
        per_route: list[tuple[list[str], dict[str, list[str]]]] = []
        for route in routes:
            elements = list(dict.fromkeys(e.element for e in route.edges))
            # an edge without a track (a connector, a border link) names its edge id, which can look
            # like an IRI (urn:rr:link:prod:5#0): no findings
            linked = {
                e.element for e in route.edges if e.network_level in (NetworkLevel.BORDER_LINK, NetworkLevel.CONNECTOR)
            }
            named = [e for e in elements if is_iri(e) and e not in linked]
            own_sol = {e.element for e in route.edges if e.network_level is NetworkLevel.SECTION_OF_LINE}
            tracks = {e: [e] for e in named} | {e: section_tracks[e] for e in own_sol if e in section_tracks}
            per_route.append((elements, tracks))
        focus = list(dict.fromkeys(t for _, tracks in per_route for ts in tracks.values() for t in ts))
        found = await self._findings(env, focus, train) if focus else {}
        return [
            {e: {t: found[t] for t in tracks[e]} if e in tracks else {} for e in elements}
            for elements, tracks in per_route
        ]

    async def findings(self, env: str, tracks: Sequence[str], train: Train) -> dict[str, list[Finding]]:
        """Every rule's findings on each of ``tracks`` (#294: two versions of a track compared)."""
        focus = [t for t in dict.fromkeys(tracks) if is_iri(t)]
        return await self._findings(env, focus, train) if focus else {}

    async def _findings(self, env: str, focus: list[str], train: Train) -> dict[str, list[Finding]]:
        """Every rule's findings on each track of ``focus``. Tracks with the same rule data (the
        same signature) get the same findings. Between requests on the same network build, the
        reporter keeps the tracks' data, each track's signature and the findings per signature
        and train, so a track is read from TripleTrail once and evaluated once per train (#365)."""
        combined = combine(self.rules, train)
        key = train.model_dump_json()
        cache = await self._cache_of(env, focus)
        todo = [t for t in focus if t not in cache.sig]
        _, curated = await asyncio.gather(self._read(env, todo, cache.graph), self._curated(env, focus))
        for t in todo:
            sig = cache.sig[t] = _signature(cache.graph, URIRef(t))
            cache.rep.setdefault(sig, t)
        sigs = {t: cache.sig[t] for t in focus}
        used = list(dict.fromkeys(sigs.values()))
        labels: Mapping[str, str] = {}
        if any((sig, key) not in cache.found for sig in used):
            labels = await self._labels_of(env, self._iris(cache, used), combined)
        # From here on nothing waits, so no other request swaps cache.found under this one.
        missing = [sig for sig in used if (sig, key) not in cache.found]
        if missing:
            if cache.findings + len(missing) * len(self.evaluator.rules) > MAX_FINDINGS:
                cache.found, cache.findings = {}, 0  # a new dict: a request reading the old one keeps it
                missing = used  # the new dict has none of them, also those found before (#450)
            vehicles = {v.id: v.label for v in train.vehicles}
            kinds = group_kinds(train)
            for sig in missing:
                fs = self.evaluator.evaluate(cache.graph, cache.rep[sig], combined, labels, vehicles, kinds)
                cache.found[(sig, key)] = fs
                cache.findings += len(fs)
        kept = cache.found
        found: dict[str, list[Finding]] = {}
        for t in focus:
            # Copies, also for the track evaluated: what is kept must not change when the caller
            # fills in a finding (its dataset) or joins findings (their elements).
            found[t] = [_for_track(f, t) for f in kept[(sigs[t], key)]]
        for t, sources in curated.items():  # #225
            found[t] = [*found[t], not_in_rinf(t, sources)]
        return found

    def _iris(self, cache: _Cache, sigs: Sequence[tuple]) -> set[str]:
        """The IRIs the data of these signatures' tracks names, for their labels."""
        out: set[str] = set()
        for sig in sigs:
            for o in _objects(cache.graph, URIRef(cache.rep[sig])):
                if isinstance(o, URIRef):
                    out.add(str(o))
        return out

    async def _read(self, env: str, focus: list[str], data: Graph) -> None:
        """Add what the rules read of the tracks of ``focus`` to ``data``."""
        if not focus:
            return
        gate = asyncio.Semaphore(PARALLEL)

        async def one(query: str) -> str:
            async with gate:
                return await self.tt.construct(net_dataset(env), query)

        # one query per rule chain and batch of tracks, side by side (tripletrail#987), or one
        # per batch with every chain when RR_TT_SPLIT_VALUES_UNION=0 (tt_compat.py)
        chains = [[c] for c in self.chains] if tt_compat.split_values_union() else [list(self.chains)]
        parts = await asyncio.gather(
            *(one(data_query(focus[i : i + BATCH], group)) for i in range(0, len(focus), BATCH) for group in chains)
        )
        # chains sharing a first step return its triples again: parse each line once (#275). Blank
        # node labels are scoped to their document, so a part with one is parsed on its own.
        iris: dict[str, URIRef] = {}
        plain = [nt for nt in parts if "_:" not in nt]
        parse_nt("\n".join(dict.fromkeys(line for nt in plain for line in nt.splitlines() if line)), data, iris)
        for nt in parts:
            if "_:" in nt:
                parse_nt(nt, data, iris)

    async def _cache_of(self, env: str, focus: Sequence[str]) -> _Cache:
        """What is kept of ``env``'s network build, started again when the network was rebuilt or
        a bound would be passed. A request keeps the cache it started with, so starting again
        never changes it under a request that is waiting on TripleTrail. Without a build to name
        (no build report), nothing is kept."""
        try:
            rows = await self.tt.select(
                self.routing_dataset,
                f"""SELECT ?at WHERE {{ GRAPH <{network_graph(env)}> {{ <{HYBRID}> <{RR_NS}builtAt> ?at }} }}""",
            )
            built = rows[0].get("at") if rows else None
        except Exception as e:  # no routing dataset yet (a test double, a fresh server): no cache
            log.debug("network build of %s not read: %s", env, e)
            built = None
        cache = self._caches.get(env)
        new = sum(t not in cache.sig for t in focus) if cache else 0
        if (
            built is None
            or cache is None
            or cache.built != built
            or (new and len(cache.graph) + _per_track(cache) * new > MAX_TRIPLES)
        ):
            cache = _Cache(built)
            if built is not None:
                self._caches[env] = cache
        return cache

    async def _curated(self, env: str, focus: Sequence[str]) -> dict[str, list[str]]:
        """The curated tracks among ``focus`` (network/curated.py), with their sources."""
        out: dict[str, list[str]] = {}
        # the curated graph only: a few dozen triples, where the default graph took 0.4 s a batch (#275)
        rows = await self.tt.select(
            net_dataset(env),
            f"""SELECT ?t ?s WHERE {{ GRAPH <{CURATED_GRAPH}> {{
  ?t <{RR.curated}> true . OPTIONAL {{ ?t <http://purl.org/dc/terms/source> ?s }} }} }}""",
        )
        wanted = set(focus)
        for r in rows:
            if r["t"] in wanted:
                out.setdefault(r["t"], [])
                if r.get("s"):
                    out[r["t"]].append(r["s"])
        return {t: sorted(set(s)) for t, s in out.items()}

    async def _labels_of(self, env: str, iris: set[str], combined: CombinedTrain) -> dict[str, str]:
        """English labels (skos:prefLabel, else rdfs:label) of the concepts the findings show, read
        from the environment's dataset, where the ERA vocabulary is, and kept between requests. A
        concept without one, or a failed read, shows by its code."""
        iris = set(iris)
        for v in combined.values:
            iris |= {x for x in _list(v.value) if isinstance(x, str) and is_iri(x)}
        todo = sorted(i for i in iris if i not in self.labels and is_iri(i))
        if len(self.labels) + len(todo) > MAX_LABELS:  # IRIs a client sends are kept too: bounded (#289)
            self.labels.clear()
        try:
            for i in range(0, len(todo), BATCH):
                chunk = todo[i : i + BATCH]
                rows = await self.tt.select(
                    env,
                    f"""SELECT ?c ?l WHERE {{ VALUES ?c {{ {" ".join(f"<{c}>" for c in chunk)} }}
  ?c <{SKOS_PREF}>|<{RDFS_LABEL}> ?l FILTER(lang(?l) = "en" || lang(?l) = "") }}""",
                )
                got: dict[str, str] = {}
                for row in rows:
                    got.setdefault(row["c"], row["l"])
                self.labels |= {c: got.get(c) for c in chunk}
        except Exception as e:  # TripleTrail down or no vocabulary: codes instead of labels
            log.warning("concept labels not read: %s", e)
        return {k: v for k, v in self.labels.items() if v and k in iris}

    async def sections(self, env: str, elements: Sequence[str]) -> dict[str, tuple[list[str], list[str]]]:
        """Per element its sections of line and their national line numbers, read from the
        environment's RINF dataset. A track is part of a section by ``era:hasPart`` on the section
        (every country) or ``era:isPartOf`` on the track (not all); a station track hangs off an
        operational point only and has none. The line number is ``era:nationalLine/era:lineId``."""
        named = [e for e in dict.fromkeys(elements) if is_iri(e)]
        out: dict[str, tuple[list[str], list[str]]] = {}
        for i in range(0, len(named), BATCH):
            values = " ".join(f"<{e}>" for e in named[i : i + BATCH])
            rows = await self.tt.select(env, sections_query(values))
            for r in rows:
                sols, lines = out.setdefault(r["e"], ([], []))
                if r["sol"] not in sols:
                    sols.append(r["sol"])
                if r.get("line") and r["line"] not in lines:
                    lines.append(r["line"])
        return {e: (sorted(s), sorted(ln)) for e, (s, ln) in out.items()}

    async def _section_tracks(self, env: str, elements: list[str], day: str | None = None) -> dict[str, list[str]]:
        """The running tracks of the section each section-of-line element is on: the tracks of
        the other section-of-line edges between the same two points (sol-tracks.rq gives one
        edge per running track). A section without tracks is its own element. With ``day`` (an
        ISO date), only the edges valid on it: RINF publishes a network again as new versions of
        its sections and tracks, and another version is no parallel track (#303)."""
        values = " ".join(f"<{e}>" for e in dict.fromkeys(elements))
        valid = ""
        if day:
            d = f'"{validity.iso_day(day)}"^^<http://www.w3.org/2001/XMLSchema#date>'
            valid = f"""
  OPTIONAL {{ ?o rr:validFrom ?f }} OPTIONAL {{ ?o rr:validUntil ?u }}
  FILTER((!BOUND(?f) || ?f <= {d}) && (!BOUND(?u) || ?u >= {d}))"""
        rows = await self.tt.select(
            net_dataset(env),
            f"""PREFIX rr: <{RR}>
SELECT ?el ?t WHERE {{ VALUES ?el {{ {values} }}
  ?e rr:track ?el ; rr:level "sol" ; rr:source ?a ; rr:target ?b .
  ?o rr:level "sol" ; rr:source ?a ; rr:target ?b ; rr:track ?t .{valid} }}""",
        )
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(r["el"], []).append(r["t"])
        return {e: sorted(set(ts)) for e, ts in out.items()}
