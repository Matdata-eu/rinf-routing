"""Curated facilities (ADR 0015, #205): matched by UOPID into ``net-{env}`` at each build.

The file named by ``RR_FACILITIES_PATH`` (the image's ``/app/data/facilities.ttl``, else the
checkout's ``data/facilities.ttl``) lists ``rr:Facility`` nodes with ``rr:uopid``. The build
finds the operational points of the environment with each UOPID and writes the facilities,
with ``rr:atOperationalPoint`` for each match (every version of the point), into the graph
``FACILITIES_GRAPH`` of ``net-{env}``. A missing file and an unmatched UOPID are warnings,
never a failed build.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path

from rdflib import RDF, Graph, Literal, URIRef

from ..config import get_settings
from ..tripletrail import TripleTrail, TripleTrailError
from . import places
from .queries import net_dataset
from .rule_data import RR

log = logging.getLogger(__name__)

FACILITIES_GRAPH = "http://w3id.org/rinf-routing/graph/facilities"
_REPO_FACILITIES = Path(__file__).resolve().parents[3] / "data" / "facilities.ttl"
ERA_UOPID = "http://data.europa.eu/949/uopid"


def facilities_path() -> Path | None:
    """The configured file when it exists, else the checkout's; None when neither does."""
    configured = Path(get_settings().facilities_path)
    if configured.exists():
        return configured
    if _REPO_FACILITIES.exists():
        return _REPO_FACILITIES
    log.warning("facilities: no file at %s", configured)
    return None


def read(path: Path | None = None) -> Graph:
    """The curated facilities as a graph; empty when there is no file or it does not parse."""
    g = Graph()
    path = path or facilities_path()
    if path is None:
        return g
    try:
        g.parse(path, format="turtle")
    except Exception as e:  # a broken file is a warning, as a missing one
        log.warning("facilities: %s does not parse: %s", path, e)
        return Graph()
    return g


def uopids(g: Graph) -> dict[str, list[URIRef]]:
    """UOPID to the facilities that name it."""
    out: dict[str, list[URIRef]] = {}
    for f in g.subjects(RDF.type, RR.Facility):
        for u in g.objects(f, RR.uopid):
            out.setdefault(normal(str(u)), []).append(f)
    return out


def normal(uopid: str) -> str:
    """A UOPID as the links compare them (links.load_ops): no spaces, upper case."""
    return "".join(uopid.split()).upper()


def match_query(codes: list[str]) -> str:
    """The operational points whose UOPID, normalised like ``normal``, is one of ``codes``
    (normalised already): RINF writes some with spaces or in lower case."""
    values = ", ".join(Literal(c).n3() for c in sorted(codes))
    return (
        f"SELECT DISTINCT ?u ?op WHERE {{ GRAPH ?g {{ ?op <{ERA_UOPID}> ?raw }} "
        f'BIND(UCASE(REPLACE(STR(?raw), "\\\\s", "")) AS ?u) FILTER(?u IN ({values})) }}'
    )


async def load(tt: TripleTrail, env: str, path: Path | None = None, timeout: float | None = None) -> dict:
    """Match the curated facilities in ``env`` and write them into ``net-{env}``. Returns the
    numbers for the build report: facilities, matched and the UOPIDs that matched nothing."""
    g = read(path)
    codes = uopids(g)
    if not codes:
        await tt.put_graph(net_dataset(env), FACILITIES_GRAPH, "", timeout=timeout)
        return {"facilities": 0, "matched": 0, "unmatched": []}
    rows = await tt.select(env, match_query(list(codes)), timeout=timeout)
    at = RR.atOperationalPoint
    found: set[str] = set()
    for r in rows:
        found.add(r["u"])
        for f in codes.get(r["u"], []):
            g.add((f, at, URIRef(r["op"])))
    unmatched = sorted(set(codes) - found)
    for u in unmatched:
        log.warning("facilities: UOPID %s matches no operational point in %s", u, env)
    await tt.put_graph(net_dataset(env), FACILITIES_GRAPH, g.serialize(format="nt"), timeout=timeout)
    n = len(set(g.subjects(RDF.type, RR.Facility)))
    matched = len({f for u in found for f in codes[u]})
    return {"facilities": n, "matched": matched, "unmatched": unmatched}


_KINDS = {"Transloading": "transloading", "TractionChange": "traction_change", "GaugeChange": "gauge_change"}
CACHE_S = 60.0
_cache: dict[tuple, tuple[float, list[dict]]] = {}

LIST_QUERY = f"""PREFIX rr: <{RR}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?f (SAMPLE(?l) AS ?label) (SAMPLE(?u) AS ?uopid) (MIN(STR(?op)) AS ?place)
       (GROUP_CONCAT(DISTINCT STR(?k); separator=" ") AS ?kinds)
       (GROUP_CONCAT(DISTINCT STR(?gauge); separator=" ") AS ?gauges)
WHERE {{ GRAPH <{FACILITIES_GRAPH}> {{
  ?f a rr:Facility ; rr:kind ?k .
  OPTIONAL {{ ?f rdfs:label ?l }} OPTIONAL {{ ?f rr:uopid ?u }}
  OPTIONAL {{ ?f rr:atOperationalPoint ?op }} OPTIONAL {{ ?f rr:handlesGauge ?gauge }}
}} }} GROUP BY ?f ORDER BY ?f"""


async def listed(tt: TripleTrail, env: str, cache_s: float = CACHE_S) -> list[dict]:
    """The curated facilities of ``env`` as the last build matched them (GET /api/facilities):
    one dict per facility in the shape of models.Facility. A facility whose UOPID matched no
    operational point has no ``place``. Kept for ``cache_s`` seconds."""
    key = (id(tt), env)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < cache_s:
        return hit[1]
    try:
        rows = await tt.select(net_dataset(env), LIST_QUERY)
    except TripleTrailError as e:
        if e.status != 404:  # no net-{env} yet: no facilities
            raise
        rows = []
    out = []
    for r in rows:
        kinds = [
            _KINDS[k.rsplit("#", 1)[-1]]
            for k in sorted((r.get("kinds") or "").split())
            if k.rsplit("#", 1)[-1] in _KINDS
        ]
        if not kinds:
            continue
        out.append(
            {
                "iri": r["f"],
                "label": r.get("label") or r["f"].rsplit("/", 1)[-1],
                "uopid": r.get("uopid"),
                "place": {"iri": r["place"]} if r.get("place") else None,
                "kinds": kinds,
                "gauges": sorted((r.get("gauges") or "").split()),
                "source": "curated",
            }
        )
    # The map layer needs a position: the operational point's, as /api/places gives it.
    found = await asyncio.gather(*(places.details(tt, env, f["place"]["iri"]) for f in out if f["place"]))
    for f, p in zip([f for f in out if f["place"]], found, strict=True):
        if p is not None and p.lon is not None:
            f["place"] |= {"lon": p.lon, "lat": p.lat}
    _cache[key] = (time.monotonic(), out)
    return out
