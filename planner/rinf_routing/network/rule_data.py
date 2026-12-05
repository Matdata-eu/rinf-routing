"""What the compatibility rules read, copied into ``net-{env}`` (ADR 0013, issue #44).

TripleTrail 0.3.4 validates an edge's focus node (``pgr:focus "c_track"``, the track behind the
edge) against the rules only in the default graph of the dataset it routes on. The network build
therefore copies, from the union of ``prod``/``uat``, every triple a rule's ``compat:edgePath``
reaches from a track, and loads the rules file itself as the named graph ``RULES_GRAPH``
(``pgr:rules`` reads it by name, and ``compat:rank`` paths are read there too).

The paths come from ``rules/rules.ttl``, so a new rule needs no code here (ADR 0005). Each path
is split into chains of steps (a predicate, or its inverse); a chain of n steps gives n CONSTRUCT
queries, one per step, each copying the triples of that step for every track. Sub-rules
(``compat:field``, ``compat:selectBy``) start at the record their rule's path reaches, so their
chains continue the rule's. Repeated paths (``sh:zeroOrMorePath`` and the like) have no bounded
copy and are refused, so a rule that needs one fails the build loudly instead of filtering
nothing.
"""

from __future__ import annotations

import itertools
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path

from rdflib import RDF, XSD, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

from ..config import get_settings
from ..tripletrail import TripleTrail

COMPAT = Namespace("http://w3id.org/tripletrail/compat#")
SH = Namespace("http://www.w3.org/ns/shacl#")
RR = Namespace("http://w3id.org/rinf-routing/ns#")
# What a focus node (an rr:track) can be: PROD types tracks era:Track and era:RunningTrack
# (408,710 running tracks, 38,417 tracks on 2026-12-04), micro graphs also era:Siding.
TRACK_CLASSES = tuple("http://data.europa.eu/949/" + c for c in ("Track", "RunningTrack", "Siding"))

# The named graph of net-{env} holding rules/rules.ttl; pgr:rules names it.
RULES_GRAPH = "http://w3id.org/rinf-routing/graph/rules"
# The named graph of net-{env} recording the facts the build derived (rr:impliedValue, #126): the
# same triples are in the default graph, where TripleTrail's filter reads them.
DERIVED_GRAPH = "http://w3id.org/rinf-routing/graph/derived"

# rules/rules.ttl in a checkout (planner/rinf_routing/network -> repository root).
_REPO_RULES = Path(__file__).resolve().parents[3] / "rules" / "rules.ttl"


class UnsupportedPath(ValueError):
    """A SHACL path the build cannot copy a bounded subgraph for."""


@dataclass(frozen=True, order=True)
class Step:
    predicate: str
    inverse: bool = False


Chain = tuple[Step, ...]

XSD_BOOLEAN = "http://www.w3.org/2001/XMLSchema#boolean"
# era:notApplicable: a RINF feature names the parameters that do not apply to it
NOT_APPLICABLE = "http://data.europa.eu/949/notApplicable"


def rules_path() -> Path:
    """The rules file: the configured RR_RULES_PATH when it exists (the image's /app/rules/rules.ttl), else
    the checkout's."""
    configured = get_settings().rules_path
    return Path(configured) if Path(configured).exists() else _REPO_RULES


def read_rules() -> str:
    return rules_path().read_text()


def _alternatives(g: Graph, node) -> list[Chain]:
    """A SHACL path as the step chains it may follow (an alternative path gives several)."""
    if isinstance(node, URIRef):
        return [(Step(str(node)),)]
    if (node, RDF.first, None) in g:
        parts = [_alternatives(g, item) for item in Collection(g, node)]
        return [tuple(itertools.chain.from_iterable(combo)) for combo in itertools.product(*parts)]
    if (inner := g.value(node, SH.inversePath)) is not None:
        return [tuple(Step(s.predicate, not s.inverse) for s in reversed(c)) for c in _alternatives(g, inner)]
    if (alts := g.value(node, SH.alternativePath)) is not None:
        return [c for item in Collection(g, alts) for c in _alternatives(g, item)]
    for repeated in (SH.zeroOrMorePath, SH.oneOrMorePath, SH.zeroOrOnePath):
        if g.value(node, repeated) is not None:
            raise UnsupportedPath(f"{repeated.fragment} in a compat:edgePath cannot be copied into net-{{env}}")
    raise UnsupportedPath(f"not a SHACL path: {node}")


