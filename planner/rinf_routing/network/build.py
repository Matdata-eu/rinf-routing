"""Build the hybrid routing network of one environment (ADR 0009, 0013, issue #17).

A build reads RINF over the union of the environment's dataset (``prod``/``uat``) and never
writes there:

1. find the graphs that publish micro topology (era:NetRelation), run the source edge query (both
   levels for those graphs) and keep micro topology only for the graphs that pass the quality
   gate (gate.py);
2. derive the links between infrastructure managers; keep them in ``routing`` (``urn:rr:links:{env}``);
   Every row whose RINF entities are not all valid on the build date is left out (validity.py),
   so the network holds one version of each element;
3. assign the track behind each micro element; keep it in ``routing`` (``urn:rr:element-tracks:{env}``);
4. copy what the rules read from every track (rule_data.py) and load the rules as the named
   graph ``rule_data.RULES_GRAPH`` of ``net-{env}``;
5. add tracks and link arcs to the kept rows, and materialise the edges, the copied rule data
   and the ``pgr:Network`` ``rr:net-hybrid`` into the default graph of ``net-{env}`` in one step
   (materialise.py);
6. ask TripleTrail for ``pgr:networkInfo`` on ``net-{env}``, which builds and caches the graph and
   reports its size and build times.

The result is a ``BuildReport``, logged and kept with the data version in ``routing``
(``urn:rr:network:{env}``), which is where the watcher reads the version a network was built from.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from ..tripletrail import TripleTrail
from . import gate, links, materialise, rule_data, tiers, tracks, validity
from .queries import (
    DEFAULT_REVERSAL_MAX_M,
    DEFAULT_REVERSAL_PENALTY_M,
    HYBRID,
    NET_EDGE_QUERY,
    PGR,
    RR,
    links_graph,
    net_dataset,
    network_graph,
    source_edge_query,
    tracks_graph,
)

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 900.0
ROUTING_DATASET = "routing"


@dataclass
class BuildReport:
    env: str
    data_version: str
    started_at: str
    seconds: float = 0.0
    micro_graphs: list[str] = field(default_factory=list)  # passed the gate
    gate: dict = field(default_factory=dict)  # per graph with micro topology
    links: dict = field(default_factory=dict)
    validity: dict = field(default_factory=dict)  # the build date and what it left out (issue #91)
    tracks: dict = field(default_factory=dict)
    rule_data: dict = field(default_factory=dict)  # what the rules read, copied into net-{env}
    network: dict = field(default_factory=dict)  # pgr:networkInfo


def _lit(value: str) -> str:
    return json.dumps(value)


def network_turtle(report: BuildReport) -> str:
    """The pgr:Network, for the default graph of net-{env}."""
    return f"""<{HYBRID}> a pgr:Network, rr:RoutingNetwork ;
    pgr:directed true ;
    pgr:edgeQuery {_lit(NET_EDGE_QUERY)} ;
    rr:dataVersion {_lit(report.data_version)} .
"""


def report_turtle(report: BuildReport) -> str:
    """How the network was built, for urn:rr:network:{env} in the routing dataset. ``rr:rebuildOn``
    is the first date on which an element's validity changes after the build date."""
    nxt = report.validity.get("next_change")
    rebuild = f'\n    rr:rebuildOn "{nxt}"^^xsd:date ;' if nxt else ""
    return f"""@prefix rr: <{RR}> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<{HYBRID}> rr:dataVersion {_lit(report.data_version)} ;
    rr:builtAt "{report.started_at}"^^xsd:dateTime ;{rebuild}
    rr:buildReport {_lit(json.dumps(asdict(report), sort_keys=True))} .
"""


NETWORK_INFO = f"""PREFIX pgr: <{PGR}>
SELECT ?vertices ?edges ?rows ?arcs ?edge_query_time ?build_time WHERE {{
  SERVICE <http://w3id.org/tripletrail/pgr> {{
    [] pgr:function pgr:networkInfo ; pgr:network <{HYBRID}> ;
       pgr:vertices ?vertices ; pgr:edges ?edges ; pgr:rows ?rows ; pgr:arcs ?arcs ;
       pgr:edge_query_time ?edge_query_time ; pgr:build_time ?build_time .
  }} }}"""


def _number(v: str | None) -> float | int | None:
    if v is None:
        return None
    f = float(v)
    return int(f) if f.is_integer() and "." not in v and "e" not in v.lower() else round(f, 3)


