"""The routing subgraph of an environment, materialised into ``net-{env}`` (ADR 0013).

TripleTrail 0.3.4 routes with ``pgr:vehicle`` only on one default graph, while RINF is one named
graph per infrastructure manager. So the build reads RINF over the union of ``prod``/``uat`` and
writes what routing needs into the default graph of ``net-{env}``, which the planner owns:

- one ``rr:Edge`` per row of the source edge query, with the track behind each micro element
  (ADR 0012) and its country, infrastructure manager and speed;
- one ``rr:Edge`` per arc of a derived link (level ``border``);
- the ``pgr:Network`` ``rr:net-hybrid``, whose edge query reads those edges.

``publish`` writes it all into a named graph first and then moves that graph to the default
graph in one update, so routing never sees half a network. ``subgraph`` also carries what the
rules read from the tracks (rule_data.py, issue #44); the rules themselves are the named graph
``rule_data.RULES_GRAPH``, which the move leaves alone. Vehicle profiles
(engine/stopgap/profiles.py) are written into the default graph on first use, so a rebuild
drops them and the next request writes its profile again.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..tripletrail import TripleTrail
from .links import Link, coords
from .queries import BUILD_GRAPH, PGR, RR, graph_list, query
from .tracks import TrackAssignment
from .validity import ALWAYS, Period, period_of, row_entities

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Edge:
    id: str
    source: str
    target: str
    cost: float
    reverse_cost: float | None
    level: str
    track: str | None = None
    country: str | None = None
    im: str | None = None
    speed: float | None = None
    link: str | None = None
    geom: str | None = None  # WKT LINESTRING from source to target
    ops: tuple[str, ...] = ()  # operational points placed on the micro element the edge enters
    valid_from: str | None = None  # ISO date, inclusive (validity.py); None: open
    valid_until: str | None = None  # ISO date, inclusive; None: open

    @property
    def node(self) -> str:
        key = "\x1f".join([self.id, self.source, self.target, self.track or ""])
        return "urn:rr:edge:" + hashlib.sha256(key.encode()).hexdigest()[:20]


def vertex_place(v: str) -> str | None:
    """The operational point a vertex stands for: ``<op>#dep``/``<op>#arr`` on micro topology,
    the point itself on sections of line; None for a micro element's end (``#fwd``/``#bwd``)."""
    base, _, tail = v.rpartition("#")
    if tail in ("dep", "arr"):
        return base
    if tail in ("fwd", "bwd") or v.startswith("urn:rr:"):
        return None
    return v


def edge_places(source: str, target: str, ops: Sequence[str] = ()) -> list[str]:
    """The operational points an edge passes, in order: its ends' and those on its element."""
    out: list[str] = []
    for p in [vertex_place(source), *ops, vertex_place(target)]:
        if p and (not out or out[-1] != p):
            out.append(p)
    return out


def at_literal(e: Edge) -> str | None:
    """``rr:at``: the points of ``edge_places`` between spaces, so that a routing constraint can
    leave out the edges at a point with ``CONTAINS(?c_at, " <point> ")`` (via and avoid, #155)."""
    places = edge_places(e.source, e.target, e.ops)
    return " " + " ".join(places) + " " if places else None


def _num(v: str | float | None) -> float | None:
    return None if v is None or v == "" else float(v)


async def geometries(
    tt: TripleTrail, env: str, micro_graphs: list[str], timeout: float | None = None
) -> dict[str, str]:
    """WKT of the linear elements of the micro graphs and of every section of line that has one."""
    out: dict[str, str] = {}
    names = ["section-geometries"] + (["element-geometries"] if micro_graphs else [])
    for name in names:
        rows = await tt.select(env, query(name, micro_graphs=graph_list(micro_graphs)), timeout=timeout)
        out.update((r["x"], r["wkt"]) for r in rows if r.get("wkt"))
    return out