def chains(rules_ttl: str) -> list[Chain]:
    """Every chain of steps a rule (or a sub-rule, after its rule's path) reads from a track, and the
    rr:impliedValue paths, which the evaluator reads from the same node as the rule's own path."""
    plain, implied = _walk(rules_ttl)
    return sorted(plain | set(implied))


def implied_only(rules_ttl: str) -> dict[Chain, frozenset[str]]:
    """The chains read only for an rr:impliedValue, with the rr:when values (N3) it looks for.
    Copying such a chain needs only the triples that end in one of them: a track's
    era:notApplicable names dozens of parameters (6.5 M triples on PROD), the rules look for a few
    (issue #136)."""
    plain, implied = _walk(rules_ttl)
    every = plain | set(implied)
    needed = {c[:n] for c in every for n in range(1, len(c))} | plain  # read in full by another chain
    return {c: frozenset(v) for c, v in implied.items() if c not in needed and None not in v}


def unknown_values(rules_ttl: str) -> dict[Chain, frozenset[str]]:
    """The chains whose last values say nothing (rr:unknownValue, N3), left out of the copy so
    TripleTrail's filter never excludes an edge for them: a curve radius of 0. A chain another
    rule reads too keeps the values that rule does not declare unknown."""
    g = Graph().parse(data=rules_ttl, format="turtle")
    subs = set(g.objects(None, COMPAT.field)) | set(g.objects(None, COMPAT.selectBy))
    per: dict[Chain, frozenset[str]] = {}
    for rule in [*g.subjects(RDF.type, COMPAT.Rule), *g.subjects(RDF.type, RR.Input)]:
        path = g.value(rule, COMPAT.edgePath)
        if rule in subs or path is None:
            continue
        void = frozenset(v.n3() for v in g.objects(rule, RR.unknownValue))
        for c in _alternatives(g, path):
            per[c] = per[c] & void if c in per else void
    return {c: v for c, v in per.items() if v}


def _walk(rules_ttl: str) -> tuple[set[Chain], dict[Chain, set[str | None]]]:
    """The chains of the rules' own paths, and those of their implied values with the values."""
    g = Graph().parse(data=rules_ttl, format="turtle")
    subs = set(g.objects(None, COMPAT.field)) | set(g.objects(None, COMPAT.selectBy))
    out: set[Chain] = set()
    implied: dict[Chain, set[str | None]] = {}

    def imply(chains, imp) -> None:
        when = g.value(imp, RR.when)
        for c in chains:
            if c:
                implied.setdefault(c, set()).add(when.n3() if when is not None else None)

    def walk(rule, prefix: Chain) -> None:
        path = g.value(rule, COMPAT.edgePath)
        here = [prefix + c for c in _alternatives(g, path)] if path is not None else [prefix]
        out.update(c for c in here if c)
        for c in here:  # RINF's own "does not apply here" for the parameter (architect, rinf-atlas#212)
            if c and not c[-1].inverse:
                implied.setdefault(c[:-1] + (Step(NOT_APPLICABLE),), set()).add(f"<{c[-1].predicate}>")
        for b in g.objects(rule, RR.brakingDistance):  # speed and gradient, read beside the rule's path
            for p in (RR.speedPath, RR.gradientPath):
                if (extra := g.value(b, p)) is not None:
                    out.update(prefix + c for c in _alternatives(g, extra))
        for check in g.objects(rule, RR.checkPath):  # specific checks (rinf-atlas#162)
            at = [prefix + c for c in _alternatives(g, check)]
            out.update(at)
            for w in g.objects(rule, RR.checkWhere):  # read on what the check path reaches (#214)
                out.update(c + a for c in at for a in _alternatives(g, g.value(w, RR.path)))
        for imp in g.objects(rule, RR.impliedValue):
            imply([prefix + c for c in _alternatives(g, g.value(imp, RR.path))], imp)
        for sel in g.objects(rule, COMPAT.selectBy):  # the cap is read beside the rule's path
            if (cap := g.value(sel, RR.capPath)) is not None:
                out.update(prefix + c for c in _alternatives(g, cap))
        for link in g.objects(rule, RR.linked):  # linked features: their type, their implied values
            reach = [prefix + c for c in _alternatives(g, g.value(link, RR.path))]
            out.update(c + (Step(str(RDF.type)),) for c in reach)
            for imp in g.objects(rule, RR.impliedValue):
                imply([c + a for c in reach for a in _alternatives(g, g.value(imp, RR.path))], imp)
        for sub in itertools.chain(g.objects(rule, COMPAT.field), g.objects(rule, COMPAT.selectBy)):
            for c in here:
                walk(sub, c)

    rules = [*g.subjects(RDF.type, COMPAT.Rule), *g.subjects(RDF.type, RR.Input)]
    for rule in rules:
        if rule not in subs:
            walk(rule, ())
    return out, implied


