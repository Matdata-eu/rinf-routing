"""tripletrail#942 (vehicle values in the query) replaces this module: then the Router passes the
train's values with ``pgr:vehicle`` and writes nothing.

Until then TripleTrail 0.3.4 reads a vehicle's values from the dataset it routes on, so the
Router routes with ``pgr:vehicle <urn:rr:profile:...>``, a node of ``net-{env}``'s default graph
holding the train's combined technical values (ADR 0013, part 2, accepted 2026-12-04):

- only the values of the rules (by their ``compat:vehiclePath``), no label, ids, vehicle names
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
from dataclasses import dataclass
from typing import Any

from ...models import CombinedTrain
from ...network.queries import net_dataset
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


def profile(values: Mapping[str, Any], vehicle_paths: Mapping[str, str]) -> Profile:
    """The profile of a train from its combined values keyed by rule key (``rr:key``).

    Keys that are not a rule's are left out, and so are empty values: a rule the vehicle has no
    value for is not checked (TripleTrail), which is what "no value" means here too."""
    pairs = set()
    for key, value in values.items():
        predicate = vehicle_paths.get(key)
        if predicate is None or value is None:
            continue
        for v in value if isinstance(value, (list, tuple, set)) else [value]:
            pairs.add((predicate, _term(v)))
    canonical = "\n".join(f"<{p}> {t}" for p, t in sorted(pairs))
    iri = PROFILE + hashlib.sha256(canonical.encode()).hexdigest()
    lines = {f"<{iri}> <{p}> {t} ." for p, t in pairs} | {f"<{iri}> <{RDF_TYPE}> <{TRAIN_PROFILE}> ."}
    return Profile(iri, tuple(sorted(lines)))


def from_combined(train: CombinedTrain, vehicle_paths: Mapping[str, str]) -> Profile:
    return profile({v.key: v.value for v in train.values}, vehicle_paths)


async def ensure(tt: TripleTrail, env: str, p: Profile, timeout: float | None = None) -> bool:
    """Write the profile into net-{env} unless it is there. True when it was written."""
    net = net_dataset(env)
    if await tt.select(net, f"SELECT ?p WHERE {{ <{p.iri}> a <{TRAIN_PROFILE}> }} LIMIT 1", timeout=timeout):
        return False
    await tt.update(net, f"INSERT DATA {{ {' '.join(p.triples)} }}", timeout=timeout)
    return True