async def build(
    tt: TripleTrail,
    env: str,
    data_version: str,
    threshold_m: float = 300.0,
    reversal_penalty_m: float = DEFAULT_REVERSAL_PENALTY_M,
    routing_dataset: str = ROUTING_DATASET,
    reversal_max_m: float = DEFAULT_REVERSAL_MAX_M,
) -> BuildReport:
    t0 = time.monotonic()
    report = BuildReport(env=env, data_version=data_version, started_at=datetime.now(UTC).isoformat(timespec="seconds"))
    net = net_dataset(env)

    candidates = await links.micro_graphs(tt, env, timeout=BUILD_TIMEOUT_S)
    rows = await tt.select(
        env, source_edge_query(candidates, reversal_penalty_m, reversal_max_m), timeout=BUILD_TIMEOUT_S
    )
    # One version of each element: the one valid on the build date (issue #91).
    day = report.started_at[:10]
    periods = await validity.load(tt, env, timeout=BUILD_TIMEOUT_S)
    before = len(rows)
    rows = [r for r in rows if validity.period_of(validity.row_entities(r), periods).contains(day)]
    report.validity = {
        "date": day,
        "periods": len(periods),
        "rows_left_out": before - len(rows),
        "next_change": validity.next_change(periods.values(), day),
    }
    gates = gate.evaluate(rows, candidates)
    report.gate = {g: r.as_dict() for g, r in gates.items()}
    micro = [g for g in candidates if gates[g].use_micro]
    report.micro_graphs = micro
    rows = gate.keep(rows, set(micro))

    ops = await links.load_ops(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    n_ops = len(ops)
    ops = [o for o in ops if periods.get(o.iri, validity.ALWAYS).contains(day)]
    report.validity["ops_left_out"] = n_ops - len(ops)
    dead = await links.load_dead_ends(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    found, unmatched = links.infer(ops, dead, threshold_m)
    await tt.put_graph(routing_dataset, links_graph(env), links.turtle(found, env), timeout=BUILD_TIMEOUT_S)
    report.links = links.summary(found, unmatched)

    assignment = await tracks.load(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    await tt.put_graph(routing_dataset, tracks_graph(env), tracks.turtle(assignment), timeout=BUILD_TIMEOUT_S)
    report.tracks = assignment.stats()
    track_attrs = await tracks.attributes(tt, env, micro, timeout=BUILD_TIMEOUT_S)

    geoms = await materialise.geometries(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    op_coords = {o.iri: (o.lon, o.lat) for o in ops if o.lon is not None and o.lat is not None}
    element_ops = await materialise.op_elements(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    edges = materialise.edges_from_rows(
        rows, assignment, track_attrs, geoms, op_coords, periods, day, element_ops=element_ops
    )
    edges += materialise.edges_from_links(found, {i: links.link_node(env, i) for i in range(len(found))})
    rules_ttl = rule_data.read_rules()
    copied = await rule_data.load(tt, env, rules_ttl, timeout=BUILD_TIMEOUT_S)
    report.rule_data = copied.stats
    await tt.put_graph(net, rule_data.RULES_GRAPH, rules_ttl, timeout=BUILD_TIMEOUT_S)
    for name, ttl in tiers.derived_graphs(rules_ttl).items():  # the search tiers' rules (ADR 0004)
        await tt.put_graph(net, name, ttl, timeout=BUILD_TIMEOUT_S)
    await materialise.publish(
        tt, net, materialise.subgraph(edges, network_turtle(report), copied.ntriples), timeout=BUILD_TIMEOUT_S
    )
    info = await tt.select(net, NETWORK_INFO, timeout=BUILD_TIMEOUT_S)
    report.network = {"materialised_edges": len(edges)} | {k: _number(v) for k, v in (info[0] if info else {}).items()}

    report.seconds = round(time.monotonic() - t0, 2)
    await tt.put_graph(routing_dataset, network_graph(env), report_turtle(report), timeout=BUILD_TIMEOUT_S)
    log.info("network %s built in %.1f s: %s", env, report.seconds, json.dumps(asdict(report), sort_keys=True))
    return report


async def built_version(tt: TripleTrail, env: str, routing_dataset: str = ROUTING_DATASET) -> str | None:
    """The data version the environment's network was last built from, if any."""
    return (await built(tt, env, routing_dataset))[0]


async def built(tt: TripleTrail, env: str, routing_dataset: str = ROUTING_DATASET) -> tuple[str | None, str | None]:
    """The data version the network was last built from and the date it must be rebuilt on (an
    element's validity changes), if any."""
    rows = await tt.select(
        routing_dataset,
        f"PREFIX rr: <{RR}>\nSELECT ?v ?on WHERE {{ GRAPH <{network_graph(env)}> {{ <{HYBRID}> rr:dataVersion ?v "
        f"OPTIONAL {{ <{HYBRID}> rr:rebuildOn ?on }} }} }}",
    )
    return (rows[0]["v"], rows[0].get("on")) if rows else (None, None)