def _triple(step: Step, a: str, b: str) -> str:
    return f"?{b} <{step.predicate}> ?{a} ." if step.inverse else f"?{a} <{step.predicate}> ?{b} ."


def queries(
    rule_chains: list[Chain],
    focus_classes: tuple[str, ...] = TRACK_CLASSES,
    only: dict[Chain, frozenset[str]] | None = None,
    skip: dict[Chain, frozenset[str]] | None = None,
) -> list[str]:
    """One CONSTRUCT per distinct chain prefix, copying its last step for every focus node. A
    chain in ``only`` is copied only where its last node is one of the given values (N3), a chain
    in ``skip`` without the given values (rr:unknownValue)."""
    prefixes = sorted({c[:n] for c in rule_chains for n in range(1, len(c) + 1)})
    kinds = " ".join(f"<{c}>" for c in focus_classes)
    out = []
    for p in prefixes:
        pattern = [f"VALUES ?kind {{ {kinds} }} ?x0 a ?kind ."]
        pattern += [_triple(s, f"x{i}", f"x{i + 1}") for i, s in enumerate(p)]
        last = pattern[-1]
        if only and p in only:
            pattern.insert(0, f"VALUES ?x{len(p)} {{ {' '.join(sorted(only[p]))} }}")
        if skip and p in skip:
            pattern.append(f"FILTER(?x{len(p)} NOT IN ({', '.join(sorted(skip[p]))}))")
        if not p[-1].inverse:
            # a boolean in its canonical form: Austria writes "0"^^xsd:boolean and "1", which
            # TripleTrail's sh:in would not take for false and true (rinf-atlas#214)
            n = len(p)
            pattern.append(
                f"BIND(IF(isLiteral(?x{n}) && DATATYPE(?x{n}) = <{XSD_BOOLEAN}>, IF(?x{n}, true, false), ?x{n}) AS ?v)"
            )
            last = f"?x{n - 1} <{p[-1].predicate}> ?v ."
        out.append(f"CONSTRUCT {{ {last} }} WHERE {{ {' '.join(pattern)} }}")
    return out


