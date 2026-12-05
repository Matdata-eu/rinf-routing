"""Curated network data (#225): what RINF lacks, added from public sources into ``net-{env}``.

The Turtle files in the folder named by ``RR_CURATED_PATH`` (the image's ``/app/data/curated``,
else the checkout's ``data/curated``) hold sections of line, their running tracks and their
operational points in RINF form, each marked ``rr:curated true`` with a ``dct:source`` (``rr:source`` is an edge's source
vertex in the same graph, so the curated data does not use it). They
never go into ``prod`` or ``uat``. Each network build:

- turns each curated section of line into section-of-line edges (ADR 0009), one per running
  track, as ``sol-tracks.rq`` does for RINF, with the section's geometry;
- adds a transfer link (level ``border``, cost 0, both ways) from each curated point with
  ``rr:transferTo`` to the RINF operational points with that UOPID, so a leg can continue on
  the RINF network there;
- writes the curated triples, with the implied values the rules derive (rule_data, #126), into
  the default graph of ``net-{env}``, where the router and the rules read them, and into the
  named graph ``CURATED_GRAPH``, where they can be listed and removed.

The Reporter adds the finding ``NOT_IN_RINF`` on every curated track. A missing folder is no
curated data; a file that does not parse and a UOPID that matches nothing are warnings.
"""

from __future__ import annotations

import logging
from pathlib import Path

from rdflib import RDF, Graph, Literal, URIRef

from ..config import get_settings
from . import links, rule_data
from .facilities import normal
from .materialise import Edge
from .queries import CURATED_GRAPH  # noqa: F401 - kept here for its callers
from .rule_data import RR

log = logging.getLogger(__name__)

_REPO_CURATED = Path(__file__).resolve().parents[3] / "data" / "curated"
ERA = "http://data.europa.eu/949/"
GEO = "http://www.opengis.net/ont/geosparql#"
TRACK_KINDS = {URIRef(ERA + "Track"), URIRef(ERA + "RunningTrack")}


def curated_path() -> Path | None:
    """The configured folder when it exists, else the checkout's; None when neither does."""
    configured = Path(get_settings().curated_path)
    if configured.is_dir():
        return configured
    return _REPO_CURATED if _REPO_CURATED.is_dir() else None


def read(path: Path | None = None) -> Graph:
    """Every Turtle file of the folder, as one graph; a file that does not parse is left out."""
    g = Graph()
    path = path or curated_path()
    for f in sorted(path.glob("*.ttl")) if path else []:
        try:
            g.parse(f, format="turtle")
        except Exception as e:
            log.warning("curated: %s does not parse: %s", f, e)
    return g


def with_implied(g: Graph, rules_ttl: str) -> Graph:
    """``g`` with the implied values the rules derive (rule_data.implied_queries), as the build
    adds them for RINF tracks: "not electrified" becomes the energy rule's none value."""
    out = Graph()
    for t in g:
        out.add(t)
    for q in rule_data.implied_queries(rules_ttl):
        for t in g.query(q):
            out.add(t)
    return out


def _wkt(g: Graph, node: URIRef) -> str | None:
    for geom in g.objects(node, URIRef(GEO + "hasGeometry")):
        w = g.value(geom, URIRef(GEO + "asWKT"))
        if w is not None:
            return str(w)
    return None


def _one(g: Graph, s: URIRef, p: str) -> str | None:
    v = g.value(s, URIRef(ERA + p))
    return str(v) if v is not None else None


def edges(g: Graph) -> list[Edge]:
    """One section-of-line edge per curated running track (both ways, metres), or one for the
    section when it has none, like the RINF sections of line (sol-tracks.rq)."""
    out = []
    for sol in sorted(g.subjects(RDF.type, URIRef(ERA + "SectionOfLine"))):
        a, b, km = (g.value(sol, URIRef(ERA + p)) for p in ("opStart", "opEnd", "lengthOfSectionOfLine"))
        if a is None or b is None or km is None:
            log.warning("curated: section %s lacks opStart, opEnd or its length", sol)
            continue
        cost = float(km) * 1000
        tracks = sorted(
            {t for t in g.subjects(URIRef(ERA + "isPartOf"), sol)} | set(g.objects(sol, URIRef(ERA + "hasPart")))
        )
        tracks = [t for t in tracks if set(g.objects(t, RDF.type)) & TRACK_KINDS]
        for t in tracks or [None]:
            on = t if t is not None else sol
            out.append(
                Edge(
                    id=str(on),
                    source=str(a),
                    target=str(b),
                    cost=cost,
                    reverse_cost=cost,
                    level="sol",
                    track=str(t) if t is not None else None,
                    country=_one(g, on, "inCountry") or _one(g, sol, "inCountry"),
                    im=_one(g, on, "infrastructureManager") or _one(g, sol, "infrastructureManager"),
                    speed=float(s) if (s := _one(g, on, "maximumPermittedSpeed")) else None,
                    geom=_wkt(g, sol),
                )
            )
    return out


def transfer_node(op: str) -> str:
    return f"urn:rr:curated-transfer:{op}"


def transfers(g: Graph, ops: list[links.Op]) -> tuple[list[Edge], list[str]]:
    """The transfer links from each curated point to the RINF points with its ``rr:transferTo``
    UOPID (every version and graph), both ways at cost 0, and the UOPIDs that matched nothing."""
    by_uopid: dict[str, list[links.Op]] = {}
    for o in ops:
        by_uopid.setdefault(normal(o.uopid), []).append(o)
    out: list[Edge] = []
    unmatched: list[str] = []
    for op, code in sorted(g.subject_objects(RR.transferTo)):
        hits = by_uopid.get(normal(str(code)), [])
        if not hits:
            unmatched.append(str(code))
            log.warning("curated: rr:transferTo %s of %s matches no operational point", code, op)
            continue
        node = transfer_node(str(op))
        arcs = [arc for o in hits for arc in ((str(op), o.in_vertex), (o.out_vertex, str(op)))]
        out += [
            Edge(id=f"{node}#{j}", source=s, target=t, cost=0.0, reverse_cost=None, level="border", link=node)
            for j, (s, t) in enumerate(arcs)
        ]
    return out, sorted(set(unmatched))


def summary(g: Graph, edges_: list[Edge], transfer_edges: list[Edge], unmatched: list[str]) -> dict:
    """The numbers for the build report."""
    curated = set(g.subjects(RR.curated, Literal(True)))
    return {
        "elements": len(curated),
        "sections": len(set(g.subjects(RDF.type, URIRef(ERA + "SectionOfLine")))),
        "edges": len(edges_),
        "transfers": len({e.link for e in transfer_edges}),
        "unmatched": unmatched,
    }