async def op_elements(
    tt: TripleTrail, env: str, micro_graphs: list[str], timeout: float | None = None
) -> dict[str, list[str]]:
    """The operational points placed on each linear element of the micro graphs."""
    if not micro_graphs:
        return {}
    rows = await tt.select(env, query("op-elements", micro_graphs=graph_list(micro_graphs)), timeout=timeout)
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(r["e"], set()).add(r["op"])
    return {e: sorted(ops) for e, ops in out.items()}


def linestring(points: list[tuple[float, float]]) -> str | None:
    return "LINESTRING(" + ", ".join(f"{x} {y}" for x, y in points) + ")" if len(points) >= 2 else None


def _geometry(r: dict, geoms: Mapping[str, str], op_coords: Mapping[str, tuple[float, float]]) -> str | None:
    """The edge's line from source to target: the element it enters (reversed when it is entered
    backwards), or the section of line it runs along, else a straight line between the section's
    points. Connectors and reversals have none."""
    if r["c_level"] == "micro" and r.get("element") and "#reverse#" not in r["id"]:
        pts = coords(geoms[r["element"]]) if r["element"] in geoms else []
        return linestring(pts[::-1] if r["target"].endswith("#bwd") else pts)
    if r["c_level"] == "sol":
        if r.get("part") in geoms:
            return linestring(coords(geoms[r["part"]]))
        if r["source"] in op_coords and r["target"] in op_coords:
            return linestring([op_coords[r["source"]], op_coords[r["target"]]])
    return None


def edges_from_rows(
    rows: Iterable[dict],
    tracks: TrackAssignment,
    track_attrs: dict[str, dict[str, str | None]],
    geoms: Mapping[str, str] | None = None,
    op_coords: Mapping[str, tuple[float, float]] | None = None,
    periods: Mapping[str, Period] | None = None,
    day: str | None = None,
    element_ops: Mapping[str, list[str]] | None = None,
) -> list[Edge]:
    """Edges from the source edge query, with the track behind the micro element each enters;
    an element on several tracks gives one edge per track (ADR 0012). ``geoms`` holds the WKT of
    elements and sections of line, ``op_coords`` the position of operational points and
    ``element_ops`` the operational points placed on each element.

    ``periods`` holds the validity of RINF entities (validity.py): an edge is valid while every
    entity it names is, and carries that period; an element gives one edge per track version that
    overlaps it (Germany publishes two versions of a track on the same element). With ``day``,
    only edges valid on that day are kept."""
    periods = periods or {}
    out = []
    for r in rows:
        period = period_of(row_entities(r), periods)
        if period.empty or (day and not period.contains(day)):
            continue
        base = dict(
            id=r["id"],
            source=r["source"],
            target=r["target"],
            cost=float(r["cost"]),
            reverse_cost=_num(r.get("reverse_cost")),
            level=r["c_level"],
            geom=_geometry(r, geoms or {}, op_coords or {}),
            valid_from=period.start,
            valid_until=period.end,
        )
        element = r.get("element")
        if element and r["c_level"] == "micro" and "#reverse#" not in r["id"]:
            base["ops"] = tuple((element_ops or {}).get(element, ()))
        if not element:
            out.append(
                Edge(
                    **base,
                    track=r.get("c_track"),
                    country=r.get("c_country"),
                    im=r.get("c_im"),
                    speed=_num(r.get("c_speed")),
                )
            )
            continue
        on = sorted(tracks.tracks.get(element, ())) or ([tracks.derived[element]] if element in tracks.derived else [])
        on = [(t, period & periods.get(t, ALWAYS)) for t in on]
        on = [(t, p) for t, p in on if not p.empty]
        if day:
            on = [(t, p) for t, p in on if p.contains(day)]
        if not on:
            out.append(Edge(**base))
        for t, p in on:
            a = track_attrs.get(t, {})
            edge = base | {"valid_from": p.start, "valid_until": p.end}
            out.append(Edge(**edge, track=t, country=a.get("country"), im=a.get("im"), speed=_num(a.get("speed"))))
    return out