def implied_queries(rules_ttl: str, focus_classes: tuple[str, ...] = TRACK_CLASSES) -> list[str]:
    """One CONSTRUCT per rr:impliedValue whose rr:path ends at a node the rule's edge path passes
    (all steps but the last are a prefix of the edge path): where a track has rr:when at the end of
    rr:path and nothing on the edge path from that node, the rest of the edge path is written with
    rr:value at its end (issue #126). A node the edge path still has to reach is minted as
    ``urn:rr:derived:<md5>`` from the node and the predicates leading to it, so the same track
    always gets the same one (renaming a predicate on that path renames the node). So TripleTrail sees "not electrified" as the energy rule's noneValue,
    red tail lights' notApplicable as false and ETCS's as level N, like the evaluator. Never over
    a stated value. Other shapes are left to the evaluator."""
    g = Graph().parse(data=rules_ttl, format="turtle")
    kinds = " ".join(f"<{c}>" for c in focus_classes)
    out = set()
    for rule, imp in g.subject_objects(RR.impliedValue):
        edge, path = g.value(rule, COMPAT.edgePath), g.value(imp, RR.path)
        when, value = g.value(imp, RR.when), g.value(imp, RR.value)
        if edge is None or path is None or when is None or value is None:
            continue
        for e in _alternatives(g, edge):
            for p in _alternatives(g, path):
                k = len(p) - 1  # the node rr:path's last step leaves from
                rest = e[k:]
                if e[:k] != p[:k] or not rest or p[-1].inverse or any(s.inverse for s in rest):
                    continue
                pattern = [f"VALUES ?kind {{ {kinds} }} ?x0 a ?kind ."]
                pattern += [_triple(s, f"x{i}", f"x{i + 1}") for i, s in enumerate(p[:-1])]
                n = f"?x{k}"
                pattern.append(f"{n} <{p[-1].predicate}> {when.n3()} .")
                pattern.append(f"FILTER NOT EXISTS {{ {n} <{rest[0].predicate}> ?stated }}")
                nodes = [n]
                for i in range(1, len(rest)):
                    key = "|".join(s.predicate for s in rest[:i])
                    pattern.append(f'BIND(IRI(CONCAT("urn:rr:derived:", MD5(CONCAT(STR({n}), "|{key}")))) AS ?d{i})')
                    nodes.append(f"?d{i}")
                objects = [*nodes[1:], value.n3()]
                template = " ".join(f"{a} <{s.predicate}> {b} ." for a, s, b in zip(nodes, rest, objects))
                out.add(f"CONSTRUCT {{ {template} }} WHERE {{ {' '.join(pattern)} }}")
    return sorted(out)


@dataclass(frozen=True)
class VehiclePath:
    """Where a rule reads the vehicle's value: a sequence of predicates from the vehicle node, and
    the compat:factor TripleTrail multiplies the vehicle's value by (None: 1)."""

    predicates: tuple[str, ...]
    factor: float | None = None
    # rr:requires true: the track says whether it requires the equipment, the vehicle whether it
    # has it (compat:constraint sh:in over booleans). A vehicle that has it runs on tracks that
    # require it and on those that do not, so the profile writes true as both true and false.
    requires: bool = False
    # rr:option: the train's value is a list of rr:choice IRIs, each accepting the track values
    # rr:matches and rr:maybe, or every value of the rule's options with rr:anyTrack true (None).
    options: tuple[tuple[str, frozenset[str | bool] | None], ...] = ()
    # compat:noneValue: a train whose values include one makes the rule not applicable (#103), so
    # the profile writes nothing for it and TripleTrail does not check it.
    none_values: frozenset[str] = frozenset()
    # rr:withoutValue (No ETCS installed): a train whose values include it also runs where the
    # track has one of the rr:withoutMatches values (levels N, 0 and NTC), so the profile writes them.
    without: str | None = None
    without_matches: frozenset[str] = frozenset()
    # rr:anyOf (ETCS or class B): the group's name; the profile writes the values of all the
    # group's rules at the group's predicate (network/tiers.py), with a withoutValue's matches too.
    any_of: str | None = None
    # rr:notApplicableWhen: (input key, value) pairs; a train whose value for the key includes the
    # value is not concerned (a passenger train and the freight length), so nothing is written.
    not_applicable_when: tuple[tuple[str, str], ...] = ()
    # rr:notApplicableWhen [ rr:rule ... ]: keys of other rules; a train with a value for one of them
    # gets nothing for this rule, and the Reporter decides per track (line category, rinf-atlas#166)
    judged_by: tuple[str, ...] = ()
    # rr:valueAlias: a vehicle value that stands for a track value (ERATV's axle counters is RINF's
    # wheel detector), so the profile writes the track value too.
    aliases: tuple[tuple[str, str], ...] = ()

    def with_aliases(self, values: list) -> list:
        """The train's values plus the track value each rr:valueAlias stands for."""
        have = {str(v) for v in values}
        return values + sorted({same for alias, same in self.aliases if alias in have} - have)

    def with_without(self, values: list) -> list:
        """The train's values plus rr:withoutMatches when they include the rule's withoutValue."""
        if self.without is None or self.without not in {str(v) for v in values}:
            return values
        return values + sorted(self.without_matches - {str(v) for v in values})

    def option_values(self, choices: list) -> list[str | bool]:
        """The track values every picked choice accepts: the intersection of their sets, none
        when every choice accepts any track (the rule is then not checked). An unknown choice
        is a ValueError."""
        known = dict(self.options)
        every = frozenset().union(*(m for m in known.values() if m is not None))
        sets = []
        for c in choices:
            if c not in known:
                raise ValueError(f"unknown choice {c!r}")
            sets.append(known[c])
        if all(m is None for m in sets):
            return []
        return sorted(frozenset.intersection(*(every if m is None else m for m in sets)), key=str)


