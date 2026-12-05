"""Derived links between the networks of different infrastructure managers (ADR 0009).

RINF has no net relations between the graphs of two infrastructure managers, so the build
derives them after each sync, in this order (ported from spikes/network/links.py):

1. ``uopid``: the same UOPID declared in two graphs;
2. ``border``: two border points (op type 90 or 140) of different graphs within the threshold;
   else a border point and the nearest operational point of another graph within the threshold,
   whatever its type (``border-op``: Switzerland types none of its points at the French, German
   and Italian borders as border points, #269);
3. ``dead-end``: an element end on micro topology with no navigable relation within the
   threshold of an operational point of another graph that has no link yet.

Navigability across a link is assumed both ways, and every link is marked derived.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

from ..tripletrail import TripleTrail
from .queries import PREFIXES
from .validity import ALWAYS, Period, window_of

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

    @property
    def out_vertex(self) -> str:
        """Where a route leaves this point's network towards a link."""
        return f"{self.iri}#arr" if self.micro else self.iri

    @property
    def in_vertex(self) -> str:
        return f"{self.iri}#dep" if self.micro else self.iri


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
    arcs: list[tuple[str, str]] = field(default_factory=list)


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


def position(r: dict) -> tuple[float, float] | None:
    """An operational point's position: its own geometry, else its primary location's net
    reference, else its first net reference that is a point (#170). RINF mostly publishes it
    on the net reference: on PROD (2026-12-05) 7,731 of 65,874 points have their own."""
    for key in ("wkt", "wkt1", "wkt2"):
        wkt = (r.get(key) or "").strip()
        body = wkt.split(">", 1)[1].strip() if wkt.startswith("<") else wkt
        if body.upper().startswith("POINT") and (pts := coords(body)):
            return pts[0]
    return None


def op_type_code(t: str | None) -> str:
    return t.rsplit("/", 1)[-1] if t else ""


async def load_ops(tt: TripleTrail, dataset: str, micro_graphs: set[str], timeout: float | None = None) -> list[Op]:
    rows = await tt.select(
        dataset,
        PREFIXES
        + """PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?g ?op ?uopid ?type (SAMPLE(STR(?w0)) AS ?wkt) (SAMPLE(STR(?w1)) AS ?wkt1) (SAMPLE(STR(?w2)) AS ?wkt2)
WHERE {
  GRAPH ?g { ?op a era:OperationalPoint ; era:uopid ?uopid .
    OPTIONAL { ?op era:opType ?type }
    OPTIONAL { ?op geo:hasGeometry/geo:asWKT ?w0 }
    OPTIONAL { ?op era:primaryLocation/era:netReference/geo:hasGeometry/geo:asWKT ?w1 }
    OPTIONAL { ?op era:netReference/geo:hasGeometry/geo:asWKT ?w2 } }
} GROUP BY ?g ?op ?uopid ?type""",
        timeout=timeout,
    )
    ops = []
    for r in rows:
        op = Op(r["op"], r["g"], r["uopid"].strip().upper(), op_type_code(r.get("type")), micro=r["g"] in micro_graphs)
        if (at := position(r)) is not None:
            op.lon, op.lat = at
        ops.append(op)
    return ops


