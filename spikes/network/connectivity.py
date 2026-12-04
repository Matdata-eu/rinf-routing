"""Build the spike's networks in TripleTrail and measure how well they connect (issue #15).

For each network of networks.network_specs():
- build: the edge query is stored as a named network; the first pgr_strongComponents call
  builds and caches the graph, the second runs on the cache. Build time = first - second;
- size: edge rows, vertices, strong components and the largest one;
- reachability: share of random pairs of operational points with a path (pgr_dijkstraCost),
  for all of the EU and per graph (infrastructure manager). Pairs are drawn with a fixed seed,
  so a second run gives the same numbers.

    python spikes/network/connectivity.py --tt http://localhost:7878 --dataset prod --out out/connectivity.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

from links import micro_graphs
from networks import PREFIXES, edge_query, network_specs
from tt import TripleTrail

PGR = "PREFIX pgr: <http://w3id.org/tripletrail/pgr#>\n"
NET = "http://w3id.org/rinf-routing/network/spike/"
NET_GRAPH = "http://w3id.org/rinf-routing/graph/spike-networks"


def lit(s: str) -> str:
    return json.dumps(s)


def register(tt: TripleTrail, name: str, query: str) -> str:
    iri = NET + name.replace("+", "-")
    tt.update(PGR + f"""DROP SILENT GRAPH <{NET_GRAPH}/{name.replace('+', '-')}> ;