def _options(g: Graph, rule) -> tuple[tuple[str, frozenset[str | bool] | None], ...]:
    out = []
    for o in g.objects(rule, RR.option):
        any_track = g.value(o, RR.anyTrack)
        # a boolean track value (severe weather, rinf-atlas#213) stays a boolean, so the profile
        # writes it as xsd:boolean
        accepted = frozenset(
            x.toPython() if isinstance(x, Literal) and x.datatype == XSD.boolean else str(x)
            for p in (RR.matches, RR.maybe)
            for x in g.objects(o, p)
        )
        out.append((str(g.value(o, RR.choice)), None if any_track is not None and any_track.toPython() else accepted))
    return tuple(sorted(out, key=lambda x: x[0]))


def _vehicle_path(g: Graph, node) -> VehiclePath | None:
    path = g.value(node, COMPAT.vehiclePath)
    factor = g.value(node, COMPAT.factor)
    if isinstance(path, URIRef):
        predicates: tuple[str, ...] = (str(path),)
    elif path is not None and (path, RDF.first, None) in g:
        items = list(Collection(g, path))
        if not all(isinstance(i, URIRef) for i in items):
            raise UnsupportedPath(f"a compat:vehiclePath that is not a list of predicates: {path}")
        predicates = tuple(str(i) for i in items)
    else:
        return None
    return VehiclePath(predicates, float(factor) if factor is not None else None)


def value_aliases(g: Graph, rule) -> tuple[tuple[str, str], ...]:
    """A rule's rr:valueAlias pairs: (the vehicle value, the track value it stands for)."""
    return tuple(
        sorted((str(g.value(a, RR.value)), str(g.value(a, RR.sameAs))) for a in g.objects(rule, RR.valueAlias))
    )


