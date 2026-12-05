"""Router on TripleTrail (ADR 0006, issue #19): one route search under one search tier.

A call routes on ``rr:net-hybrid`` in ``net-{env}`` from the origin's start vertex to the
destination's end vertex (engine.Snapped), with:

- ``pgr_KSP`` and ``pgr:K k`` for up to k loopless alternatives, cheapest first; with via points,
  one Dijkstra per leg (``<via>#arr`` then ``<via>#dep`` on micro topology are two vertices, so
  pgr_dijkstraVia's single vertex per stop does not fit) and one route;
- below tier 5, the train as a vehicle: its combined values (train.combine) stored as a profile
  by content (engine/stopgap/profiles.py, ADR 0013) and the tier's rules graph
  (network/tiers.py) with ``pgr:focus "c_track"``. Tier 5, or a train without any rule value,
  routes without a filter.

Each route comes back with its edges (the track behind each, its level, country, infrastructure
manager and line speed, from the materialised ``rr:Edge``) and its geometry as GeoJSON. The
journey date picks the network of its validity window (issue #92), today by default: the edges
valid on that date, so the rules read the track version of that date too.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from collections.abc import Sequence

from rdflib import Graph

from ..models import NetworkLevel, Train
from ..network import build, rule_data, tiers, validity
from ..network.links import coords
from ..network.materialise import edge_places, vertex_place  # noqa: F401 (re-exported)
from ..network.queries import HYBRID, PGR, RR, is_iri, net_dataset
from ..rules import parse_rules
from ..train import combine
from ..tripletrail import TripleTrail
from . import Avoid, Route, RouteEdge, Snapped
from .stopgap import profiles

ROUTE_TIMEOUT_S = 60.0


log = logging.getLogger(__name__)

# the name of an operational point or an infrastructure manager, in the environment's dataset
_NAMES = (
    "<http://data.europa.eu/949/opName>|<http://data.europa.eu/949/name>"
    "|<http://www.w3.org/2004/02/skos/core#prefLabel>|<http://www.w3.org/2000/01/rdf-schema#label>"
)
LABEL_BATCH = 200


class DateOutOfRange(LookupError):
    """The journey date is before the network's first validity window."""


def _country(iri: str | None) -> str | None:
    return iri.rstrip("/").rsplit("/", 1)[-1] if iri else None


def avoid_constraint(avoid: Avoid) -> str | None:
    """A ``pgr:constraint`` leaving out the edges that pass an avoided point (``?c_at``) or run
    over an avoided track (``?c_track``). Both may be unbound, and an error would reject the edge,
    hence COALESCE. The IRIs passed is_iri, so they hold no quote or space."""
    parts = [f'!CONTAINS(COALESCE(?c_at, ""), " {p} ")' for p in avoid.places if is_iri(p)]
    tracks = [json.dumps(t) for t in avoid.tracks if is_iri(t)]
    if tracks:
        parts.append(f'!(COALESCE(STR(?c_track), "") IN ({", ".join(tracks)}))')
    return " && ".join(parts) or None


def route_query(
    start: str,
    end: str,
    k: int,
    vehicle: str | None = None,
    rules_graph: str | None = None,
    network: str = HYBRID,
    constraint: str | None = None,
) -> str:
    """pgr_KSP from ``start`` to ``end``; the vertices are strings, written as JSON literals."""
    filt = (
        f'pgr:vehicle <{vehicle}> ; pgr:rules <{rules_graph}> ; pgr:focus "c_track" ;\n     '
        if vehicle and rules_graph
        else ""
    )
    if constraint:
        filt += f"pgr:constraint {json.dumps(constraint)} ;\n     "
    return f"""PREFIX pgr: <{PGR}>
SELECT ?path ?seq ?edge ?node ?cost ?agg ?geom WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_KSP ; pgr:network <{network}> ; pgr:directed true ; pgr:K {int(k)} ;
     pgr:start_vid {json.dumps(start)} ; pgr:end_vid {json.dumps(end)} ;
     {filt}pgr:path_id ?path ; pgr:seq ?seq ; pgr:edge ?edge ; pgr:node ?node ;
     pgr:cost ?cost ; pgr:agg_cost ?agg ; pgr:geom ?geom . }} }} ORDER BY ?path ?seq"""


