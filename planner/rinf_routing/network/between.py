"""Route knowledge given as "between A and B" (issue #235, ADR 0016): the sections of line on the
shortest path between two operational points.

The path is the unconstrained shortest route (tier 5, no train) on the dated network, from A to
B. Each of its edges names a track or, without one, its own element; the sections of line are
those elements themselves, or the sections they are part of (``era:isPartOf``, or the
section's ``era:hasPart``, as RINF publishes either). Nothing about the driver is written or
logged: only the two points are used.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..engine import Router, Snapper
from ..models import PlaceRef, Train
from ..tripletrail import TripleTrail
from .queries import PREFIXES, is_iri

ANY_TRAIN = Train(id="between", label="any train", vehicles=[], groups=[])


def sections_query(elements: Sequence[str]) -> str:
    values = " ".join(f"<{e}>" for e in dict.fromkeys(elements) if is_iri(e))
    return (
        PREFIXES
        + f"""SELECT DISTINCT ?x ?s WHERE {{
  VALUES ?x {{ {values} }}
  {{ ?x a era:SectionOfLine . BIND(?x AS ?s) }}
  UNION {{ ?x era:isPartOf ?s . ?s a era:SectionOfLine }}
  UNION {{ ?s era:hasPart ?x ; a era:SectionOfLine }}
}}"""
    )


def in_order(elements: Sequence[str], rows: Sequence[dict]) -> list[str]:
    """The sections of ``rows`` in the order their elements come along the route, each once."""
    of: dict[str, list[str]] = {}
    for r in rows:
        of.setdefault(r["x"], []).append(r["s"])
    out: list[str] = []
    for e in elements:
        for s in sorted(of.get(e, [])):
            if s not in out:
                out.append(s)
    return out


async def sections_between(
    tt: TripleTrail, router: Router, snapper: Snapper, env: str, from_op: str, to_op: str, day: str | None = None
) -> list[str]:
    """Section of line IRIs on the shortest path from ``from_op`` to ``to_op``; empty when either
    point is not on the network or no track joins them."""
    from .places import NotSnappable

    try:
        a = await snapper.snap(env, PlaceRef(iri=from_op), day)
        b = await snapper.snap(env, PlaceRef(iri=to_op), day)
    except NotSnappable:
        return []
    routes = await router.routes(env, a, b, [], ANY_TRAIN, 5, 1, day)
    if not routes:
        return []
    elements = [x for e in routes[0].edges for x in (e.element, e.edge_id)]
    if not elements:
        return []
    rows = await tt.select(env, sections_query(elements))
    return in_order(elements, rows)
