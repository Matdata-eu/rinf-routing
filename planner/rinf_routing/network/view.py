"""The Network view (#158): the routed edges in a bounding box, each with the level a train gets.

An edge's level comes from its track and the search tiers (ADR 0004, network/tiers.py): the
first tier whose rules the track passes for the train gives A (tier 1), B, C or D (tier 4); a
track that fails all four is E. TripleTrail compiles each tier's rules for the train's profile
into SHACL shapes (``rail:compatibilityShapes``), and its SHACL service validates the bbox's
tracks against them, the four tiers at once. Levels are
kept per profile and track, so panning validates only the tracks not seen yet.

This is the level the search tiers route with: a rule the train has no value for is not
checked, as in routing, so the Reporter's level of a route through the edge can be lower (B).
Edges without a track (a section of line without running tracks, links between networks) have
no level.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections import Counter
from collections.abc import Iterable

from ..engine import Route, RouteEdge
from ..journeys import report
from ..models import Level, NetworkLevel
from ..tripletrail import TripleTrail
from . import tiers
from .queries import PGR, PREFIXES, is_iri, net_dataset

SH = "http://www.w3.org/ns/shacl#"
RAIL = "http://w3id.org/tripletrail/rail#"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
WRAPPER = "urn:rr:view:tier-"
MAX_FEATURES = 20_000
CACHE_S = 600.0
CACHE_PROFILES = 32
TIMEOUT_S = 60.0
_TIER_LEVEL = {1: Level.A, 2: Level.B, 3: Level.C, 4: Level.D}

# (env, profile) -> (made at, {track: level}); dropped after CACHE_S, so a rebuilt network
# with changed track values is seen within minutes.
_levels: dict[tuple[str, str], tuple[float, dict[str, Level]]] = {}
_shapes: dict[tuple[str, str, int], tuple[float, str, list[str]]] = {}


class BadBox(ValueError):
    pass


def bbox_polygon(bbox: list[float]) -> str:
    """WKT of ``[west, south, east, north]`` in degrees (WGS 84)."""
    if len(bbox) != 4:
        raise BadBox("bbox is [west, south, east, north]")
    w, s, e, n = bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise BadBox("bbox is [west, south, east, north] in degrees, west < east and south < north")
    return f"POLYGON(({w} {s}, {e} {s}, {e} {n}, {w} {n}, {w} {s}))"


def edges_query(bbox: list[float], day: str, limit: int) -> str:
    """The materialised edges valid on ``day`` whose geometry meets the bbox (spatial index)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError(f"not an ISO date: {day!r}")
    d = f'"{day}"^^<http://www.w3.org/2001/XMLSchema#date>'
    poly = f'"{bbox_polygon(bbox)}"^^<http://www.opengis.net/ont/geosparql#wktLiteral>'
    return (
        PREFIXES
        + f"""PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT ?id ?network ?track ?geom WHERE {{
  ?e a rr:Edge ; rr:edgeId ?id ; rr:level ?network ; rr:geom ?geom .
  FILTER(geof:sfIntersects(?geom, {poly}))
  OPTIONAL {{ ?e rr:track ?track }}
  OPTIONAL {{ ?e rr:validFrom ?vf }} OPTIONAL {{ ?e rr:validUntil ?vu }}
  FILTER((!BOUND(?vf) || ?vf <= {d}) && (!BOUND(?vu) || ?vu >= {d}))
}} LIMIT {limit + 1}"""
    )


_PAIR = re.compile(r"(-?[\d.]+(?:[eE][-+]?\d+)?)\s+(-?[\d.]+(?:[eE][-+]?\d+)?)")


def geojson(wkt: str) -> dict | None:
    """GeoJSON of a WKT LINESTRING (rr:geom is one); None for anything else."""
    m = re.fullmatch(r"\s*LINESTRING\s*\(([^()]*)\)\s*", wkt, re.IGNORECASE)
    coords = [[float(x), float(y)] for x, y in _PAIR.findall(m.group(1))] if m else []
    return (
        {"type": "LineString", "coordinates": [[round(x, 6), round(y, 6)] for x, y in coords]}
        if len(coords) >= 2
        else None
    )


