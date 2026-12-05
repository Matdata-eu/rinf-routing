"""Handover candidates for staged journeys (issue #204, ADR 0015).

The places where a staged search (``engine.StagedSearch``) may hand over from one train to
another, and the kinds of handover each allows:

- curated facilities, matched into ``net-{env}`` by the build (#205): their ``rr:kind``
  (``rr:Transloading`` also allows a traction change);
- with ``handover_at_stations`` (default on): stations, freight terminals and border points
  allow a traction change, since locomotive changes at borders are rarely recorded as a
  facility;
- stations allow a change of trains;
- the frontier places of the no-route diagnosis (ADR 0014), with the kinds their type or
  facility gives them, ranked first.

They are kept within ``RR_HANDOVER_CORRIDOR_KM`` (200) of the unconstrained (tier 5) route and
capped at ``MAX_CANDIDATES`` (40): frontier places, then facilities, then border points, freight
terminals and stations, nearest to the route first.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..engine import HandoverPlace, Snapped, Snapper
from ..models import HandoverKind, JourneyOptions, PlaceRef
from ..network import places
from ..network.facilities import FACILITIES_GRAPH
from ..network.links import coords, op_type_code
from ..network.queries import RR, is_iri, net_dataset
from ..tripletrail import TripleTrail

MAX_CANDIDATES = 40
SIMPLIFY_DEG = 0.05  # the route line, about 5 km: far finer than the corridor

# RINF operational point types (concepts/op-types/…)
STATION_TYPES = {"10", "20", "30"}  # station, small station, passenger terminal
FREIGHT_TYPES = {"40"}  # freight terminal
BORDER_TYPES = {"90", "140"}  # border point, domestic border point

FACILITY_KINDS = {
    RR + "Transloading": {HandoverKind.TRANSLOADING, HandoverKind.TRACTION_CHANGE},
    RR + "TractionChange": {HandoverKind.TRACTION_CHANGE},
}

T, C = HandoverKind.TRACTION_CHANGE, HandoverKind.CHANGE_OF_TRAINS


@dataclass
class Candidate:
    iri: str
    type: str = ""
    lon: float | None = None
    lat: float | None = None
    kinds: set[HandoverKind] = field(default_factory=set)
    facility: str | None = None
    frontier: bool = False
    distance_km: float = 0.0

    def rank(self) -> tuple:
        group = (
            0
            if self.frontier
            else 1
            if self.facility
            else 2
            if self.type in BORDER_TYPES
            else 3
            if self.type in FREIGHT_TYPES
            else 4
        )
        return (group, round(self.distance_km, 1), self.iri)


def kinds_of(op_type: str, facility_kinds: set[HandoverKind], at_stations: bool) -> set[HandoverKind]:
    """The handover kinds a place allows, from its facility and its operational point type."""
    kinds = set(facility_kinds)
    if op_type in STATION_TYPES:
        kinds.add(C)
    if at_stations and op_type in STATION_TYPES | FREIGHT_TYPES | BORDER_TYPES:
        kinds.add(T)
    return kinds


# --- the corridor ------------------------------------------------------------------------


def line_of(geometry: dict | None) -> list[tuple[float, float]]:
    """The points of a route's GeoJSON LineString or MultiLineString, in order."""
    if not geometry:
        return []
    parts = geometry["coordinates"] if geometry.get("type") == "MultiLineString" else [geometry.get("coordinates", [])]
    return [(float(x), float(y)) for part in parts for x, y in part]


def simplify(pts: list[tuple[float, float]], tol: float = SIMPLIFY_DEG) -> list[tuple[float, float]]:
    """Douglas-Peucker in degrees, iterative."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay), (bx, by) = pts[i], pts[j]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, at = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm if norm else math.hypot(px - ax, py - ay)
            if d > best:
                best, at = d, k
        if best > tol:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(pts, keep, strict=True) if k]


def distance_km(lon: float, lat: float, line: Sequence[tuple[float, float]]) -> float:
    """Distance from a point to a polyline, on a local equirectangular projection."""
    if not line:
        return 0.0
    kx = 111.32 * math.cos(math.radians(lat))
    ky = 110.57
    best = math.inf
    pts = [((x - lon) * kx, (y - lat) * ky) for x, y in line]
    if len(pts) == 1:
        return math.hypot(*pts[0])
    for (ax, ay), (bx, by) in zip(pts, pts[1:], strict=False):
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / L2))
        best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return best


def bbox(line: Sequence[tuple[float, float]], km: float) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in line], [p[1] for p in line]
    dy = km / 110.57
    dx = km / (111.32 * max(0.1, math.cos(math.radians(max(abs(min(ys)), abs(max(ys)))))))
    return min(xs) - dx, min(ys) - dy, max(xs) + dx, max(ys) + dy


# --- queries -----------------------------------------------------------------------------


def facilities_query() -> str:
    return f"""PREFIX rr: <{RR}>
