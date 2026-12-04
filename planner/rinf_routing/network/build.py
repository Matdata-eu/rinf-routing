"""Build the hybrid routing network of one environment (ADR 0009, issue #17).

A build, in the environment's dataset (where RINF lives, so the edge query can read it):

1. find the graphs that publish micro topology (era:NetRelation);
2. derive the links between infrastructure managers and replace the links graph;
3. assign the track behind each micro element and replace the element-tracks graph;
4. describe the named network ``rr:net-hybrid`` (a ``pgr:Network`` with its edge query) with the
   data version it was built from, and ask TripleTrail for ``pgr:networkInfo``, which builds and
   caches the graph and reports its size and build times.

The result is a ``BuildReport``, logged and kept with the network description.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from ..tripletrail import TripleTrail
from . import links, tracks
from .queries import (
    DEFAULT_REVERSAL_PENALTY_M,
    HYBRID,
    LINKS_GRAPH,
    NETWORK_GRAPH,
    PGR,
    PREFIXES,
    RR,
    TRACKS_GRAPH,
    hybrid_edge_query,
)

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 900.0


@dataclass
class BuildReport:
    env: str
    data_version: str
    started_at: str
    seconds: float = 0.0
    micro_graphs: list[str] = field(default_factory=list)
    links: dict = field(default_factory=dict)
    tracks: dict = field(default_factory=dict)
    network: dict = field(default_factory=dict)  # pgr:networkInfo


def _lit(value: str) -> str:
    return json.dumps(value)


def description(report: BuildReport, edge_query: str) -> str:
    """Turtle for the network graph: the pgr:Network and how it was built."""
    return f"""@prefix rr: <{RR}> .
@prefix pgr: <{PGR}> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<{HYBRID}> a pgr:Network, rr:RoutingNetwork ;
    pgr:directed true ;
    pgr:edgeQuery {_lit(PREFIXES + edge_query)} ;
    rr:dataVersion {_lit(report.data_version)} ;
    rr:builtAt "{report.started_at}"^^xsd:dateTime ;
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
) -> BuildReport:
    t0 = time.monotonic()
    report = BuildReport(env=env, data_version=data_version, started_at=datetime.now(UTC).isoformat(timespec="seconds"))

    micro = await links.micro_graphs(tt, env, timeout=BUILD_TIMEOUT_S)
    report.micro_graphs = micro

    ops = await links.load_ops(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    dead = await links.load_dead_ends(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    found, unmatched = links.infer(ops, dead, threshold_m)
    await tt.put_graph(env, LINKS_GRAPH, links.turtle(found), timeout=BUILD_TIMEOUT_S)
    report.links = links.summary(found, unmatched)

    assignment = await tracks.load(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    await tt.put_graph(env, TRACKS_GRAPH, tracks.turtle(assignment), timeout=BUILD_TIMEOUT_S)
    report.tracks = assignment.stats()

    edge_query = hybrid_edge_query(micro, reversal_penalty_m)
    await tt.put_graph(env, NETWORK_GRAPH, description(report, edge_query), timeout=BUILD_TIMEOUT_S)
    rows = await tt.select(env, NETWORK_INFO, timeout=BUILD_TIMEOUT_S)
    report.network = {k: _number(v) for k, v in (rows[0] if rows else {}).items()}

    report.seconds = round(time.monotonic() - t0, 2)
    # Keep the final report, with the build time, next to the network.
    await tt.put_graph(env, NETWORK_GRAPH, description(report, edge_query), timeout=BUILD_TIMEOUT_S)
    log.info("network %s built in %.1f s: %s", env, report.seconds, json.dumps(asdict(report), sort_keys=True))
    return report


async def built_version(tt: TripleTrail, env: str) -> str | None:
    """The data version the environment's network was last built from, if any."""
    rows = await tt.select(
        env, f"PREFIX rr: <{RR}>\nSELECT ?v WHERE {{ GRAPH <{NETWORK_GRAPH}> {{ <{HYBRID}> rr:dataVersion ?v }} }}"
    )
    return rows[0]["v"] if rows else None
