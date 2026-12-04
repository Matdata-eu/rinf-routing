"""Infer links between the networks of different infrastructure managers (issue #15).

RINF has no net relations between the graphs of two infrastructure managers, so the app derives
them after each sync, in this order (plan, "1. The hybrid network"; Routebook's rule):

1. uopid      the same UOPID declared in two graphs;
2. border     two border points (op type 90 or 140) of different graphs within --threshold m;
3. dead-end   an element end on micro topology with no navigable relation (a dead end) within
              --threshold m of an operational point of another graph.

Navigability across a link is assumed both ways. Every link is marked derived. A link is
written once as rr:BorderLink and as rr:LinkArc pairs for each vertex scheme (networks.py):
"sol" (every point a section-of-line vertex) and "hybrid" (micro points use #dep/#arr).

    python spikes/network/links.py --tt http://localhost:7878 --dataset prod --out out/links.json --write
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from networks import PREFIXES
from tt import TripleTrail

LINK_GRAPH = "http://w3id.org/rinf-routing/graph/links"
BORDER_TYPES = {"90", "140"}
NUM = r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"


@dataclass
class Op:
    iri: str
    graph: str
    uopid: str
    type: str
    lon: float | None = None
    lat: float | None = None
    micro: bool = False

    def out_vertex(self, level: str) -> str:
        return f"{self.iri}#arr" if level == "hybrid" and self.micro else self.iri

    def in_vertex(self, level: str) -> str:
        return f"{self.iri}#dep" if level == "hybrid" and self.micro else self.iri


@dataclass
class DeadEnd:
    element: str
    graph: str
    at_origin: bool
    lon: float
    lat: float

    @property
    def arrive(self) -> str:
        """Vertex of a train reaching this dead end: travelling towards the origin is #bwd."""
        return f"{self.element}#{'bwd' if self.at_origin else 'fwd'}"

    @property
    def depart(self) -> str:
        return f"{self.element}#{'fwd' if self.at_origin else 'bwd'}"


@dataclass
class Link:
    method: str
    a: Op
    b: Op | None
    distance_m: float | None
    dead_end: DeadEnd | None = None
    arcs: dict[str, list[tuple[str, str]]] = field(default_factory=dict)


