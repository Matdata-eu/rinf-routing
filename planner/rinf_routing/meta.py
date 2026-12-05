"""The rules in /api/meta, with the vehicle parameters the vehicle editor draws (issue #90).

What a rule reads from a vehicle comes from ``rules/rules.ttl``: the last step of its
``compat:vehiclePath`` (or its one ``compat:field``'s), its label, ``rr:paramGroup``, ``rr:unit``
and ``rr:datatype``. What the ERA vocabulary says (the code list of a concept parameter, English
labels, the vehicle property's comment) comes from TripleTrail: the code list is the SKOS scheme
of the track property the rule compares with (``era:inSkosConceptScheme``), as RINF Atlas reads
it. The vocabulary is read once and kept; while TripleTrail cannot be reached the parameters are
served without it and the next request tries again.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass

from rdflib import Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, RDFS, SH, XSD

from .models import Meta, ParamValue, RuleInfo, VehicleParam
from .network.queries import is_iri
from .rules import COMPAT, RR, Rule, parse_rules
from .train import combine_by
from .tripletrail import TripleTrail

log = logging.getLogger("rinf_routing.meta")
ERA = "http://data.europa.eu/949/"
SKOS = "http://www.w3.org/2004/02/skos/core#"


@dataclass
class _Param:
    """A VehicleParam before the vocabulary: which track property gives its code list."""

    param: VehicleParam
    edge_predicate: str | None
    none_values: list[str]
    without: tuple[str, str] | None  # rr:withoutValue and its rr:withoutLabel (No ETCS installed)


def _last(g: Graph, path) -> str | None:
    """The last predicate of a SHACL path that is an IRI or a sequence of IRIs."""
    if isinstance(path, URIRef):
        return str(path)
    if path is not None and (path, RDF.first, None) in g:
        items = list(Collection(g, path))
        return str(items[-1]) if items and isinstance(items[-1], URIRef) else None
    return None


def _en(g: Graph, s, p) -> str | None:
    texts = [o for o in g.objects(s, p) if isinstance(o, Literal)]
    best = [t for t in texts if t.language == "en"] or [t for t in texts if not t.language]
    return str(best[0]) if best else None


def _params(g: Graph, rules: list[Rule]) -> dict[str, _Param]:
    out = {}
    for r in rules:
        node = URIRef(r.iri)
        # a record rule reads the train's value through its one field without an rr:key (a field
        # with one reads an rr:Input, raised pantographs' spacing)
        fields = [f for f in g.objects(node, COMPAT.field) if g.value(f, RR.key) is None]
        own = fields[0] if len(fields) == 1 else node
        path = _last(g, g.value(own, COMPAT.vehiclePath))
        if path is None:
            continue
        if r.kind == "number":
            datatype = "integer" if g.value(node, RR.datatype) == XSD.integer else "decimal"
        elif r.kind == "boolean":
            datatype = "boolean"
        else:
            datatype = "concept"
        out[r.key] = _Param(
            VehicleParam(
                key=r.key,
                path=path,
                label=r.label,
                datatype=datatype,
                unit=str(g.value(node, RR.unit)) if g.value(node, RR.unit) is not None else None,
                era_factor=float(f) if (f := g.value(own, COMPAT.factor)) is not None else None,
                multiple=datatype == "concept",
                comment=_en(g, node, RDFS.comment),
                group=_en(g, node, RR.paramGroup) or r.group.capitalize(),
                combine_by=combine_by(r),
            ),
            _last(g, g.value(own, COMPAT.edgePath)),
            [str(n) for n in g.objects(node, COMPAT.noneValue)],
            (str(w), _en(g, node, RR.withoutLabel) or "None")
            if (w := g.value(node, RR.withoutValue)) is not None
            else None,
        )
    return out


def _inputs(g: Graph, rule: URIRef, inputs: set[str]) -> list[str]:
    """The rr:Input keys a rule reads: an rr:key on its compat:selectBy or compat:field nodes
    (maximum speed for the load capabilities, pantograph spacing for raised pantographs), and the
    inputs its rr:brakingDistance takes the speed and declared stopping distance from."""
    subs = [*g.objects(rule, COMPAT.field), *g.objects(rule, COMPAT.selectBy)]
    subs += [s for f in list(subs) for s in g.objects(f, COMPAT.selectBy)]
    subs += [
        s
        for b in g.objects(rule, RR.brakingDistance)
        for p in (RR.speedFrom, RR.declaredFrom, RR.stoppingDistanceFrom, RR.stoppingSpeedFrom)
        for s in g.objects(b, p)
    ]
    keys = [str(k) for s in subs if (k := g.value(s, RR.key)) is not None and str(k) in inputs]
    return list(dict.fromkeys(keys))


class MetaBuilder:
    """Builds the rules part of /api/meta once, and adds the ERA vocabulary when it can."""

    def __init__(self, rules_ttl: str):
        self.graph = Graph().parse(data=rules_ttl, format="turtle")
        every = parse_rules(self.graph)
        self.rules = [r for r in every if not r.is_input]
        self.params = _params(self.graph, every)
        self.inputs = {
            r.key: _inputs(self.graph, URIRef(r.iri), {i.key for i in every if i.is_input}) for r in self.rules
        }
        read = {k for ks in self.inputs.values() for k in ks}
        self.free_inputs = [r for r in every if r.is_input and r.key not in read]
        self.vocabulary: dict[str, dict] | None = None

    def input_infos(self) -> list[VehicleParam]:
        """The rr:Inputs no rule lists among its vehicle values (#349): every value the vehicle
        and train editors can still offer, a choice with its rr:option values."""
        g, out = self.graph, []
        for r in self.free_inputs:
            p = self.params.get(r.key)
            if p is None:
                continue
            param = p.param.model_copy(deep=True)
            node = URIRef(r.iri)
            opts = sorted(g.objects(node, RR.option), key=lambda o: int(g.value(o, SH.order) or 0))
            param.values = [
                ParamValue(iri=str(c), label=_en(g, o, RDFS.label) or str(c).rsplit("#", 1)[-1])
                for o in opts
                if (c := g.value(o, RR.choice)) is not None
            ]
            param.scope = r.scope
            param.order = int(o) if (o := g.value(node, RR.order)) is not None else None
            out.append(param)
        return sorted(out, key=lambda i: i.order if i.order is not None else 10**6)

    def rule_infos(self) -> list[RuleInfo]:
        voc = self.vocabulary or {}
        out = []
        for r in self.rules:
            vehicle = []
            for p in filter(None, [self.params.get(k) for k in (r.key, *self.inputs[r.key])]):
                param = p.param.model_copy(deep=True)
                info = voc.get(param.path) or {}
                param.comment = info.get("comment") or param.comment
                if param.datatype == "concept":
                    labels = voc.get("labels", {})
                    concepts = voc.get("schemes", {}).get(p.edge_predicate or "", [])
                    own = {*p.none_values, *([p.without[0]] if p.without else [])}
                    param.values = (
                        [ParamValue(iri=p.without[0], label=p.without[1], without=True, without_label=p.without[1])]
                        if p.without
                        else []
                    )
                    param.values += [
                        ParamValue(iri=n, label=labels.get(n, n.rsplit("/", 1)[-1]), none=True) for n in p.none_values
                    ]
                    param.values += [
                        ParamValue(iri=c, label=labels.get(c, c.rsplit("/", 1)[-1])) for c in concepts if c not in own
                    ]
                vehicle.append(param)
            out.append(
                RuleInfo(
                    iri=r.iri,
                    key=r.key,
                    label=r.label,
                    category=r.category,
                    derogable=r.derogable,
                    scope=r.scope,
                    mitigation=list(r.mitigation),
                    help=_en(self.graph, URIRef(r.iri), RDFS.comment),
                    order=int(o) if (o := self.graph.value(URIRef(r.iri), RR.order)) is not None else None,
                    vehicle=vehicle,
                    estimate_without=r.estimate_without,
                    estimate_note=r.estimate_note,
                )
            )
        # rr:order (shared with RINF Atlas); a rule without one comes last, in file order
        return sorted(out, key=lambda i: i.order if i.order is not None else 10**6)

    async def load_vocabulary(self, tt: TripleTrail, dataset: str) -> bool:
        """Read the code lists, labels and comments from ``dataset``; False when it failed."""
        if self.vocabulary is not None:
            return True
        edge = sorted({p.edge_predicate for p in self.params.values() if p.edge_predicate and is_iri(p.edge_predicate)})
        vehicle = sorted({p.param.path for p in self.params.values() if is_iri(p.param.path)})
        try:
            schemes: dict[str, list[str]] = {}
            if edge:
                rows = await tt.select(
                    dataset,
                    f"""SELECT DISTINCT ?p ?c WHERE {{ VALUES ?p {{ {" ".join(f"<{p}>" for p in edge)} }}
  ?p <{ERA}inSkosConceptScheme> ?s . ?c <{SKOS}inScheme> ?s .
  FILTER NOT EXISTS {{ ?c <http://www.w3.org/2002/07/owl#deprecated> true }} }}""",
                )
                for row in rows:
                    schemes.setdefault(row["p"], []).append(row["c"])
            concepts = sorted(
                {c for cs in schemes.values() for c in cs} | {n for p in self.params.values() for n in p.none_values}
            )
            labels: dict[str, str] = {}
            for i in range(0, len(concepts), 500):
                chunk = " ".join(f"<{c}>" for c in concepts[i : i + 500] if is_iri(c))
                if not chunk:
                    continue
                rows = await tt.select(
                    dataset,
                    f"""SELECT ?c ?l WHERE {{ VALUES ?c {{ {chunk} }} ?c <{SKOS}prefLabel>|<{RDFS}label> ?l
  FILTER(lang(?l) = "en" || lang(?l) = "") }}""",
                )
                for row in rows:
                    labels.setdefault(row["c"], row["l"])
            comments: dict[str, dict] = {}
            if vehicle:
                rows = await tt.select(
                    dataset,
                    f"""SELECT ?p ?c WHERE {{ VALUES ?p {{ {" ".join(f"<{p}>" for p in vehicle)} }}
  ?p <{RDFS}comment> ?c FILTER(lang(?c) = "en" || lang(?c) = "") }}""",
                )
                for row in rows:
                    comments.setdefault(row["p"], {"comment": row["c"]})
        except Exception as e:  # TripleTrail down or the dataset missing: serve without, try later
            log.warning("ERA vocabulary for /api/meta not read: %s", e)
            return False
        for v in schemes.values():
            v.sort(key=lambda c: (labels.get(c, c).casefold(), c))
        self.vocabulary = {"schemes": schemes, "labels": labels, **comments}
        return True


def etag(meta: Meta) -> str:
    return (
        '"' + hashlib.sha256(json.dumps(meta.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()[:32] + '"'
    )
