"""Curated facilities (ADR 0015, #205): matched by UOPID into ``net-{env}`` at each build.

The file named by ``RR_FACILITIES_PATH`` (the image's ``/app/data/facilities.ttl``, else the
checkout's ``data/facilities.ttl``) lists ``rr:Facility`` nodes with ``rr:uopid``. The build
finds the operational points of the environment with each UOPID and writes the facilities,
with ``rr:atOperationalPoint`` for each match (every version of the point), into the graph
``FACILITIES_GRAPH`` of ``net-{env}``. A missing file and an unmatched UOPID are warnings,
never a failed build.
"""

from __future__ import annotations

import logging
from pathlib import Path

from rdflib import RDF, Graph, Literal, URIRef

from ..config import get_settings
from ..tripletrail import TripleTrail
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
