"""Where and why the network is cut for a train (issue #63): the Diagnoser of the engine seam
(ADR 0006) until TripleTrail explains a missing route itself (tripletrail#945).

For each leg, under the search tier the request's options accept:

1. A route at that tier: nothing to explain (``connected``).
2. No route even without rules (tier 5) on the journey's date: ``not-connected``, with the
   datasets of the two places, since no track joins them.
3. Otherwise ``cut-by-rule``. What the origin reaches under the tier's rules (``pgr_drivingDistance``
   forward from its departure vertices) and what is joined to the destination (undirected, from
   its arrival vertices) are two parts of the network; the edges of the dated network between
   them are the ones the rules left out. When the parts do not touch (another cut lies between
   them), the edges leaving the origin's part are taken instead. The Reporter says which rule
   leaves each edge out; the cuts are grouped by rule, with the operational points on the
   origin's side.

For a map (#173), each cut carries the line of its edges, and ``cut-by-rule`` and
``not-connected`` carry the outline of each part: the concave hull of the edges of its
shortest-path tree (``pgr:edge``) on a 5 km grid, run next to the Reporter.

With via points each leg is diagnosed in turn; when a leg is cut but the journey without the via
points is not, the kind is ``cut-by-via``. Avoided places and tracks (#155) are left out of every
search and reach; when avoiding them is what leaves no route, the kind is ``cut-by-avoid``.

The destination's part is undirected: railway edges mostly run both ways, and pgRouting has no
reverse search, so a one-way approach to the destination can make the frontier a little wide.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Sequence

import httpx

from ...levels import level_of, tier_admits
from ...models import (
    Cut,
    DatasetUsed,
    Diagnosis,
    DiagnosisKind,
    Finding,
    NetworkLevel,
    Place,
    RuleResult,
    Train,
)
from ...network import build, places, tiers, validity
from ...network.queries import PGR, RR, net_dataset
from ...tripletrail import TripleTrail, TripleTrailError
from .. import Avoid, Reporter, Route, RouteEdge, Snapped
from ..tt_router import DateOutOfRange, TripleTrailRouter, avoid_constraint, edge_places, geometry

log = logging.getLogger(__name__)

TIMEOUT_S = 60.0
AREA_TIMEOUT_S = 15.0  # an outline is a nice-to-have: never hold the diagnosis for it
FAR = "1e15"  # a driving distance past every route: the whole reachable part


def reach(
    vertices: Sequence[str],
    network: str,
    vehicle: str | None,
    rules: str | None,
    directed: bool,
    var: str,
    constraint: str | None = None,
    edge: str | None = None,
) -> str:
    """The SERVICE block binding ``?{var}`` to every vertex reached from ``vertices`` and, with
    ``edge``, ``?{edge}`` to the edge of the shortest-path tree that reaches it."""
    starts = " ; ".join(f"pgr:start_vid {json.dumps(v)}" for v in vertices)
    filt = f'pgr:vehicle <{vehicle}> ; pgr:rules <{rules}> ; pgr:focus "c_track" ; ' if vehicle and rules else ""
    if constraint:
        filt += f"pgr:constraint {json.dumps(constraint)} ; "
    return f"""SERVICE <http://w3id.org/tripletrail/pgr> {{
    [] pgr:function pgr:pgr_drivingDistance ; pgr:network <{network}> ; pgr:directed {str(directed).lower()} ;
       {starts} ; pgr:distance {FAR} ; {filt}pgr:node ?{var}{f" ; pgr:edge ?{edge}" if edge else ""} . }}"""


def _valid(day: str) -> str:
    d = f'"{validity.iso_day(day)}"^^<http://www.w3.org/2001/XMLSchema#date>'
    return (
        "OPTIONAL { ?e rr:validFrom ?vf } OPTIONAL { ?e rr:validUntil ?vu }\n"
        f"  FILTER((!BOUND(?vf) || ?vf <= {d}) && (!BOUND(?vu) || ?vu >= {d}))"
    )


_COLUMNS = """?e ?f ?d (SAMPLE(?lv) AS ?level) (SAMPLE(STR(?tr)) AS ?track)
       (GROUP_CONCAT(DISTINCT STR(?op); separator=" ") AS ?ops) (SAMPLE(STR(?g)) AS ?geom)"""
_EDGE = """?e rr:level ?lv . OPTIONAL { ?e rr:track ?tr } OPTIONAL { ?e rr:op ?op } OPTIONAL { ?e rr:geom ?g }"""

GEOF = "http://www.opengis.net/def/function/geosparql/"
ST = "http://w3id.org/tripletrail/st#"
GRID_DEG = 0.05  # about 5 km: the hull is taken over the grid cells the part's edges end in
DECIMALS = 3  # coordinates rounded to about 100 m: finer than the grid, and a smaller answer


def area_query(part: str) -> str:
    """The outline of a reached part: the concave hull of the grid cells (``GRID_DEG``) that the
    ends of its shortest-path tree's edges fall in (``part`` is a reach block binding ``?x`` to
    the edges), simplified to the grid. A whole continent is a few thousand cells, not the
    millions of points of its lines (#219 review: 8 s and 4.4 MB from Vilnius on PROD)."""
    return f"""PREFIX pgr: <{PGR}>
PREFIX rr: <{RR}>
PREFIX geof: <{GEOF}>
PREFIX st: <{ST}>
SELECT (geof:asGeoJSON(st:ST_SimplifyPreserveTopology(geof:aggConcaveHull(?p), {GRID_DEG})) AS ?area)
       (COUNT(?p) AS ?cells) WHERE {{
  {{ SELECT DISTINCT ?p WHERE {{
    {part}
    ?e rr:edgeId ?x ; rr:geom ?g .
    VALUES ?end {{ false true }}
    BIND(st:ST_SnapToGrid(IF(?end, st:ST_EndPoint(?g), st:ST_StartPoint(?g)), {GRID_DEG}) AS ?p)
  }} }}
}}"""


def rounded(geojson: dict) -> dict:
    """The GeoJSON with every coordinate rounded to ``DECIMALS``."""

    def r(c):
        return [round(x, DECIMALS) for x in c] if c and isinstance(c[0], float | int) else [r(x) for x in c]

    return {**geojson, "coordinates": r(geojson["coordinates"])} if "coordinates" in geojson else geojson


def between_query(origin: str, destination: str, day: str) -> str:
    """Edges of the dated network from the origin's part (?f) to the destination's (?d), either
    way along the edge."""
    return f"""PREFIX pgr: <{PGR}>
PREFIX rr: <{RR}>
SELECT {_COLUMNS} WHERE {{
  {origin}
  {destination}
  {{ ?e rr:source ?f ; rr:target ?d }} UNION {{ ?e rr:source ?d ; rr:target ?f ; rr:reverseCost ?rc }}
  {_EDGE}
  {_valid(day)}
}} GROUP BY ?e ?f ?d"""


def leaving_query(origin: str, origin_as_d: str, day: str) -> str:
    """Edges of the dated network leaving the origin's part (?f) to a vertex outside it (?d);
    ``origin_as_d`` is the same reach binding ``?d``."""
    return f"""PREFIX pgr: <{PGR}>
PREFIX rr: <{RR}>
SELECT {_COLUMNS} WHERE {{
  {origin}
  {{ ?e rr:source ?f ; rr:target ?d }} UNION {{ ?e rr:target ?f ; rr:source ?d ; rr:reverseCost ?rc }}
  MINUS {{ {origin_as_d} }}
  {_EDGE}
  {_valid(day)}
}} GROUP BY ?e ?f ?d"""


def blocking(findings: Sequence[Finding], tier: int) -> list[Finding]:
    """The findings that leave an edge out of the tier's network."""
    return [f for f in findings if f.result is not RuleResult.NOT_CHECKED and not tier_admits(tier, level_of([f]))]


def side_place(row: dict) -> str | None:
    """The operational point on the origin's side of a cut edge."""
    ops = (row.get("ops") or "").split()
    along = edge_places(row["f"], row["d"], ops)
    return along[0] if along else None


def group_cuts(rows: list[dict], findings: dict[str, dict[str, list[Finding]]], tier: int) -> list[dict]:
    """Per rule: its first blocking finding, the origin-side points, elements, edge count and the
    cut edges' lines."""
    by: dict[str, dict] = {}
    for r in rows:
        element = r.get("track") or r["e"]
        per_track = findings.get(element, {})
        fs = per_track.get(element) or next(iter(per_track.values()), [])
        for f in blocking(fs, tier):
            g = by.setdefault(f.rule, {"finding": f, "places": [], "elements": [], "edges": 0, "geoms": []})
            g["edges"] += 1
            g["geoms"].append(r.get("geom"))
            if (p := side_place(r)) and p not in g["places"]:
                g["places"].append(p)
            if element not in g["elements"]:
                g["elements"].append(element)
    return sorted(by.values(), key=lambda g: (-g["edges"], g["finding"].key))


async def _nothing() -> dict:
    return {}


def _list(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]


class StopgapDiagnoser:
    def __init__(self, tt: TripleTrail, router: TripleTrailRouter, reporter: Reporter) -> None:
        self._tt, self._router, self._reporter = tt, router, reporter

    async def diagnose(
        self,
        env: str,
        stops: Sequence[Snapped],
        train: Train,
        tier: int,
        date: str | None,
        avoid: Avoid = Avoid(),
    ) -> Diagnosis:
        t0 = time.perf_counter()
        day = date or validity.today()
        network = await build.network_for(self._tt, env, day)
        if network is None:
            raise DateOutOfRange(f"no network for {day} in {env}: before its first validity window")

        async def route(a: Snapped, b: Snapped, t: int, keep_away: Avoid = avoid) -> bool:
            return bool(await self._router.routes(env, a, b, [], train, t, 1, date, keep_away))

        for leg, (a, b) in enumerate(zip(stops, stops[1:], strict=False)):
            if await route(a, b, tier):
                continue
            if avoid and await route(a, b, tier, Avoid()):
                d = self._avoided(a, b, tier, avoid, "at this level")
            elif len(stops) > 2 and await route(stops[0], stops[-1], tier):
                d = self._via(a, b, stops, tier)
            elif not await route(a, b, 5):
                if avoid and await route(a, b, 5, Avoid()):
                    d = self._avoided(a, b, tier, avoid, "for any train")
                else:
                    d = await self._not_connected(env, a, b, tier, day, network, avoid_constraint(avoid))
            else:
                d = await self._cut(env, a, b, train, tier, day, network, avoid_constraint(avoid))
            d.leg = leg
            d.timings_ms["total"] = round((time.perf_counter() - t0) * 1000, 1)
            return d
        return Diagnosis(
            kind=DiagnosisKind.CONNECTED,
            tier=tier,
            message=f"A route reaches the accepted level (search tier {tier}): nothing cuts the network.",
            timings_ms={"total": round((time.perf_counter() - t0) * 1000, 1)},
        )

    @staticmethod
    def _avoided(a: Snapped, b: Snapped, tier: int, avoid: Avoid, scope: str) -> Diagnosis:
        return Diagnosis(
            kind=DiagnosisKind.CUT_BY_AVOID,
            tier=tier,
            message=f"Avoiding {_list(list(avoid.labels))} leaves no route from {a.label} to {b.label} {scope}; "
            "without avoiding it there is one.",
        )

    @staticmethod
    def _via(a: Snapped, b: Snapped, stops: Sequence[Snapped], tier: int) -> Diagnosis:
        vias = _list([s.label for s in stops[1:-1]])
        return Diagnosis(
            kind=DiagnosisKind.CUT_BY_VIA,
            tier=tier,
            message=f"No route at this level runs from {a.label} to {b.label}, so none passes {vias}; "
            f"{stops[0].label} to {stops[-1].label} has one without the via points.",
        )

    async def _graphs(self, env: str, op: str | None) -> list[str]:
        if not op:
            return []
        rows = await self._tt.select(env, f"SELECT DISTINCT ?g WHERE {{ GRAPH ?g {{ <{op}> ?p ?o }} }}")
        return sorted(r["g"] for r in rows)

    async def _area(self, env: str, part: str) -> tuple[dict | None, bool]:
        """GeoJSON outline of a reached part (None when it holds no edge with a line), and whether
        it failed: an error or a timeout leaves the outline out, not the diagnosis."""
        try:
            rows = await self._tt.select(net_dataset(env), area_query(part), timeout=AREA_TIMEOUT_S)
        except (TripleTrailError, httpx.TimeoutException) as e:
            log.warning("diagnosis area left out: %s", e)
            return None, True
        area = rows[0].get("area") if rows and int(rows[0].get("cells") or 0) else None
        return (rounded(json.loads(area)) if area else None), False

    async def _areas(
        self,
        env: str,
        a: Snapped,
        b: Snapped,
        network: str,
        vehicle: str | None = None,
        rules: str | None = None,
        constraint: str | None = None,
    ) -> tuple[dict | None, dict | None, dict[str, float]]:
        """The outlines of what the origin reaches and of what is joined to the destination, and
        their timings (``areas``, and ``areas_failed``: how many were left out)."""
        t0 = time.perf_counter()
        origin = reach(a.depart, network, vehicle, rules, True, "n", constraint, edge="x")
        dest = reach(b.arrive, network, vehicle, rules, False, "n", constraint, edge="x")
        (oa, of), (da, df) = await asyncio.gather(self._area(env, origin), self._area(env, dest))
        timings = {"areas": round((time.perf_counter() - t0) * 1000, 1)}
        if of or df:
            timings["areas_failed"] = float(of + df)
        return oa, da, timings

    async def _not_connected(
        self, env: str, a: Snapped, b: Snapped, tier: int, day: str, network: str, constraint: str | None
    ) -> Diagnosis:
        (ga, gb), (oa, da, timings) = await asyncio.gather(
            asyncio.gather(self._graphs(env, a.place_iri), self._graphs(env, b.place_iri)),
            self._areas(env, a, b, network, constraint=constraint),
        )
        used = list(dict.fromkeys(ga + gb))
        if ga and ga == gb:
            named = f" Both are published in {_list(ga)}, which has no track between them that day."
        elif ga and gb:
            named = f" {a.label} is published in {_list(ga)}, {b.label} in {_list(gb)}."
        else:
            named = ""
        return Diagnosis(
            kind=DiagnosisKind.NOT_CONNECTED,
            tier=tier,
            message=f"{a.label} and {b.label} are not connected on {day}: no track joins them, "
            f"whatever the train.{named}",
            datasets=[DatasetUsed(graph=g, label=g.rsplit("/", 1)[-1]) for g in used],
            origin_area=oa,
            destination_area=da,
            timings_ms=timings,
        )

    async def _cut(
        self,
        env: str,
        a: Snapped,
        b: Snapped,
        train: Train,
        tier: int,
        day: str,
        network: str,
        constraint: str | None = None,
    ) -> Diagnosis:
        timings: dict[str, float] = {}
        t0 = time.perf_counter()
        vehicle = await self._router.vehicle(env, train, tier)
        rules = tiers.graph(tier)
        origin = reach(a.depart, network, vehicle, rules, True, "f", constraint)
        dest = reach(b.arrive, network, vehicle, rules, False, "d", constraint)
        ds = net_dataset(env)
        rows = await self._tt.select(ds, between_query(origin, dest, day), timeout=TIMEOUT_S)
        if not rows:  # another cut lies between the two parts: say where the origin's part ends
            again = reach(a.depart, network, vehicle, rules, True, "d", constraint)
            rows = await self._tt.select(ds, leaving_query(origin, again, day), timeout=TIMEOUT_S)
        timings["reach"] = round((time.perf_counter() - t0) * 1000, 1)

        t1 = time.perf_counter()
        route = Route(
            edges=[
                RouteEdge(
                    edge_id=r["e"],
                    element=r.get("track") or r["e"],
                    from_km=0.0,
                    to_km=0.0,
                    network_level=NetworkLevel(r.get("level") or "sol"),
                )
                for r in rows
            ],
            length_km=0.0,
            tier=tier,
        )
        findings, (oa, da, area_timings) = await asyncio.gather(
            self._reporter.report(env, route, train) if rows else _nothing(),
            self._areas(env, a, b, network, vehicle, rules, constraint),
        )
        groups = group_cuts(rows, findings, tier)
        iris = list(dict.fromkeys(p for g in groups for p in g["places"]))
        found = await asyncio.gather(*(places.details(self._tt, env, p) for p in iris))
        by_iri = {p: d or Place(iri=p, label=p) for p, d in zip(iris, found, strict=True)}
        timings["report"] = round((time.perf_counter() - t1) * 1000, 1)
        timings.update(area_timings)

        cuts = [
            Cut(
                rule=g["finding"].rule,
                key=g["finding"].key,
                result=g["finding"].result,
                category=g["finding"].category,
                derogable=g["finding"].derogable,
                message=g["finding"].message,
                places=[by_iri[p] for p in g["places"]],
                elements=g["elements"],
                edges=g["edges"],
                geometry=geometry(g["geoms"]),
            )
            for g in groups
        ]
        if cuts:
            top = cuts[0]
            where = f" (at {_list([p.label for p in top.places])})" if top.places else ""
            more = f" {len(cuts) - 1} more rule(s) cut it too." if len(cuts) > 1 else ""
            message = f"{top.message.rstrip().rstrip('.')}{where}.{more}"
        else:
            message = (
                f"The train's rules leave no route from {a.label} to {b.label} at search tier {tier}, "
                "but the edges they leave out could not be named."
            )
        return Diagnosis(
            kind=DiagnosisKind.CUT_BY_RULE,
            tier=tier,
            message=message,
            rule=cuts[0].key if cuts else None,
            frontier=list(by_iri.values()),
            cuts=cuts,
            origin_area=oa,
            destination_area=da,
            timings_ms=timings,
        )
