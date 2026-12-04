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
from collections.abc import Iterable
from dataclasses import dataclass

from ..tripletrail import TripleTrail
from .links import Link
from .queries import BUILD_GRAPH, PGR, RR
from .tracks import TrackAssignment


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

    @property
    def node(self) -> str:
        key = "\x1f".join([self.id, self.source, self.target, self.track or ""])
        return "urn:rr:edge:" + hashlib.sha256(key.encode()).hexdigest()[:20]


def _num(v: str | float | None) -> float | None:
    return None if v is None or v == "" else float(v)


def edges_from_rows(
    rows: Iterable[dict], tracks: TrackAssignment, track_attrs: dict[str, dict[str, str | None]]
) -> list[Edge]:
    """Edges from the source edge query, with the track behind the micro element each enters;
    an element on several tracks gives one edge per track (ADR 0012)."""
    out = []
    for r in rows:
        base = dict(
            id=r["id"],
            source=r["source"],
            target=r["target"],
            cost=float(r["cost"]),
            reverse_cost=_num(r.get("reverse_cost")),
            level=r["c_level"],
        )
        element = r.get("element")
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
        if not on:
            out.append(Edge(**base))
        for t in on:
            a = track_attrs.get(t, {})
            out.append(Edge(**base, track=t, country=a.get("country"), im=a.get("im"), speed=_num(a.get("speed"))))
    return out


def edges_from_links(links: list[Link], node_of: dict[int, str]) -> list[Edge]:
    """One edge per arc of a derived link: cost 0, navigable both ways (both arcs). An arc whose
    ends are one vertex (the same point IRI published in two graphs, both on sections of line) is
    left out: the graphs already meet there."""
    return [
        Edge(id=f"{node_of[i]}#{j}", source=s, target=t, cost=0.0, reverse_cost=None, level="border", link=node_of[i])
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
    if e.speed is not None:
        parts.append(f" ; rr:speed {_n(e.speed)}")
    return "".join(parts) + " ."


def subgraph(edges: list[Edge], network: str, rule_data: str = "") -> str:
    """Turtle for the default graph of net-{env}: the edges, the network description and the
    triples the rules read from the tracks (N-Triples, valid Turtle; rule_data.py)."""
    head = f"@prefix rr: <{RR}> .\n@prefix pgr: <{PGR}> .\n@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n"
    return head + "\n".join(edge_turtle(e) for e in edges) + "\n" + network + "\n" + rule_data


async def publish(tt: TripleTrail, net_dataset: str, turtle: str, timeout: float | None = None) -> None:
    """Replace the default graph of ``net_dataset`` with ``turtle`` in one step."""
    await tt.put_graph(net_dataset, BUILD_GRAPH, turtle, timeout=timeout)
    await tt.update(net_dataset, f"MOVE <{BUILD_GRAPH}> TO DEFAULT", timeout=timeout)