INSERT DATA {{ GRAPH <{NET_GRAPH}/{name.replace('+', '-')}> {{ <{iri}> a pgr:Network ; pgr:edgeQuery {lit(PREFIXES + query)} }} }}""")
    return iri


def components(tt: TripleTrail, net: str) -> tuple[list[int], float]:
    rows, secs = tt.timed_select(PGR + f"""SELECT ?component ?size WHERE {{
  SERVICE <http://w3id.org/tripletrail/pgr> {{
    [] pgr:function pgr:pgr_strongComponents ; pgr:network <{net}> ; pgr:component ?component ; pgr:size ?size .
  }} }}""")
    return sorted((int(r["size"]) for r in rows), reverse=True), secs


def edge_rows(tt: TripleTrail, query: str) -> int:
    rows = tt.select(PREFIXES + f"SELECT (COUNT(*) AS ?n) WHERE {{ {{ {query} }} }}")
    return int(rows[0]["n"])


def reachable(tt: TripleTrail, net: str, source: str, target: str) -> bool:
    rows = tt.select(PGR + f"""SELECT ?c WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_dijkstraCost ; pgr:network <{net}> ; pgr:directed true ;
     pgr:start_vid {lit(source)} ; pgr:end_vid {lit(target)} ; pgr:agg_cost ?c . }} }}""")
    return bool(rows)


def endpoints(tt: TripleTrail, micro: set[str]) -> dict[str, list[tuple[str, str, str]]]:
    """Routable operational points per graph, as (point, start vertex scheme, graph).

    A point is routable on the section-of-line level when a section starts or ends there, and on
    micro topology when it is placed on an element (net point or area reference)."""
    sol = tt.select(PREFIXES + """SELECT DISTINCT ?g ?op WHERE { GRAPH ?g {
  ?op a era:OperationalPoint . { ?s era:opStart ?op } UNION { ?s era:opEnd ?op } } }""")
    placed = tt.select(PREFIXES + """SELECT DISTINCT ?g ?op WHERE { GRAPH ?g {
  ?op a era:OperationalPoint ; era:netReference ?ref .
  { ?ref era:hasTopoCoordinate/era:onLinearElement ?e } UNION
  { ?ref era:includes/rdf:rest*/rdf:first/era:startsAt/era:hasTopoCoordinate/era:onLinearElement ?e } } }""")
    out: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in sol:
        out[r["g"]]["sol"].add(r["op"])
    for r in placed:
        if r["g"] in micro:
            out[r["g"]]["micro"].add(r["op"])
    return {g: {k: sorted(v) for k, v in d.items()} for g, d in out.items()}


def census(tt: TripleTrail) -> dict[str, dict[str, int]]:
    """What each graph publishes that a network can be built from."""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for cls in ("LinearElement", "NetRelation", "SectionOfLine", "OperationalPoint", "Track"):
        for r in tt.select(PREFIXES + f"SELECT ?g (COUNT(DISTINCT ?x) AS ?n) WHERE {{ GRAPH ?g {{ ?x a era:{cls} }} }} GROUP BY ?g"):
            out[r["g"]][cls] = int(r["n"])
    for r in tt.select(PREFIXES + """SELECT ?g (COUNT(DISTINCT ?s) AS ?n) WHERE { GRAPH ?g {
  ?s a era:SectionOfLine . ?t a era:Track ; (^era:hasPart|era:isPartOf) ?s } } GROUP BY ?g"""):
        out[r["g"]]["SectionOfLine with tracks"] = int(r["n"])
    return dict(sorted(out.items()))


def vertex(op: str, graph: str, network: str, micro: set[str], end: str) -> str:
    on_micro = graph in micro and (network.startswith("micro") or network.startswith("hybrid"))
    return f"{op}#{end}" if on_micro else op


def pool(eps: dict, graph: str, network: str, micro: set[str]) -> list[str]:
    on_micro = graph in micro and (network.startswith("micro") or network.startswith("hybrid"))
    return eps.get(graph, {}).get("micro" if on_micro else "sol", [])


def measure_pairs(tt, net, network, pairs, micro) -> dict:
    ok = 0
    t0 = time.monotonic()
    for (ga, a), (gb, b) in pairs:
        ok += reachable(tt, net, vertex(a, ga, network, micro, "dep"), vertex(b, gb, network, micro, "arr"))
    n = len(pairs)
    return {"pairs": n, "routable": ok, "share": round(ok / n, 3) if n else None,
            "ms_per_pair": round(1000 * (time.monotonic() - t0) / n, 1) if n else None}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tt", default="http://localhost:7878")
    ap.add_argument("--dataset", default="prod")
    ap.add_argument("--token")
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--eu-pairs", type=int, default=200)
    ap.add_argument("--graph-pairs", type=int, default=100)
    ap.add_argument("--reversal-cost", type=float, default=1000.0)
    ap.add_argument("--network", action="append", help="only these networks (repeat)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    tt = TripleTrail(args.tt, args.dataset, args.token)
    micro = set(micro_graphs(tt))
    eps = endpoints(tt, micro)
    specs = network_specs(sorted(micro), args.reversal_cost)
    names = args.network or list(specs)
    result = {"dataset": args.dataset, "seed": args.seed, "micro_graphs": sorted(micro),
              "census": census(tt), "networks": {}}

    for name in names:
        blocks = specs[name]
        query = edge_query(blocks)
        net = register(tt, name, query)
        rows = edge_rows(tt, query)
        sizes, first = components(tt, net)
        _, second = components(tt, net)
        graphs = sorted(micro) if name.startswith("micro") else sorted(eps)
        rng = random.Random(f"{args.seed}:{name.split('+')[0].split('-rev')[0]}")
        entry = {
            "edge_rows": rows, "vertices": sum(sizes), "components": len(sizes),
            "largest_component": sizes[0] if sizes else 0,
            "build_s": round(first - second, 2), "first_call_s": round(first, 2), "cached_call_s": round(second, 2),
            "per_graph": {},
        }
        for g in graphs:
            cand = pool(eps, g, name, micro)
            if len(cand) < 2:
                entry["per_graph"][g] = {"points": len(cand)}
                continue
            pairs = [((g, a), (g, b)) for a, b in (rng.sample(cand, 2) for _ in range(args.graph_pairs))]
            entry["per_graph"][g] = {"points": len(cand), **measure_pairs(tt, net, name, pairs, micro)}
        if not name.startswith("micro"):
            everyone = [(g, op) for g in sorted(eps) for op in pool(eps, g, name, micro)]
            pairs = [tuple(rng.sample(everyone, 2)) for _ in range(args.eu_pairs)]
            entry["eu"] = measure_pairs(tt, net, name, pairs, micro)
            cross = [p for p in pairs if p[0][0] != p[1][0]]
            entry["eu_cross_graph"] = measure_pairs(tt, net, name, cross, micro)
        result["networks"][name] = entry
        print(name, json.dumps({k: v for k, v in entry.items() if k != "per_graph"}))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
