"""Build the hybrid routing network of one environment (ADR 0009, 0013, issue #17).

A build reads RINF over the union of the environment's dataset (``prod``/``uat``) and never
writes there:

1. find the graphs that publish micro topology (era:NetRelation), run the source edge query (both
   levels for those graphs) and keep micro topology only for the graphs that pass the quality
   gate (gate.py);
2. derive the links between infrastructure managers; keep them in ``routing`` (``urn:rr:links:{env}``);
   every version of each element is kept, each edge with its validity (validity.py);
3. assign the track behind each micro element; keep it in ``routing`` (``urn:rr:element-tracks:{env}``);
4. copy what the rules read from every track (rule_data.py), with the rules' implied values
   where RINF states none (derived facts, also recorded in ``rule_data.DERIVED_GRAPH``), and load
   the rules as the named graph ``rule_data.RULES_GRAPH`` of ``net-{env}``;
5. add tracks and link arcs to the kept rows, and materialise the edges, the copied rule data,
   the ``pgr:Network`` ``rr:net-hybrid`` (the build date) and one network per validity window
   (``network_for``) into the default graph of ``net-{env}`` in one step (materialise.py), with
   the curated data RINF lacks, its edges and its transfer links (curated.py, #225);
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

from ..ops import observe_network, observe_rejected
from ..tripletrail import TripleTrail
from . import curated, facilities, gate, guard, links, materialise, pacing, rule_data, tiers, tracks, validity
from .queries import (
    DEFAULT_REVERSAL_MAX_M,
    DEFAULT_REVERSAL_PENALTY_M,
    HYBRID,
    PGR,
    RR,
    dated_edge_query,
    links_graph,
    net_dataset,
    network_graph,
    rejected_graph,
    source_edge_query,
    tracks_graph,
    window_network,
)

log = logging.getLogger(__name__)

BUILD_TIMEOUT_S = 900.0
ROUTING_DATASET = "routing"
# What the build writes into net-{env}: bump it in every change to the materialised network
# (edges, rule data, derived facts, networks), so the next refresh after a deploy rebuilds
# a network that was built by the previous code even if the RINF data did not change (#171).
# 2: #174 rr:unknownValue left out of the rule data; 3: #170 edge geometries;
# 4: #175 ETCS and radio rule data; 5: #205 facilities;
# 6: #193 vehicle paths aligned with RINF Atlas; 7: #225 curated LHS; 8: #269 border-op links;
# 9: rinf-atlas#158 train integrity and safe consist length implied by the ETCS level;
# 10: rinf-atlas#157 vehicle paths in the rules graph (minInServiceWheelDiameter, ...);
# 11: rinf-atlas#159 a maximum train current of 0 left out of the rule data;
# 12: rinf-atlas#156 brake prevention inputs in the rules graph;
# 13: rinf-atlas#164 brake response time and gradient profile for the braking distance;
# 14: rinf-atlas#161 freight train length: service input, rr:notApplicableWhen, rr:whenMissing;
# 15: #308 safe consist length on the vehicle as era:safeConsistLengthInformationNecessary;
# 16: rinf-atlas#162 contact strip material rule (its rule data in net-{env});
# 17: rinf-atlas#162 specific check paths (rr:checkPath) in the rule data;
# 18: rinf-atlas#155 not electrified from era:notApplicable, contact line type rule;
# 19: rinf-atlas#155 the contact line type's vehicle path is rr:contactLineSystemType
# 20: #316 declared emergency stopping distance (rr:declaredFrom) in the rules graph;
# 21: #349 braked mass inputs and rr:BrakedMassPercentage in the rules graph
# 22: #349 redesign: entered stopping distance inputs replace the braked mass ones
# 23: rinf-atlas#166 rr:notApplicableWhen [ rr:rule ] on axle load in the rules graph
# 24: rinf-atlas#213 snow, ice and hail rule (era:hasSevereWeatherConditions rule data)
# 25: rinf-atlas#214 hot axle box rule data, booleans copied in canonical form
# 26: rinf-atlas#212 standstill current rule data (era:maxCurrentStandstillPantograph)
# 27: #218 curated LHS border point (km 0 at the Bug, 1520 mm only, no transfer)
SCHEMA_VERSION = 27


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
    facilities: dict = field(default_factory=dict)  # curated facilities matched by UOPID (#205)
    curated: dict = field(default_factory=dict)  # curated network data RINF lacks (#225)
    network: dict = field(default_factory=dict)  # pgr:networkInfo
    schema_version: int = SCHEMA_VERSION
    guard: dict = field(default_factory=dict)  # what the build guard compares (guard.py, #431)
    rejected: list[str] = field(default_factory=list)  # why the guard rejected it; empty: accepted
    forced: bool = False  # accepted although worse, with RR_BUILD_FORCE


def _lit(value: str) -> str:
    return json.dumps(value)


def network_turtle(report: BuildReport) -> str:
    """The pgr:Network of the build date, for the default graph of net-{env}."""
    return f"""<{HYBRID}> a pgr:Network, rr:RoutingNetwork ;
    pgr:directed true ;
    pgr:edgeQuery {_lit(dated_edge_query(report.started_at[:10]))} ;
    rr:dataVersion {_lit(report.data_version)} .