SELECT ?f ?op ?kind WHERE {{ GRAPH <{FACILITIES_GRAPH}> {{
  ?f a rr:Facility ; rr:atOperationalPoint ?op . OPTIONAL {{ ?f rr:kind ?kind }} }} }}"""


def ops_query(box: tuple[float, float, float, float] | None, also: Sequence[str]) -> str:
    """Operational points of the handover types within ``box`` (all of them without one), and the
    points ``also`` names whatever their type, with type and coordinates."""
    types = ", ".join(
        f"<http://data.europa.eu/949/concepts/op-types/{t}>"
        for t in sorted(STATION_TYPES | FREIGHT_TYPES | BORDER_TYPES)
    )
    named = " ".join(f"<{p}>" for p in dict.fromkeys(also) if is_iri(p))
    within = ""
    if box:
        x0, y0, x1, y1 = box
        within = f"FILTER(?x >= {x0} && ?x <= {x1} && ?y >= {y0} && ?y <= {y1})"
    typed = f"""{{ ?op a era:OperationalPoint ; era:opType ?type . FILTER(?type IN ({types}))
    ?op geo:hasGeometry/geo:asWKT ?w . BIND(st:ST_X(?w) AS ?x) BIND(st:ST_Y(?w) AS ?y) {within} }}"""
    union = (
        f"""{typed} UNION {{ VALUES ?op {{ {named} }} OPTIONAL {{ ?op era:opType ?type }}
    OPTIONAL {{ ?op geo:hasGeometry/geo:asWKT ?w }} }}"""
        if named
        else typed
    )
    return f"""PREFIX era: <http://data.europa.eu/949/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX st: <http://w3id.org/tripletrail/st#>
SELECT ?op (SAMPLE(?type) AS ?t) (SAMPLE(?w) AS ?wkt) WHERE {{
  {union}
}} GROUP BY ?op"""


def select(
    found: dict[str, Candidate],
    line: Sequence[tuple[float, float]],
    corridor_km: float,
    exclude: set[str],
    cap: int = MAX_CANDIDATES,
) -> list[Candidate]:
    """The candidates within the corridor that allow some handover, best ranked first."""
    out = []
    for c in found.values():
        if c.iri in exclude or not c.kinds:
            continue
        if line and c.lon is not None and c.lat is not None:
            c.distance_km = distance_km(c.lon, c.lat, line)
            if c.distance_km > corridor_km:
                continue
        out.append(c)
    return sorted(out, key=Candidate.rank)[:cap]


async def candidates(
    tt: TripleTrail,
    snapper: Snapper,
    env: str,
    origin: Snapped,
    destination: Snapped,
    route_geometry: dict | None,
    options: JourneyOptions,
    corridor_km: float,
    frontier: Sequence[str] = (),
    day: str | None = None,
    cap: int = MAX_CANDIDATES,
) -> list[HandoverPlace]:
    """The handover places for a staged search from ``origin`` to ``destination``, snapped.
    ``route_geometry`` is the tier-5 route's line (without one, no corridor applies);
    ``frontier`` the diagnosis's frontier places."""
    at_stations = getattr(options, "handover_at_stations", True)  # JourneyOptions gains it in #199
    rows = await tt.select(net_dataset(env), facilities_query())
    fac: dict[str, tuple[str, set[HandoverKind]]] = {}
    for r in rows:
        f, kinds = fac.setdefault(r["op"], (r["f"], set()))
        kinds |= FACILITY_KINDS.get(r.get("kind", ""), set())

    line = simplify(line_of(route_geometry))
    box = bbox(line, corridor_km) if line else None
    rows = await tt.select(env, ops_query(box, [*fac, *frontier]))
    found: dict[str, Candidate] = {}
    for r in rows:
        op = r["op"]
        pts = coords(r["wkt"]) if r.get("wkt") else []
        typ = op_type_code(r.get("t"))
        facility, fk = fac.get(op, (None, set()))
        found[op] = Candidate(
            iri=op,
            type=typ,
            lon=pts[0][0] if pts else None,
            lat=pts[0][1] if pts else None,
            kinds=kinds_of(typ, fk, at_stations),
            facility=facility,
            frontier=op in frontier,
        )
    exclude = {p for p in (origin.place_iri, destination.place_iri, origin.ref.iri, destination.ref.iri) if p}
    chosen = select(found, line, corridor_km, exclude, cap)

    async def snap(c: Candidate) -> HandoverPlace | None:
        try:
            s = await snapper.snap(env, PlaceRef(iri=c.iri), day)
        except places.NotSnappable:
            return None
        return HandoverPlace(place=s, kinds=frozenset(c.kinds), facility=c.facility)

    return [h for h in await asyncio.gather(*(snap(c) for c in chosen)) if h is not None]