def _shapes_query(profile: str, rules: str) -> str:
    return f"""PREFIX pgr: <{PGR}> PREFIX rail: <{RAIL}>
CONSTRUCT {{ ?s ?p ?o }} WHERE {{ SERVICE <{PGR[:-1]}> {{
  [] pgr:function rail:compatibilityShapes ; pgr:vehicle <{profile}> ; pgr:rules <{rules}> ;
     pgr:subject ?s ; pgr:predicate ?p ; pgr:object ?o . }} }}"""


async def _tier_shapes(tt: TripleTrail, env: str, profile: str, tier: int) -> tuple[str, list[str]]:
    """The tier's rules compiled for the profile: N-Triples, and its node shapes as N-Triples terms."""
    key = (env, profile, tier)
    hit = _shapes.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1], hit[2]
    nt = await tt.construct(net_dataset(env), _shapes_query(profile, tiers.graph(tier)), timeout=TIMEOUT_S)
    node_type = f"<{RDF_TYPE}> <{SH}NodeShape>"
    nodes = sorted({line.split(" ", 1)[0] for line in nt.splitlines() if node_type in line})
    if len(_shapes) >= 4 * CACHE_PROFILES:
        _shapes.clear()
    _shapes[key] = (time.monotonic(), nt, nodes)
    return nt, nodes


def failed_focus_nodes(report_nt: str) -> set[str]:
    """The focus nodes (IRIs) of a SHACL validation report in N-Triples."""
    out = set()
    for line in report_nt.splitlines():
        if f"<{SH}focusNode>" in line:
            obj = line.split(f"<{SH}focusNode>", 1)[1].strip().rstrip(".").strip()
            if obj.startswith("<"):
                out.add(obj[1:-1])
    return out


async def track_levels(tt: TripleTrail, env: str, profile: str, tracks: Iterable[str]) -> dict[str, Level]:
    """The level of each track for the profile (A to E), kept per profile."""
    key = (env, profile)
    hit = _levels.get(key)
    if hit is None or time.monotonic() - hit[0] >= CACHE_S:
        if len(_levels) >= CACHE_PROFILES:
            _levels.pop(min(_levels, key=lambda k: _levels[k][0]))
        hit = _levels[key] = (time.monotonic(), {})
    known = hit[1]
    todo = sorted({t for t in tracks if t not in known and is_iri(t)})
    if not todo:
        return known

    async def failing(tier: int) -> set[str]:
        shapes, nodes = await _tier_shapes(tt, env, profile, tier)
        if not nodes:  # nothing to check in this tier: every track passes
            return set()
        # One wrapper shape per tier holds the targets and asks, for each of the tier's shapes,
        # sh:not of (sh:not that shape): it fails exactly where the shape fails, and the report
        # has one result per failing track without the failed values behind it (sh:node would
        # add them as details; PROD Germany: some 100 MB of report per tier).
        wrap = f"<{WRAPPER}{tier}>"
        lines = [f"{wrap} <{RDF_TYPE}> <{SH}NodeShape> ."]
        for i, n in enumerate(nodes):
            neg = f"<{WRAPPER}{tier}-not-{i}>"
            lines += [f"{wrap} <{SH}not> {neg} .", f"{neg} <{SH}not> {n} ."]
        targets = "\n".join(lines + [f"{wrap} <{SH}targetNode> <{t}> ." for t in todo])
        return failed_focus_nodes(await tt.shacl(net_dataset(env), shapes + "\n" + targets, timeout=TIMEOUT_S))

    # The four tiers at once: TripleTrail validates them in parallel, which beats validating
    # only what the tier before failed when most tracks fail (an AC train in a DC country).
    failed = await asyncio.gather(*(failing(t) for t in (1, 2, 3, 4)))
    for t in todo:
        known[t] = next(
            (_TIER_LEVEL[tier] for tier, f in zip((1, 2, 3, 4), failed, strict=True) if t not in f), Level.E
        )
    return known


