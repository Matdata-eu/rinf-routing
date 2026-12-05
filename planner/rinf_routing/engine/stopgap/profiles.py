"""tripletrail#942 (vehicle values in the query) replaces this module: then the Router passes the
train's values with ``pgr:vehicle`` and writes nothing.

Until then TripleTrail 0.3.4 reads a vehicle's values from the dataset it routes on, so the
Router routes with ``pgr:vehicle <urn:rr:profile:...>``, a node of ``net-{env}``'s default graph
holding the train's combined technical values (ADR 0013, part 2, accepted 2026-12-04):

- only the values of the rules (at their ``compat:vehiclePath``, divided by ``compat:factor``), no label, ids, vehicle names
  or driver data (ADR 0007);
- the node, an ``rr:TrainProfile``, is named by the SHA-256 of those values in a canonical form, so the same train in a
  later request finds its node and TripleTrail's cached filter, with no write;
- it is written once, after a lookup shows it is absent. A write that touches a predicate the
  rules read drops TripleTrail's cached filters of that dataset, which is why the node is reused.

A network rebuild replaces the default graph (materialise.publish), which drops every profile;
the next request for a train writes its profile again.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from ...models import CombinedTrain
from ...network.queries import net_dataset
from ...network.rule_data import VehiclePath
from ...network.tiers import group_predicate
from ...tripletrail import TripleTrail

PROFILE = "urn:rr:profile:"
TRAIN_PROFILE = "http://w3id.org/rinf-routing/ns#TrainProfile"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
XSD = "http://www.w3.org/2001/XMLSchema#"


# An absolute IRI as SPARQL's IRIREF allows it, restricted to the schemes vehicle values use.
_IRI = re.compile(r"(?:https?|urn):[^\x00-\x20<>\"{}|^`\\]+")


def _term(v: Any) -> str:
    """A value as an N-Triples term. The values come from the user's vehicles, so an IRI is
    written as one only when it is a well-formed IRIREF; anything else is a string literal
    (JSON escaping is valid SPARQL escaping), never raw SPARQL."""
    if isinstance(v, bool):
        return f'"{str(v).lower()}"^^<{XSD}boolean>'
    if isinstance(v, int):
        return f'"{v}"^^<{XSD}integer>'
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError(f"not a finite number: {v}")
        return f'"{v!r}"^^<{XSD}double>'
    s = str(v)
    if _IRI.fullmatch(s):
        return f"<{s}>"
    return json.dumps(s)


@dataclass(frozen=True)
class Profile:
    iri: str
    triples: tuple[str, ...]  # N-Triples lines, sorted

    @property
    def ntriples(self) -> str:
        return "\n".join(self.triples) + "\n"


def _values(value: Any) -> list:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple, set)) else [value]


def _paths(vehicle_paths: Mapping[str, VehiclePath | str]) -> dict[str, VehiclePath]:
    return {k: v if isinstance(v, VehiclePath) else VehiclePath((v,)) for k, v in vehicle_paths.items()}


def profile(values: Mapping[str, Any], vehicle_paths: Mapping[str, VehiclePath | str]) -> Profile:
    """The profile of a train from its combined values keyed by rule key (``rr:key``).

    Keys that are not a rule's are left out, and so are empty values: a rule the vehicle has no
    value for is not checked (TripleTrail), which is what "no value" means here too.

    A value is written at the end of its rule's vehicle path: a path of several predicates goes
    through intermediate nodes, one per distinct path prefix, shared by the rules that share it
    (``era:configDependentParameter``) and named after the profile (``<iri>-1``, ...). A number
    is divided by the rule's compat:factor, since the combined value is in the track's units and
    TripleTrail multiplies the vehicle's value by the factor. For a rule with ``rr:requires true``
    a train that has the equipment is written as both true and false (it runs where the track
    requires it and where it does not), one that lacks it as false only. For a rule with
    ``rr:option`` the value is the train's choices, written as the track values all of them accept
    (nothing when every choice accepts any track); an unknown choice is a ValueError. A train
    whose value for an input names the rule's rr:notApplicableWhen value (a passenger train for the
    freight train length) gets nothing for that rule either, nor does a train with a value for a
    rule the rr:notApplicableWhen names by rr:rule (axle load when the train has a line category:
    the filter stays permissive and the Reporter gives the exact result per track). A train
    whose values include the rule's compat:noneValue (a diesel or bi-mode train for the energy
    rule) gets nothing for that rule: not applicable, so TripleTrail does not check it. A train
    whose values include the rule's rr:withoutValue (No ETCS installed) is also written with the
    rr:withoutMatches values (levels N, 0 and NTC). The values of rules with rr:anyOf go to their
    group's predicate, which the group's rule reads (ETCS or class B, network/tiers.py)."""
    paths = _paths(vehicle_paths)
    pairs = set()  # (predicates, term)
    for key, value in values.items():
        vp = paths.get(key)
        if vp is None or value is None:
            continue
        vals = _values(value)
        if vp.any_of:
            vp = replace(vp, predicates=(group_predicate(vp.any_of),))
        if any(str(v) in map(str, _values(values.get(k))) for k, v in vp.not_applicable_when):
            continue  # rr:notApplicableWhen: the rule does not concern the train (rinf-atlas#161)
        if any(_values(values.get(k)) for k in vp.judged_by):
            continue  # the train has a line category: the Reporter decides axle load per track (#166)
        if vp.none_values & {str(v) for v in vals}:
            continue  # the train has the rule's none value: not applicable, not checked (#103)
        if vp.requires:
            vals = [True, False] if True in vals else [False] if False in vals else vals
        if vp.options:
            vals = vp.option_values(vals)
        vals = vp.with_aliases(vp.with_without(vals))
        for v in vals:
            if vp.factor and isinstance(v, (int, float)) and not isinstance(v, bool):
                v = float(v) / vp.factor
            pairs.add((vp.predicates, _term(v)))
    canonical = "\n".join(" ".join(f"<{p}>" for p in preds) + f" {t}" for preds, t in sorted(pairs))
    iri = PROFILE + hashlib.sha256(canonical.encode()).hexdigest()
    prefixes = sorted({preds[:n] for preds, _ in pairs for n in range(1, len(preds))})
    node = {(): iri} | {p: f"{iri}-{i + 1}" for i, p in enumerate(prefixes)}
    lines = {f"<{iri}> <{RDF_TYPE}> <{TRAIN_PROFILE}> ."}
    lines |= {f"<{node[p[:-1]]}> <{p[-1]}> <{node[p]}> ." for p in prefixes}
    lines |= {f"<{node[preds[:-1]]}> <{preds[-1]}> {t} ." for preds, t in pairs}
    return Profile(iri, tuple(sorted(lines)))


def from_combined(train: CombinedTrain, vehicle_paths: Mapping[str, VehiclePath | str]) -> Profile:
    return profile({v.key: v.value for v in train.values}, vehicle_paths)


async def ensure(tt: TripleTrail, env: str, p: Profile, timeout: float | None = None) -> bool:
    """Write the profile into net-{env} unless it is there. True when it was written."""
    net = net_dataset(env)
    if await tt.select(net, f"SELECT ?p WHERE {{ <{p.iri}> a <{TRAIN_PROFILE}> }} LIMIT 1", timeout=timeout):
        return False
    await tt.update(net, f"INSERT DATA {{ {' '.join(p.triples)} }}", timeout=timeout)
    return True