def paths(rows: list[dict]) -> list[list[dict]]:
    """The steps of each path, in order, without the closing row (no edge)."""
    by: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("edge") not in (None, "", "-1"):
            by[r["path"]].append(r)
    return [sorted(steps, key=lambda r: int(r["seq"])) for _, steps in sorted(by.items(), key=lambda kv: int(kv[0]))]


def geometry(geoms: list[str | None]) -> dict | None:
    """The route's line as GeoJSON: a LineString when its parts join, else a MultiLineString."""
    parts: list[list[list[float]]] = []
    for wkt in geoms:
        pts = [[x, y] for x, y in coords(wkt)] if wkt else []
        if len(pts) < 2:
            continue
        if parts and parts[-1][-1] == pts[0]:
            parts[-1].extend(pts[1:])
        else:
            parts.append(pts)
    if not parts:
        return None
    if len(parts) == 1:
        return {"type": "LineString", "coordinates": parts[0]}
    return {"type": "MultiLineString", "coordinates": parts}


class TripleTrailRouter:
    def __init__(self, tt: TripleTrail, rules_ttl: str | None = None) -> None:
        self._tt = tt
        ttl = rules_ttl if rules_ttl is not None else rule_data.read_rules()
        self._vehicle_paths = rule_data.vehicle_paths(ttl)
        self._rules = tuple(parse_rules(Graph().parse(data=ttl, format="turtle")))
        self._names: dict[str, str | None] = {}  # IRI to name (None: has none), kept between requests
        self._uopids: dict[str, str | None] = {}  # IRI to era:uopid (None: has none)

    async def names(self, env: str, iris: set[str]) -> dict[str, str]:
        """Names (English or untagged) of operational points and infrastructure managers, read from
        the environment's dataset. A failed read leaves them unnamed: the web shows the IRI."""
        todo = sorted(i for i in iris if i not in self._names and is_iri(i))
        try:
            for n in range(0, len(todo), LABEL_BATCH):
                chunk = todo[n : n + LABEL_BATCH]
                rows = await self._tt.select(
                    env,
                    f"""SELECT ?x ?l WHERE {{ VALUES ?x {{ {" ".join(f"<{x}>" for x in chunk)} }}
  ?x {_NAMES} ?l FILTER(lang(?l) = "en" || lang(?l) = "") }}""",
                    timeout=ROUTE_TIMEOUT_S,
                )
                got: dict[str, str] = {}
                for r in rows:
                    got.setdefault(r["x"], r["l"])
                self._names |= {x: got.get(x) for x in chunk}
        except Exception as e:  # TripleTrail down: places and IMs by IRI
            log.warning("place names not read: %s", e)
        return {i: v for i in iris if (v := self._names.get(i))}

    async def uopids(self, env: str, iris: set[str]) -> dict[str, str]:
        """era:uopid of operational points, read from the environment's dataset (rinf-routebook#55:
        the IRI holds the UOPID in few countries). A failed read leaves them out."""
        todo = sorted(i for i in iris if i not in self._uopids and is_iri(i))
        try:
            for n in range(0, len(todo), LABEL_BATCH):
                chunk = todo[n : n + LABEL_BATCH]
                rows = await self._tt.select(
                    env,
                    f"""SELECT ?x ?u WHERE {{ VALUES ?x {{ {" ".join(f"<{x}>" for x in chunk)} }}
  ?x <http://data.europa.eu/949/uopid> ?u }}""",
                    timeout=ROUTE_TIMEOUT_S,
                )
                got: dict[str, str] = {}
                for r in rows:
                    got.setdefault(r["x"], r["u"])
                self._uopids |= {x: got.get(x) for x in chunk}
        except Exception as e:  # TripleTrail down: places without codes
            log.warning("place codes not read: %s", e)
        return {i: v for i in iris if (v := self._uopids.get(i))}

    async def vehicle(self, env: str, train: Train, tier: int) -> str | None:
        """The profile node routing filters with, written into net-{env} when absent; None for
        tier 5 or a train without any value a rule reads."""
        if tiers.graph(tier) is None:
            return None
        p = profiles.from_combined(combine(self._rules, train), self._vehicle_paths)
        if len(p.triples) <= 1:  # only its type: nothing to check
            return None
        await profiles.ensure(self._tt, env, p, timeout=ROUTE_TIMEOUT_S)
        return p.iri

    async def _search(
        self,
        env: str,
        start: str,
        end: str,
        k: int,
        vehicle: str | None,
        tier: int,
        network: str = HYBRID,
        constraint: str | None = None,
    ) -> list[list[dict]]:
        q = route_query(start, end, k, vehicle, tiers.graph(tier), network, constraint)
        return paths(await self._tt.select(net_dataset(env), q, timeout=ROUTE_TIMEOUT_S))

    async def _edges(self, env: str, ids: set[str]) -> dict[str, dict]:
        if not ids:
            return {}
        values = " ".join(json.dumps(i) for i in sorted(ids))
        rows = await self._tt.select(
            net_dataset(env),
            f"""PREFIX rr: <{RR}>
SELECT ?id (SAMPLE(?l) AS ?level) (MIN(STR(?t)) AS ?track) (SAMPLE(?c) AS ?country) (SAMPLE(?i) AS ?im)
       (SAMPLE(?s) AS ?speed) (GROUP_CONCAT(DISTINCT STR(?o); separator=" ") AS ?ops) WHERE {{
  VALUES ?id {{ {values} }}
  ?e rr:edgeId ?id ; rr:level ?l .
  OPTIONAL {{ ?e rr:track ?t }} OPTIONAL {{ ?e rr:country ?c }} OPTIONAL {{ ?e rr:im ?i }}
  OPTIONAL {{ ?e rr:speed ?s }} OPTIONAL {{ ?e rr:op ?o }}
}} GROUP BY ?id""",
            timeout=ROUTE_TIMEOUT_S,
        )
        return {r["id"]: r for r in rows}

    def _route(self, steps: list[dict], end: str, info: dict[str, dict], tier: int, meta: dict) -> Route:
        edges, km = [], 0.0
        nodes = [s["node"] for s in steps] + [end]
        for i, s in enumerate(steps):
            d = info.get(s["edge"], {})
            length = float(s["cost"]) / 1000
            edges.append(
                RouteEdge(
                    edge_id=s["edge"],
                    element=d.get("track") or s["edge"],
                    from_km=round(km, 3),
                    to_km=round(km + length, 3),
                    network_level=NetworkLevel(d.get("level", "sol")),
                    country=_country(d.get("country")),
                    infrastructure_manager=d.get("im"),
                    line_speed_kmh=float(d["speed"]) if d.get("speed") else None,
                    places=edge_places(nodes[i], nodes[i + 1], (d.get("ops") or "").split()),
                )
            )
            km += length
        return Route(
            edges=edges,
            length_km=round(km, 3),
            tier=tier,
            geometry=geometry([s.get("geom") for s in steps]),
            meta={**meta, "vertices": nodes},
        )

    async def routes(
        self,
        env: str,
        origin: Snapped,
        destination: Snapped,
        via: Sequence[Snapped],
        train: Train,
        tier: int,
        k: int,
        date: str | None,
        avoid: Avoid = Avoid(),
    ) -> list[Route]:
        day = date or validity.today()
        network = await build.network_for(self._tt, env, day)
        if network is None:
            raise DateOutOfRange(f"no network for {day} in {env}: before its first validity window")
        vehicle = await self.vehicle(env, train, tier)
        constraint = avoid_constraint(avoid)
        meta = {
            "vehicle": vehicle,
            "rules": tiers.graph(tier) if vehicle else None,
            "network": network,
            "constraint": constraint,
            "date": validity.iso_day(day),  # the Reporter takes the tracks valid on it (#303)
        }
        stops = [origin, *via, destination]
        if len(stops) == 2:
            found = await self._search(
                env, origin.depart[0], destination.arrive[0], k, vehicle, tier, network, constraint
            )
        else:
            legs = []
            for a, b in zip(stops, stops[1:], strict=False):
                leg = await self._search(env, a.depart[0], b.arrive[0], 1, vehicle, tier, network, constraint)
                if not leg:
                    return []  # a leg without a route: no route through every via point
                legs.append(leg[0])
            found = [[s for leg in legs for s in leg]]
        info = await self._edges(env, {s["edge"] for p in found for s in p})
        end = destination.arrive[0]
        routes = [self._route(p, end, info, tier, meta) for p in found]
        iris = {x for r in routes for e in r.edges for x in [*e.places, e.infrastructure_manager] if x}
        names = await self.names(env, iris)
        codes = await self.uopids(env, {x for r in routes for e in r.edges for x in e.places if x})
        for r in routes:
            r.labels = names
            r.uopids = codes
        return routes