async def levels(
    tt: TripleTrail, env: str, profile: str | None, bbox: list[float], day: str, limit: int = MAX_FEATURES
) -> dict:
    """GeoJSON FeatureCollection of the edges in ``bbox`` on ``day`` with their level for the
    profile (None: a train without values a rule reads, so no level). Features are sorted worst
    level first, so a map drawing them in order shows the best track of a section on top."""
    rows = await tt.select(net_dataset(env), edges_query(bbox, day, limit), timeout=TIMEOUT_S)
    truncated = len(rows) > limit
    rows = rows[:limit]
    known = await track_levels(tt, env, profile, (r["track"] for r in rows if r.get("track"))) if profile else {}
    features = []
    for r in rows:
        geom = geojson(r["geom"])
        if geom is None:
            continue
        lvl = known.get(r.get("track") or "")
        features.append(
            {
                "type": "Feature",
                "id": r["id"],
                "geometry": geom,
                "properties": {"track": r.get("track"), "network": r["network"], "level": lvl},
            }
        )
    order = {None: -1, **{lv: i for i, lv in enumerate(reversed(list(Level)))}}
    features.sort(key=lambda f: order[f["properties"]["level"]])
    counts = Counter(f["properties"]["level"] for f in features)
    return {
        "type": "FeatureCollection",
        "env": env,
        "date": day,
        "truncated": truncated,
        "levels": {lv.value: counts.get(lv, 0) for lv in Level} | {"none": counts.get(None, 0)},
        "features": features,
    }


class NoSuchEdge(LookupError):
    pass


def edge_query(edge_id: str) -> str:
    return (
        PREFIXES
        + f"""SELECT ?network ?track ?country ?im ?vf ?vu WHERE {{
  ?e a rr:Edge ; rr:edgeId {json.dumps(edge_id)} ; rr:level ?network .
  OPTIONAL {{ ?e rr:track ?track }} OPTIONAL {{ ?e rr:country ?country }} OPTIONAL {{ ?e rr:im ?im }}
  OPTIONAL {{ ?e rr:validFrom ?vf }} OPTIONAL {{ ?e rr:validUntil ?vu }}
}} LIMIT 1"""
    )


async def edge(tt: TripleTrail, reporter, env: str, edge_id: str, train, day: str) -> dict:
    """One edge's level and findings for the train (#222), as a plan's segment over that edge
    alone shows them: the Reporter's findings of its track, or on a section of line those of the
    section's best track (journeys/report.py). An edge without a track has no level."""
    rows = await tt.select(net_dataset(env), edge_query(edge_id), timeout=TIMEOUT_S)
    if not rows or not ((rows[0].get("vf") or "") <= day <= (rows[0].get("vu") or "9999-12-31")):
        raise NoSuchEdge(f"no edge {edge_id!r} in {env} on {day}")
    r = rows[0]
    track = r.get("track")
    if not track:
        return {"id": edge_id, "level": None, "track": None, "findings": []}
    network = NetworkLevel.SECTION_OF_LINE if r["network"] == "sol" else NetworkLevel.MICRO
    route = Route(
        edges=[
            RouteEdge(
                edge_id=edge_id,
                element=track,
                from_km=0.0,
                to_km=0.0,
                network_level=network,
                country=r["country"].rstrip("/").rsplit("/", 1)[-1] if r.get("country") else None,
                infrastructure_manager=r.get("im"),
            )
        ],
        length_km=0.0,
        tier=2,
    )
    seg = report.segments(route, await reporter.report(env, route, train))[0]
    return {"id": edge_id, "level": seg.level, "track": track, "findings": seg.findings}