"""


def windows_turtle(windows: list[validity.Period]) -> str:
    """One pgr:Network per validity window (issue #92), with the window as rr:validFrom and
    rr:validUntil: its edge query keeps the edges valid on the window's first day, which are the
    edges valid on every day of it. TripleTrail builds a network on its first use."""
    out = []
    for w in windows:
        until = f' ;\n    rr:validUntil "{w.end}"^^xsd:date' if w.end else ""
        out.append(
            f"""<{window_network(w.start)}> a pgr:Network, rr:DatedNetwork ;
    pgr:directed true ;
    pgr:edgeQuery {_lit(dated_edge_query(w.start))} ;
    rr:validFrom "{w.start}"^^xsd:date{until} ."""
        )
    return "\n".join(out) + "\n"


async def network_for(tt: TripleTrail, env: str, day: str) -> str | None:
    """The network of the validity window holding ``day`` (an ISO date), or None when the date is
    before the first window or no network is built. A ``day`` that is not an ISO date is an
    InvalidDate (it comes from the journey request)."""
    d = f'"{validity.iso_day(day)}"^^<http://www.w3.org/2001/XMLSchema#date>'
    rows = await tt.select(
        net_dataset(env),
        f"""PREFIX rr: <{RR}>
SELECT ?n WHERE {{ ?n a rr:DatedNetwork ; rr:validFrom ?f . OPTIONAL {{ ?n rr:validUntil ?u }}
  FILTER(?f <= {d} && (!BOUND(?u) || ?u >= {d})) }}""",
    )
    return rows[0]["n"] if rows else None


async def any_network(tt: TripleTrail, env: str) -> bool:
    """Whether the environment has any routing network built (of any validity window)."""
    rows = await tt.select(net_dataset(env), f"PREFIX rr: <{RR}>\nSELECT ?n WHERE {{ ?n a rr:DatedNetwork }} LIMIT 1")
    return bool(rows)


def report_turtle(report: BuildReport) -> str:
    """How the network was built, for urn:rr:network:{env} in the routing dataset."""
    return f"""@prefix rr: <{RR}> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

<{HYBRID}> rr:dataVersion {_lit(report.data_version)} ;
    rr:schemaVersion {report.schema_version} ;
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
    routing_dataset: str = ROUTING_DATASET,
    reversal_max_m: float = DEFAULT_REVERSAL_MAX_M,
    pace: pacing.Pacing | None = None,
    thresholds: guard.Thresholds | None = None,
) -> BuildReport:
    t0 = time.monotonic()
    report = BuildReport(env=env, data_version=data_version, started_at=datetime.now(UTC).isoformat(timespec="seconds"))
    net = net_dataset(env)
    last = [t0]

    pace = pace or pacing.Pacing()

    async def lap(stage: str) -> None:
        """Log each stage with its duration, so a build that stalls shows where (#340); then
        give a shared TripleTrail room to breathe, when RR_BUILD_PAUSE_S asks for it (#436)."""
        now = time.monotonic()
        log.info("network %s: %s in %.1f s", env, stage, now - last[0])
        await pace.breathe(tt, env)
        last[0] = time.monotonic()

    candidates = await links.micro_graphs(tt, env, timeout=BUILD_TIMEOUT_S)
    rows = await tt.select(
        env, source_edge_query(candidates, reversal_penalty_m, reversal_max_m), timeout=BUILD_TIMEOUT_S
    )
    # Every version of each element, each edge with its validity (issues #91, #92). Rows that
    # ended before the first validity window are left out.
    day = report.started_at[:10]
    periods = await validity.load(tt, env, timeout=BUILD_TIMEOUT_S)
    windows = validity.windows(periods.values(), day)
    horizon = validity.Period(windows[0].start)
    before = len(rows)
    rows = [r for r in rows if validity.period_of(validity.row_entities(r), periods).overlaps(horizon)]
    report.validity = {
        "date": day,
        "periods": len(periods),
        "rows_left_out": before - len(rows),
        "windows": len(windows),
        "from": horizon.start,
        # The dates the network changes on, with what starts and ends (GET .../change-dates, #94).
        "changes": validity.change_dates(periods.values(), horizon.start),
    }
    await lap("source edges and validity")
    gates = gate.evaluate(rows, candidates)
    report.gate = {g: r.as_dict() for g, r in gates.items()}
    micro = [g for g in candidates if gates[g].use_micro]
    report.micro_graphs = micro
    rows = gate.keep(rows, set(micro))

    ops = await links.load_ops(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    dead = await links.load_dead_ends(tt, env, set(micro), timeout=BUILD_TIMEOUT_S)
    # Links between the points valid in each window; a link holds over the windows it was found in.
    found, link_periods, unmatched = links.infer_by_window(ops, dead, threshold_m, windows, periods, day)
    report.links = links.summary(found, unmatched)
    await lap("links")

    assignment = await tracks.load(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    report.tracks = assignment.stats()
    await lap("tracks")
    track_attrs = await tracks.attributes(tt, env, micro, timeout=BUILD_TIMEOUT_S)

    geoms = await materialise.geometries(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    op_coords = {o.iri: (o.lon, o.lat) for o in ops if o.lon is not None and o.lat is not None}
    element_ops = await materialise.op_elements(tt, env, micro, timeout=BUILD_TIMEOUT_S)
    edges = materialise.edges_from_rows(
        rows, assignment, track_attrs, geoms, op_coords, periods, element_ops=element_ops
    )
    edges += materialise.edges_from_links(
        found, {i: links.link_node(env, i) for i in range(len(found))}, dict(enumerate(link_periods))
    )
    await lap("edges")
    rules_ttl = rule_data.read_rules()
    # What RINF lacks, from public sources (#225): its edges, transfer links to RINF points, and
    # its triples for the default graph (the router and the rules) and the curated graph.
    extra = curated.read()
    extra = curated.with_implied(extra, rules_ttl) if len(extra) else extra
    curated_edges = curated.edges(extra)
    transfer_edges, untransferred = curated.transfers(extra, ops)
    edges += curated_edges + transfer_edges
    report.curated = curated.summary(extra, curated_edges, transfer_edges, untransferred)

    # Nothing in routing or net-{env} has changed yet: a build clearly worse than the last one
    # stops here and leaves the running network, its links, tracks and caches as they were (#431).
    thresholds = thresholds or guard.Thresholds()
    report.guard = guard.measure(edges, len(found), micro, ops, guard.sample_pairs(thresholds.sample_path))
    before = guard.previous(await accepted_report(tt, env, routing_dataset))
    if reasons := guard.compare(before, report.guard, thresholds):
        if not thresholds.force:
            report.rejected = reasons
            report.seconds = round(time.monotonic() - t0, 2)
            await tt.put_graph(routing_dataset, rejected_graph(env), report_turtle(report), timeout=BUILD_TIMEOUT_S)
            log.error(
                "network %s: build of %s rejected, the last network stays: %s", env, data_version, "; ".join(reasons)
            )
            observe_rejected(env, True)
            return report
        report.forced = True
        log.warning("network %s: build accepted with RR_BUILD_FORCE although %s", env, "; ".join(reasons))
    await lap("build guard")
    await tt.put_graph(routing_dataset, links_graph(env), links.turtle(found, env), timeout=BUILD_TIMEOUT_S)
    await tt.put_graph(routing_dataset, tracks_graph(env), tracks.turtle(assignment), timeout=BUILD_TIMEOUT_S)
    copied: list[rule_data.RuleData] = []

    async def fill(add) -> None:  # the rule data goes straight into the build graph (#136)
        copied.append(await rule_data.load(tt, env, rules_ttl, timeout=BUILD_TIMEOUT_S, sink=add))

    await tt.put_graph(net, rule_data.RULES_GRAPH, tiers.tripletrail_rules(rules_ttl), timeout=BUILD_TIMEOUT_S)
    for name, ttl in tiers.derived_graphs(rules_ttl).items():  # the search tiers' rules (ADR 0004)
        await tt.put_graph(net, name, ttl, timeout=BUILD_TIMEOUT_S)
    report.facilities = await facilities.load(tt, env, timeout=BUILD_TIMEOUT_S)  # ADR 0015
    curated_nt = extra.serialize(format="nt")
    await tt.put_graph(net, curated.CURATED_GRAPH, curated_nt, timeout=BUILD_TIMEOUT_S)
    nets = network_turtle(report) + windows_turtle(windows) + curated_nt
    await lap("rules, facilities and curated data")
    await materialise.publish(tt, net, materialise.subgraph(edges, nets), timeout=BUILD_TIMEOUT_S, fill=fill)
    report.rule_data = copied[0].stats
    await lap("network and rule data published")
    # The record of the implied values the build added (#126); they also go to the default graph.
    if copied[0].derived:
        await tt.put_graph(net, rule_data.DERIVED_GRAPH, copied[0].derived, timeout=BUILD_TIMEOUT_S)
    info = await tt.select(net, NETWORK_INFO, timeout=BUILD_TIMEOUT_S)
    report.network = {"materialised_edges": len(edges)} | {k: _number(v) for k, v in (info[0] if info else {}).items()}

    report.seconds = round(time.monotonic() - t0, 2)
    await tt.put_graph(routing_dataset, network_graph(env), report_turtle(report), timeout=BUILD_TIMEOUT_S)
    log.info("network %s built in %.1f s: %s", env, report.seconds, json.dumps(asdict(report), sort_keys=True))
    observe_network(env, report.seconds, report.started_at)
    observe_rejected(env, False)
    return report


async def accepted_report(tt: TripleTrail, env: str, routing_dataset: str = ROUTING_DATASET) -> dict | None:
    """The report of the build the environment's network comes from, if any."""
    rows = await tt.select(
        routing_dataset,
        f"""PREFIX rr: <{RR}>
SELECT ?r WHERE {{ GRAPH <{network_graph(env)}> {{ <{HYBRID}> rr:buildReport ?r }} }}""",
    )
    try:
        return json.loads(rows[0]["r"]) if rows else None
    except ValueError:
        return None


async def built_version(
    tt: TripleTrail, env: str, routing_dataset: str = ROUTING_DATASET, rejected: bool = False
) -> str | None:
    """The data version the environment's network was last built from, if any. A network built
    by code with another SCHEMA_VERSION (or none: before #171) answers its data version marked
    with that schema, which matches no data version, so the next refresh rebuilds it. With
    ``rejected``, the same for the last build the build guard rejected (#431)."""
    graph = rejected_graph(env) if rejected else network_graph(env)
    rows = await tt.select(
        routing_dataset,
        f"""PREFIX rr: <{RR}>
SELECT ?v ?s WHERE {{ GRAPH <{graph}> {{
  <{HYBRID}> rr:dataVersion ?v OPTIONAL {{ <{HYBRID}> rr:schemaVersion ?s }} }} }}""",
    )
    if not rows:
        return None
    schema = rows[0].get("s")
    return rows[0]["v"] if schema == str(SCHEMA_VERSION) else f"{rows[0]['v']} (schema {schema or 0})"