def vehicle_paths(rules_ttl: str) -> dict[str, VehiclePath]:
    """Rule key to where the rule reads the vehicle's value (profiles, ADR 0013).

    A rule with compat:field sub-rules and no vehiclePath of its own (line category, axle load)
    reads the train's value through its one field without an rr:key (a field with one reads an
    rr:Input, written under the input's own key: raised pantographs' spacing). A rule with several
    such fields is left out: the combined train gives one value per rule key. An rr:Input (maximum speed) is not checked on its own, but the
    selectBy sub-rules read its value under its vehiclePath, so the profile writes it too."""
    g = Graph().parse(data=rules_ttl, format="turtle")
    subs = set(g.objects(None, COMPAT.field)) | set(g.objects(None, COMPAT.selectBy))
    out = {}
    rules = [*g.subjects(RDF.type, COMPAT.Rule), *g.subjects(RDF.type, RR.Input)]
    for rule in rules:
        key = g.value(rule, RR.key)
        if key is None or rule in subs or (rule, RR.brakingDistance, None) in g:
            continue  # a braking distance rule is the evaluator's alone: compat cannot compute it
        if g.value(rule, RR.checkOnly) == Literal(True):
            continue  # nothing to compare: only the evaluator's specific check (rinf-atlas#212)
        vp = _vehicle_path(g, rule)
        fields = list(g.objects(rule, COMPAT.field))
        own = [f for f in fields if g.value(f, RR.key) is None]  # a field with rr:key reads an input
        if vp is None and len(own) == 1:
            vp = _vehicle_path(g, own[0])
        if vp is not None:
            requires = g.value(rule, RR.requires)
            out[str(key)] = replace(
                vp,
                requires=bool(requires is not None and requires.toPython() is True),
                options=_options(g, rule),
                none_values=frozenset(str(v) for v in g.objects(rule, COMPAT.noneValue)),
                without=str(w) if (w := g.value(rule, RR.withoutValue)) is not None else None,
                without_matches=frozenset(str(v) for v in g.objects(rule, RR.withoutMatches)),
                any_of=str(a) if (a := g.value(rule, RR.anyOf)) is not None else None,
                aliases=value_aliases(g, rule),
                not_applicable_when=not_applicable_when(g, rule),
                judged_by=judged_by(g, rule),
            )
    return out


def not_applicable_when(g: Graph, rule) -> tuple[tuple[str, str], ...]:
    """A rule's rr:notApplicableWhen pairs: (the input's rr:key, the value that excludes the train)."""
    out = []
    for n in g.objects(rule, RR.notApplicableWhen):
        if g.value(n, RR.rule) is not None:
            continue  # judged_by
        k, v = g.value(n, RR.key), g.value(n, RR.value)
        if k is None or v is None:
            raise UnsupportedPath(f"{rule}: rr:notApplicableWhen needs rr:key and rr:value")
        out.append((str(k), str(v)))
    return tuple(sorted(out))


def judged_by(g: Graph, rule) -> tuple[str, ...]:
    """The rr:key of each rule named by rr:notApplicableWhen [ rr:rule ... ]."""
    out = []
    for n in g.objects(rule, RR.notApplicableWhen):
        other = g.value(n, RR.rule)
        if other is None:
            continue
        key = g.value(other, RR.key)
        if key is None:
            raise UnsupportedPath(f"{rule}: rr:notApplicableWhen names {other}, which has no rr:key")
        out.append(str(key))
    return tuple(sorted(out))


@dataclass
class RuleData:
    ntriples: str  # empty when the triples went to a sink
    stats: dict
    derived: str = ""  # implied values (N-Triples), also in ntriples or the sink


async def load(
    tt: TripleTrail,
    env: str,
    rules_ttl: str,
    timeout: float | None = None,
    sink: Callable[[str], Awaitable[None]] | None = None,
) -> RuleData:
    """The triples the rules read from every track of ``env``, as N-Triples. With ``sink``, each
    query's triples go to it as they come and are not kept: on PROD they are millions (#136)."""
    rule_chains = chains(rules_ttl)
    qs = queries(rule_chains, only=implied_only(rules_ttl), skip=unknown_values(rules_ttl))
    seen: set[int] = set()  # hashes, for the count of distinct triples
    kept: list[str] = []
    derived: set[str] = set()

    async def take(text: str, implied: bool) -> None:
        lines = [line for line in text.splitlines() if line.strip()]
        seen.update(hash(line) for line in lines)
        if implied:
            derived.update(lines)
        if not lines:
            return
        if sink is not None:
            await sink("\n".join(lines) + "\n")
        else:
            kept.extend(lines)

    for q in qs:
        await take(await tt.construct(env, q, timeout=timeout), False)
    copied = len(seen)
    for q in implied_queries(rules_ttl):
        await take(await tt.construct(env, q, timeout=timeout), True)
    stats = {"paths": len(rule_chains), "queries": len(qs), "triples": copied, "derived": len(derived)}
    ntriples = "\n".join(sorted(set(kept))) + "\n" if sink is None else ""
    return RuleData(ntriples, stats, "\n".join(sorted(derived)) + "\n" if derived else "")