def haversine(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6_371_008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def coords(wkt: str) -> list[tuple[float, float]]:
    """Coordinates of a POINT or LINESTRING literal, longitude first; a CRS IRI prefix is ignored."""
    body = wkt.split(">", 1)[1] if wkt.lstrip().startswith("<") else wkt
    nums = [float(x) for x in re.findall(NUM, body)]
    return list(zip(nums[0::2], nums[1::2], strict=False))


def op_type_code(t: str | None) -> str:
    return t.rsplit("/", 1)[-1] if t else ""


def load_ops(tt: TripleTrail, micro_graphs: set[str]) -> list[Op]:
    rows = tt.select(PREFIXES + """PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?g ?op ?uopid ?type (SAMPLE(?w) AS ?wkt) WHERE {
  GRAPH ?g { ?op a era:OperationalPoint ; era:uopid ?uopid .
    OPTIONAL { ?op era:opType ?type }
    OPTIONAL { ?op geo:hasGeometry/geo:asWKT ?w } }
} GROUP BY ?g ?op ?uopid ?type""")
    ops = []
    for r in rows:
        op = Op(r["op"], r["g"], r["uopid"].strip().upper(), op_type_code(r.get("type")), micro=r["g"] in micro_graphs)
        pts = coords(r["wkt"]) if r.get("wkt") else []
        if pts:
            op.lon, op.lat = pts[0]
        ops.append(op)
    return ops


def load_dead_ends(tt: TripleTrail, micro_graphs: set[str]) -> list[DeadEnd]:
    """Element ends without any navigable relation, with the end's coordinates."""
    if not micro_graphs:
        return []
    values = " ".join(f"<{g}>" for g in micro_graphs)
    ends = tt.select(PREFIXES + f"""PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?g ?e ?wkt WHERE {{ VALUES ?g {{ {values} }}
  GRAPH ?g {{ ?e a era:LinearElement ; geo:hasGeometry/geo:asWKT ?wkt }} }}""")
    linked = tt.select(PREFIXES + f"""SELECT DISTINCT ?e ?origin WHERE {{ VALUES ?g {{ {values} }}
  GRAPH ?g {{
    ?r a era:NetRelation ; era:navigability ?nav .
    FILTER(?nav != nav:None)
    {{ ?r era:elementA ?e ; era:isOnOriginOfElementA ?origin }} UNION {{ ?r era:elementB ?e ; era:isOnOriginOfElementB ?origin }}
  }} }}""")
    connected = {(r["e"], r["origin"] == "true") for r in linked}
    out = []
    for r in ends:
        pts = coords(r["wkt"])
        if len(pts) < 2:
            continue
        for at_origin, (lon, lat) in ((True, pts[0]), (False, pts[-1])):
            if (r["e"], at_origin) not in connected:
                out.append(DeadEnd(r["e"], r["g"], at_origin, lon, lat))
    return out


class Grid:
    """Points bucketed in cells of 0.01 degree, for neighbours within a few hundred metres."""

    def __init__(self, points: list[Op]):
        self.cells: dict[tuple[int, int], list[Op]] = defaultdict(list)
        for p in points:
            if p.lon is not None:
                self.cells[(int(p.lon // 0.01), int(p.lat // 0.01))].append(p)

    def nearest(self, lon: float, lat: float, graph: str, threshold: float, skip: set[str]) -> tuple[Op, float] | None:
        cx, cy = int(lon // 0.01), int(lat // 0.01)
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for p in self.cells.get((cx + dx, cy + dy), ()):
                    if p.graph == graph or p.iri in skip:
                        continue
                    d = haversine(lon, lat, p.lon, p.lat)
                    if d <= threshold and (best is None or d < best[1]):
                        best = (p, d)
        return best


def infer(ops: list[Op], dead_ends: list[DeadEnd], threshold: float) -> tuple[list[Link], list[Op]]:
    links: list[Link] = []
    done: set[frozenset[str]] = set()

    def add(link: Link) -> None:
        key = frozenset((link.a.iri, link.b.iri)) if link.b else frozenset((link.a.iri, link.dead_end.element))
        if key in done:
            return
        done.add(key)
        links.append(link)

    by_uopid: dict[str, list[Op]] = defaultdict(list)
    for op in ops:
        by_uopid[op.uopid].append(op)
    for same in by_uopid.values():
        for i, a in enumerate(same):
            for b in same[i + 1:]:
                if a.graph != b.graph:
                    d = haversine(a.lon, a.lat, b.lon, b.lat) if a.lon is not None and b.lon is not None else None
                    add(Link("uopid", a, b, d))

    linked = {op.iri for link in links for op in (link.a, link.b)}
    borders = [op for op in ops if op.type in BORDER_TYPES]
    border_grid = Grid(borders)
    for a in borders:
        if a.iri in linked or a.lon is None:
            continue
        hit = border_grid.nearest(a.lon, a.lat, a.graph, threshold, linked)
        if hit:
            add(Link("border", a, hit[0], hit[1]))
            linked |= {a.iri, hit[0].iri}

    op_grid = Grid(ops)
    for de in dead_ends:
        hit = op_grid.nearest(de.lon, de.lat, de.graph, threshold, linked)
        if hit:
            host = Op(de.element, de.graph, "", "", de.lon, de.lat, micro=True)
            add(Link("dead-end", host, hit[0], hit[1], dead_end=de))

    for link in links:
        for level in ("sol", "hybrid"):
            if link.dead_end:
                if level == "sol":
                    continue
                b = link.b
                link.arcs[level] = [(link.dead_end.arrive, b.in_vertex(level)), (b.out_vertex(level), link.dead_end.depart)]
            else:
                a, b = link.a, link.b
                link.arcs[level] = [(a.out_vertex(level), b.in_vertex(level)), (b.out_vertex(level), a.in_vertex(level))]

    unmatched = [op for op in borders if op.iri not in linked]
    return links, unmatched


def lit(s: str) -> str:
    return json.dumps(s)


def turtle(links: list[Link]) -> str:
    lines = ["@prefix rr: <http://w3id.org/rinf-routing/ns#> .", "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .", ""]
    for i, link in enumerate(links):
        node = f"<{LINK_GRAPH}/link/{i}>"
        b = link.b.iri if link.b else link.dead_end.element
        lines.append(f"{node} a rr:BorderLink ; rr:derived true ; rr:method {lit(link.method)} ;")
        lines.append(f"    rr:endA <{link.a.iri}> ; rr:endB <{b}>"
                     + (f" ; rr:distance {link.distance_m:.1f}" if link.distance_m is not None else "") + " .")
        for level, arcs in link.arcs.items():
            for j, (s, t) in enumerate(arcs):
                lines.append(f"<{LINK_GRAPH}/arc/{i}/{level}/{j}> a rr:LinkArc ; rr:link {node} ; rr:level {lit(level)} ;")
                lines.append(f"    rr:fromVertex {lit(s)} ; rr:toVertex {lit(t)} ; rr:cost 0 .")
    return "\n".join(lines) + "\n"


def micro_graphs(tt: TripleTrail) -> list[str]:
    rows = tt.select(PREFIXES + "SELECT DISTINCT ?g WHERE { GRAPH ?g { ?r a era:NetRelation } }")
    return sorted(r["g"] for r in rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tt", default="http://localhost:7878")
    ap.add_argument("--dataset", default="prod")
    ap.add_argument("--token")
    ap.add_argument("--threshold", type=float, default=300.0)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--write", action="store_true", help=f"replace the graph {LINK_GRAPH}")
    args = ap.parse_args()

    tt = TripleTrail(args.tt, args.dataset, args.token)
    micro = set(micro_graphs(tt))
    ops = load_ops(tt, micro)
    dead = load_dead_ends(tt, micro)
    links, unmatched = infer(ops, dead, args.threshold)

    by_method = defaultdict(int)
    for link in links:
        by_method[link.method] += 1
    report = {
        "threshold_m": args.threshold,
        "operational_points": len(ops),
        "micro_graphs": sorted(micro),
        "dead_ends": len(dead),
        "links": dict(by_method),
        "unmatched_border_points": len(unmatched),
        "link_list": [
            {"method": lk.method, "a": lk.a.iri, "a_graph": lk.a.graph,
             "b": lk.b.iri if lk.b else None, "b_graph": lk.b.graph if lk.b else None,
             "uopid": lk.a.uopid or (lk.b.uopid if lk.b else ""),
             "distance_m": round(lk.distance_m, 1) if lk.distance_m is not None else None}
            for lk in links
        ],
        "unmatched": [{"op": u.iri, "graph": u.graph, "uopid": u.uopid, "positioned": u.lon is not None} for u in unmatched],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    args.out.with_suffix(".ttl").write_text(turtle(links))
    if args.write:
        tt.put_graph(LINK_GRAPH, turtle(links))
    print(json.dumps({k: v for k, v in report.items() if k not in ("link_list", "unmatched")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