async def load_dead_ends(
    tt: TripleTrail, dataset: str, micro_graphs: set[str], timeout: float | None = None
) -> list[DeadEnd]:
    """Element ends without any navigable relation, with the end's coordinates."""
    if not micro_graphs:
        return []
    values = " ".join(f"<{g}>" for g in micro_graphs)
    ends = await tt.select(
        dataset,
        PREFIXES
        + f"""PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT ?g ?e ?wkt WHERE {{ VALUES ?g {{ {values} }}
  GRAPH ?g {{ ?e a era:LinearElement ; geo:hasGeometry/geo:asWKT ?wkt }} }}""",
        timeout=timeout,
    )
    linked = await tt.select(
        dataset,
        PREFIXES
        + f"""SELECT DISTINCT ?e ?origin WHERE {{ VALUES ?g {{ {values} }}
  GRAPH ?g {{
    ?r a era:NetRelation ; era:navigability ?nav .
    FILTER(?nav != nav:None)
    {{ ?r era:elementA ?e ; era:isOnOriginOfElementA ?origin }} UNION {{ ?r era:elementB ?e ; era:isOnOriginOfElementB ?origin }}
  }} }}""",
        timeout=timeout,
    )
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
            for b in same[i + 1 :]:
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

    # a border point the other side did not type as one: its nearest point of another graph
    op_grid = Grid(ops)
    for a in borders:
        if a.iri in linked or a.lon is None:
            continue
        # the other side may be linked already: Switzerland's points are in two graphs (0085 and
        # 3915) under one IRI, which the uopid rule pairs
        hit = op_grid.nearest(a.lon, a.lat, a.graph, threshold, {a.iri})
        if hit:
            add(Link("border-op", a, hit[0], hit[1]))
            linked.add(a.iri)

    for de in dead_ends:
        hit = op_grid.nearest(de.lon, de.lat, de.graph, threshold, linked)
        if hit:
            host = Op(de.element, de.graph, "", "", de.lon, de.lat, micro=True)
            add(Link("dead-end", host, hit[0], hit[1], dead_end=de))

    for link in links:
        b = link.b
        if link.dead_end:
            link.arcs = [(link.dead_end.arrive, b.in_vertex), (b.out_vertex, link.dead_end.depart)]
        else:
            a = link.a
            link.arcs = [(a.out_vertex, b.in_vertex), (b.out_vertex, a.in_vertex)]

    unmatched = [op for op in borders if op.iri not in linked]
    return links, unmatched


def _key(link: Link) -> tuple[str, str, str]:
    return (link.method, link.a.iri, link.b.iri if link.b else link.dead_end.element)


def infer_by_window(
    ops: list[Op],
    dead_ends: list[DeadEnd],
    threshold: float,
    windows: list[Period],
    periods: Mapping[str, Period],
    day: str,
) -> tuple[list[Link], list[Period], list[Op]]:
    """``infer`` over the points and dead ends valid in each validity window (issue #92). Returns
    every link found, the hull of the windows each was found in (its validity), and the border
    points left unmatched on ``day``. One pass on all versions at once would let a point link to
    a version of its neighbour that is not valid at the same time.

    The hull is accepted as a simplification: a link found in windows 1 and 3 but not in 2 holds
    in 2 as well. That takes a point whose nearest neighbour changes and changes back, which is
    rare, and the link's ends are still valid in 2 or its arcs lead nowhere."""
    found: dict[tuple[str, str, str], Link] = {}
    when: dict[tuple[str, str, str], Period] = {}
    unmatched: list[Op] = []
    today = window_of(windows, day)
    for w in windows:
        live = [o for o in ops if periods.get(o.iri, ALWAYS).contains(w.start)]
        ends = [d for d in dead_ends if periods.get(d.element, ALWAYS).contains(w.start)]
        links, lost = infer(live, ends, threshold)
        for link in links:
            k = _key(link)
            found.setdefault(k, link)
            when[k] = when[k].hull(w) if k in when else w
        if w == today:
            unmatched = lost
    keys = list(found)
    return [found[k] for k in keys], [when[k] for k in keys], unmatched


def lit(s: str) -> str:
    return json.dumps(s)


def link_node(env: str, i: int) -> str:
    return f"urn:rr:link:{env}:{i}"


def turtle(links: list[Link], env: str) -> str:
    """The derived links of an environment, for its links graph in the ``routing`` dataset."""
    lines = [
        "@prefix rr: <http://w3id.org/rinf-routing/ns#> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "",
    ]
    for i, link in enumerate(links):
        b = link.b.iri if link.b else link.dead_end.element
        lines.append(f"<{link_node(env, i)}> a rr:BorderLink ; rr:derived true ; rr:method {lit(link.method)} ;")
        lines.append(
            f"    rr:endA <{link.a.iri}> ; rr:endB <{b}>"
            + (f" ; rr:distance {link.distance_m:.1f}" if link.distance_m is not None else "")
            + " ."
        )
    return "\n".join(lines) + "\n"


async def micro_graphs(tt: TripleTrail, dataset: str, timeout: float | None = None) -> list[str]:
    rows = await tt.select(
        dataset, PREFIXES + "SELECT DISTINCT ?g WHERE { GRAPH ?g { ?r a era:NetRelation } }", timeout=timeout
    )
    return sorted(r["g"] for r in rows)


def summary(links: list[Link], unmatched: list[Op]) -> dict:
    by_method: dict[str, int] = defaultdict(int)
    for link in links:
        by_method[link.method] += 1
    return {"links": dict(by_method), "unmatched_border_points": len(unmatched)}
