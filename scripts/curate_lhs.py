"""Geometry of the curated LHS sections of line (#225) from OpenStreetMap.

Reads the Overpass answer for the LHS route relation (OSM relation 318910, line 65):

    [out:json];relation(318910);out geom;

and prints, per section between the curated operational points of data/curated/lhs.ttl, the
WKT LINESTRING along the relation's ways (shortest path over the ways, simplified to about
25 m) and its length. The lengths in lhs.ttl come from the line's kilometre posts, not from here;
this only gives the drawing. Run: python scripts/curate_lhs.py overpass.json
"""

from __future__ import annotations

import heapq
import json
import math
import sys

# The curated points (lon, lat): OSM nodes 9160298087, 3497791323, 13149121221, 545089000.
POINTS = [
    ("hrubieszow", 23.9171, 50.79081),
    ("zamosc-bortatycze", 23.18493, 50.74089),
    ("bilgoraj", 22.73524, 50.55162),
    ("slawkow-poludniowy", 19.36624, 50.2765),
]


def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    r = 6_371_008.8
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    dp, dl = p2 - p1, math.radians(b[0] - a[0])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def graph(ways: list[list[tuple[float, float]]]) -> dict:
    g: dict[tuple[float, float], list[tuple[tuple[float, float], float]]] = {}
    for w in ways:
        for a, b in zip(w, w[1:], strict=False):
            d = dist(a, b)
            g.setdefault(a, []).append((b, d))
            g.setdefault(b, []).append((a, d))
    return g


def path(g: dict, start, end) -> list[tuple[float, float]]:
    best = {start: 0.0}
    prev = {}
    todo = [(0.0, start)]
    while todo:
        d, v = heapq.heappop(todo)
        if v == end:
            break
        if d > best[v]:
            continue
        for w, step in g[v]:
            if d + step < best.get(w, math.inf):
                best[w], prev[w] = d + step, v
                heapq.heappush(todo, (d + step, w))
    out = [end]
    while out[-1] != start:
        out.append(prev[out[-1]])
    return out[::-1]


def simplify(pts: list[tuple[float, float]], tol_m: float = 25.0) -> list[tuple[float, float]]:
    """Douglas-Peucker on a local flat projection."""
    if len(pts) < 3:
        return pts
    lat0 = math.radians(pts[0][1])
    xy = [(p[0] * 111_320 * math.cos(lat0), p[1] * 110_574) for p in pts]

    def off(i: int, a: int, b: int) -> float:
        (x, y), (x1, y1), (x2, y2) = xy[i], xy[a], xy[b]
        dx, dy = x2 - x1, y2 - y1
        n = math.hypot(dx, dy)
        return math.hypot(x - x1, y - y1) if n == 0 else abs(dy * x - dx * y + x2 * y1 - y2 * x1) / n

    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        i, d = max(((i, off(i, a, b)) for i in range(a + 1, b)), key=lambda t: t[1], default=(None, 0))
        if i is not None and d > tol_m:
            keep.add(i)
            stack += [(a, i), (i, b)]
    return [pts[i] for i in sorted(keep)]


def main(file: str) -> None:
    rel = json.load(open(file))["elements"][0]
    ways = [[(n["lon"], n["lat"]) for n in m["geometry"]] for m in rel["members"] if m["type"] == "way"]
    g = graph(ways)
    near = [min(g, key=lambda v, p=p: dist(v, (p[1], p[2]))) for p in POINTS]
    for (a, _, _), (b, _, _), s, e in zip(POINTS, POINTS[1:], near, near[1:], strict=False):
        line = simplify(path(g, s, e))
        length = sum(dist(p, q) for p, q in zip(line, line[1:], strict=False))
        wkt = "LINESTRING(" + ", ".join(f"{x:.5f} {y:.5f}" for x, y in line) + ")"
        print(f"{a} -> {b}: {len(line)} points, {length / 1000:.1f} km")
        print(wkt)


if __name__ == "__main__":
    main(sys.argv[1])