def edges_from_links(
    links: list[Link], node_of: dict[int, str], periods: Mapping[int, Period] | None = None
) -> list[Edge]:
    """One edge per arc of a derived link: cost 0, navigable both ways (both arcs). An arc whose
    ends are one vertex (the same point IRI published in two graphs, both on sections of line) is
    left out: the graphs already meet there. ``periods`` gives a link's validity (by index)."""
    periods = periods or {}
    return [
        Edge(
            id=f"{node_of[i]}#{j}",
            source=s,
            target=t,
            cost=0.0,
            reverse_cost=None,
            level="border",
            link=node_of[i],
            valid_from=periods.get(i, ALWAYS).start,
            valid_until=periods.get(i, ALWAYS).end,
        )
        for i, link in enumerate(links)
        for j, (s, t) in enumerate(link.arcs)
        if s != t
    ]


def _lit(v: str) -> str:
    return json.dumps(v)


def _n(x: float) -> str:
    return str(int(x)) if x.is_integer() else repr(x)


def edge_turtle(e: Edge) -> str:
    parts = [
        f"<{e.node}> a rr:Edge ; rr:edgeId {_lit(e.id)} ; rr:source {_lit(e.source)} ;",
        f"    rr:target {_lit(e.target)} ; rr:cost {_n(e.cost)} ; rr:level {_lit(e.level)}",
    ]
    if e.reverse_cost is not None:
        parts.append(f" ; rr:reverseCost {_n(e.reverse_cost)}")
    for p, v in (("track", e.track), ("country", e.country), ("im", e.im), ("link", e.link)):
        if v:
            parts.append(f" ; rr:{p} <{v}>")
    for op in e.ops:
        parts.append(f" ; rr:op <{op}>")
    if at := at_literal(e):
        parts.append(f" ; rr:at {_lit(at)}")
    if e.speed is not None:
        parts.append(f" ; rr:speed {_n(e.speed)}")
    if e.valid_from:
        parts.append(f' ; rr:validFrom "{e.valid_from}"^^xsd:date')
    if e.valid_until:
        parts.append(f' ; rr:validUntil "{e.valid_until}"^^xsd:date')
    if e.geom:
        parts.append(f" ; rr:geom {_lit(e.geom)}^^<http://www.opengis.net/ont/geosparql#wktLiteral>")
    return "".join(parts) + " ."


def subgraph(edges: list[Edge], network: str, rule_data: str = "") -> str:
    """Turtle for the default graph of net-{env}: the edges, the network description and the
    triples the rules read from the tracks (N-Triples, valid Turtle; rule_data.py)."""
    head = f"@prefix rr: <{RR}> .\n@prefix pgr: <{PGR}> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n"
    return head + "\n".join(edge_turtle(e) for e in edges) + "\n" + network + "\n" + rule_data


async def publish(
    tt: TripleTrail,
    net_dataset: str,
    turtle: str,
    timeout: float | None = None,
    fill: Callable[[Callable[[str], Awaitable[None]]], Awaitable[None]] | None = None,
) -> None:
    """Replace the default graph of ``net_dataset`` with ``turtle`` in one step. ``fill`` is
    given a function that adds N-Triples to the same graph before the step (the rule data,
    streamed so the build never holds it whole, #136)."""
    await tt.put_graph(net_dataset, BUILD_GRAPH, turtle, timeout=timeout)
    if fill is not None:

        async def add(ntriples: str) -> None:
            await tt.post_graph(net_dataset, BUILD_GRAPH, ntriples, "application/n-triples", timeout=timeout)

        await fill(add)
    t0 = time.monotonic()
    # One step, so routes never see half a network; on PROD it moves ~7M triples and takes
    # minutes, hence the long timeout TripleTrail is asked for (#340)
    await tt.update(net_dataset, f"MOVE <{BUILD_GRAPH}> TO DEFAULT", timeout=timeout)
    log.info("%s: build graph moved to the default graph in %.1f s", net_dataset, time.monotonic() - t0)
