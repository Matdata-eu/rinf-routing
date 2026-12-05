"""Place search and snapping to the routing network (issue #18).

- ``search``: operational points by name or code, from TripleTrail's full-text index over the
  environment's RINF graphs (``tt:search``; compose indexes ``era:opName`` and ``era:uopid``). An
  exact code ranks first.
- ``nearest``: operational points nearest a map position (``geof:distance`` ordered with
  ``LIMIT``, which TripleTrail answers from its spatial index).
- ``snap``: an operational point, or a map position (its nearest operational point on the
  network), to vertices of ``rr:net-hybrid`` in ``net-{env}``:

  - on micro topology, a route starts at ``<op>#dep`` and ends at ``<op>#arr``. Those connect to
    the elements the point is placed on, through its net point reference, else its net area
    reference, in both directions (``#fwd`` and ``#bwd``; see micro-op-attach.rq);
  - on the section-of-line level (no micro topology, or its graph failed the gate), the point's
    IRI is both the start and the end vertex.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..models import NetworkLevel, Place
from ..tripletrail import TripleTrail, TripleTrailError
from . import validity
from .links import position
from .queries import CURATED_GRAPH, PREFIXES, RR, is_iri, net_dataset

TT_FN = "http://w3id.org/tripletrail/fn#"
GEO = """PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
PREFIX uom: <http://www.opengis.net/def/uom/OGC/1.0/>
"""
NEAREST_CANDIDATES = 10


async def _valid_on(tt: TripleTrail, env: str, places: list[Place], day: str | None = None) -> list[Place]:
    """The places valid on ``day`` (ISO, default today): of a point RINF publishes in two
    versions (Germany, until and from a timetable change), only that day's, as the day's network
    holds it (issues #91, #93)."""
    periods = await validity.load(tt, env, [p.iri for p in places])
    day = validity.iso_day(day) if day else validity.today()
    return [p for p in places if periods.get(p.iri, validity.ALWAYS).contains(day)]


class NotSnappable(LookupError):
    """The place is not an operational point on the routing network."""


@dataclass
class Snap:
    place: Place
    network_level: NetworkLevel
    depart: list[str]  # vertices a route may start from
    arrive: list[str]  # vertices a route may end at
    method: str  # "point" or "area" (net reference used), "sol"
    entries: list[str] = field(default_factory=list)  # micro: element directions left from depart


def _words(q: str) -> str:
    """The query as words for tt:search, the last one as a prefix (search as you type)."""
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " ".join(words[:-1] + [words[-1] + "*"]) if words else ""


def _exact(q: str) -> str:
    """The query as whole words for tt:search."""
    return " ".join(re.findall(r"\w+", q, flags=re.UNICODE))


def _country(iri: str | None) -> str | None:
    return iri.rstrip("/").rsplit("/", 1)[-1] if iri else None


def _place(r: dict) -> Place:
    lon, lat = position(r) or (None, None)
    return Place(
        iri=r["op"],
        label=r.get("label") or r.get("uopid") or r["op"],
        uopid=r.get("uopid"),
        country=_country(r.get("country")),
        lon=lon,
        lat=lat,
    )


_DETAILS = """  OPTIONAL { ?op era:opName ?name }
  OPTIONAL { ?op era:uopid ?u }
  OPTIONAL { ?op era:inCountry ?c }
  OPTIONAL { ?op geo:hasGeometry/geo:asWKT ?w0 }
  OPTIONAL { ?op era:primaryLocation/era:netReference/geo:hasGeometry/geo:asWKT ?w1 }
  OPTIONAL { ?op era:netReference/geo:hasGeometry/geo:asWKT ?w2 }"""
# Most points have their position on their net reference, not on themselves (#170). STR():
# TripleTrail 0.3.4 drops the rows of a SAMPLE over geometry literals in a GRAPH block.
_AGG = (
    "(SAMPLE(?name) AS ?label) (SAMPLE(?u) AS ?uopid) (SAMPLE(?c) AS ?country) "
    "(SAMPLE(STR(?w0)) AS ?wkt) (SAMPLE(STR(?w1)) AS ?wkt1) (SAMPLE(STR(?w2)) AS ?wkt2)"
)


async def search(tt: TripleTrail, env: str, q: str, limit: int = 10, day: str | None = None) -> list[Place]:
    """Operational points by name or code. The words are searched as typed and with the last
    one as a prefix: a short last word ("Oslo S") as a prefix matches so many terms that the
    whole-word hit falls outside the search's candidates (#268)."""
    words = _words(q)
    if not words:
        return []
    rows = await tt.select(
        env,
        PREFIXES
        + GEO
        + f"""PREFIX tt: <{TT_FN}>
SELECT ?op {_AGG} (MAX(?score) AS ?best) WHERE {{
  {{ ?op tt:search ({json.dumps(_exact(q))} ?score ?lit {limit * 5}) }}
  UNION {{ ?op tt:search ({json.dumps(words)} ?score ?lit {limit * 5}) }}
  ?op a era:OperationalPoint .
{_DETAILS}
}} GROUP BY ?op ORDER BY DESC(?best) LIMIT {limit * 2}""",
    )
    code = q.strip().upper()
    found = [_place(r) for r in rows]
    seen = {p.iri for p in found}
    found += [p for p in await _curated(tt, env) if p.iri not in seen and _matches(p, q)]
    places = await _valid_on(tt, env, found, day)
    # An exact code first, then the exact name, then names that start with the query, then the
    # search's order.
    start = q.strip().casefold()
    places.sort(key=lambda p: (p.uopid != code, p.label.casefold() != start, not p.label.casefold().startswith(start)))
    return places[:limit]


async def _curated(tt: TripleTrail, env: str) -> list[Place]:
    """The operational points of the curated data RINF lacks (#225), which the network build
    loads into net-{env} only, so the search over the RINF graphs does not see them (#403). A
    handful of points: read whole, matched here."""
    try:
        rows = await tt.select(
            net_dataset(env),
            PREFIXES
            + GEO
            + f"""SELECT ?op {_AGG} WHERE {{ GRAPH <{CURATED_GRAPH}> {{
  ?op a era:OperationalPoint .
{_DETAILS}
}} }} GROUP BY ?op""",
        )
    except TripleTrailError:  # no network built yet
        return []
    return [_place(r) for r in rows]


def _matches(place: Place, q: str) -> bool:
    """Every word of the query in the point's name or code, ignoring case."""
    text = f"{place.label} {place.uopid or ''}".casefold()
    words = q.casefold().split()
    return bool(words) and all(w in text for w in words)


async def details(tt: TripleTrail, env: str, op: str) -> Place | None:
    if not is_iri(op):
        return None
    rows = await tt.select(
        env,
        PREFIXES
        + GEO
        + f"""SELECT ?op {_AGG} WHERE {{
  VALUES ?op {{ <{op}> }}
  ?op a era:OperationalPoint .
{_DETAILS}
}} GROUP BY ?op""",
    )
    if rows:
        return _place(rows[0])
    return next((p for p in await _curated(tt, env) if p.iri == op), None)


async def nearest(
    tt: TripleTrail, env: str, lon: float, lat: float, k: int = NEAREST_CANDIDATES, day: str | None = None
) -> list[Place]:
    """The ``k`` operational points nearest a position valid on ``day`` (default today), nearest first."""
    point = f'"POINT({lon:.7f} {lat:.7f})"^^geo:wktLiteral'
    rows = await tt.select(
        env,
        PREFIXES
        + GEO
        + f"""SELECT ?op ?w ?d WHERE {{
  ?op a era:OperationalPoint ; geo:hasGeometry ?geom .
  ?geom geo:asWKT ?w .
  BIND(geof:distance(?w, {point}, uom:metre) AS ?d)
}} ORDER BY ?d LIMIT {k * 2}""",
    )
    seen, out = set(), []
    for r in rows:
        if r["op"] in seen:
            continue
        seen.add(r["op"])
        out.append(_place({"op": r["op"], "wkt": r["w"]}))
    return (await _valid_on(tt, env, out, day))[:k]


async def _vertices(tt: TripleTrail, env: str, op: str) -> dict[str, list[str]]:
    """Which of the point's vertices the network has, with the targets of ``<op>#dep``."""
    rows = await tt.select(
        net_dataset(env),
        f"""PREFIX rr: <{RR}>
SELECT DISTINCT ?v ?next WHERE {{
  VALUES ?v {{ {json.dumps(op + "#dep")} {json.dumps(op + "#arr")} {json.dumps(op)} }}
  {{ ?e rr:source ?v . OPTIONAL {{ ?e rr:target ?next }} }} UNION {{ ?e rr:target ?v }}
}}""",
    )
    out: dict[str, list[str]] = {}
    for r in rows:
        out.setdefault(r["v"], [])
        if r.get("next"):
            out[r["v"]].append(r["next"])
    return out


async def _net_reference(tt: TripleTrail, env: str, op: str) -> str:
    rows = await tt.select(
        env,
        PREFIXES + f"SELECT ?x WHERE {{ <{op}> era:netReference/era:hasTopoCoordinate ?x }} LIMIT 1",
    )
    return "point" if rows else "area"


async def snap_point(tt: TripleTrail, env: str, op: str, place: Place | None = None) -> Snap:
    if not is_iri(op):  # it comes from the request and is written into queries as <op>
        raise NotSnappable(f"not an operational point IRI: {op[:80]!r}")
    found = await _vertices(tt, env, op)
    place = place or await details(tt, env, op) or Place(iri=op, label=op)
    dep, arr = op + "#dep", op + "#arr"
    if dep in found and arr in found:
        return Snap(
            place=place,
            network_level=NetworkLevel.MICRO,
            depart=[dep],
            arrive=[arr],
            method=await _net_reference(tt, env, op),
            entries=sorted(found[dep]),
        )
    if op in found:
        return Snap(place=place, network_level=NetworkLevel.SECTION_OF_LINE, depart=[op], arrive=[op], method="sol")
    raise NotSnappable(f"{place.label} ({op}) is not on the routing network of {env}")


async def version_on(tt: TripleTrail, env: str, op: str, day: str | None) -> str:
    """The version of operational point ``op`` valid on ``day``. RINF republishes a country as
    a new version under new IRIs that share ``era:canonicalURI`` (Germany 2026/2027), and a place
    found today names today's version, which the network of a later date does not hold
    (#403). ``day`` defaults to today. ``op`` itself when it is valid on the day, or when no
    other version is."""
    if not is_iri(op):
        return op
    day = validity.iso_day(day) if day else validity.today()
    rows = await tt.select(
        env,
        PREFIXES + f"SELECT DISTINCT ?v WHERE {{ <{op}> era:canonicalURI ?c . ?v era:canonicalURI ?c }}",
    )
    versions = sorted({r["v"] for r in rows} - {op})
    if not versions:
        return op
    periods = await validity.load(tt, env, [op, *versions])
    if periods.get(op, validity.ALWAYS).contains(day):
        return op
    return next((v for v in versions if periods.get(v, validity.ALWAYS).contains(day)), op)


async def snap_position(tt: TripleTrail, env: str, lon: float, lat: float, day: str | None = None) -> Snap:
    """The nearest operational point on the network to a map position, valid on ``day``."""
    for place in await nearest(tt, env, lon, lat, day=day):
        if not is_iri(place.iri):
            continue
        try:
            full = await details(tt, env, place.iri) or place
            return await snap_point(tt, env, place.iri, full)
        except NotSnappable:
            continue
    raise NotSnappable(f"no operational point on the routing network of {env} near {lon:.5f}, {lat:.5f}")


async def tracks_of(tt: TripleTrail, env: str, iri: str) -> list[str]:
    """``iri`` and the tracks that are part of it (a section of line or a line to avoid, #155)."""
    if not is_iri(iri):
        return []
    rows = await tt.select(
        env,
        PREFIXES + f"SELECT DISTINCT ?t WHERE {{ {{ ?t era:isPartOf <{iri}> }} UNION {{ <{iri}> era:hasPart ?t }} }}",
    )
    return [iri, *sorted(r["t"] for r in rows if r["t"] != iri)]
