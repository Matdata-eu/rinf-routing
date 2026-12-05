"""Reject a network build that is clearly worse than the last one (#431).

A RINF reload can lose a whole country, a graph's micro topology or the links between two
infrastructure managers. Such a build must not replace a good network. Before the build moves its
graph into the default graph of ``net-{env}``, it measures what it made:

- ``edges``: the edges it materialises (RINF, links and curated data);
- ``links``: the links between infrastructure managers;
- ``graphs``: the RINF graphs that publish operational points, and ``micro_graphs``, those whose
  micro topology passed the quality gate;
- ``sample``: the share of a fixed sample of operational point pairs (``data/build-sample.json``,
  by UOPID) that the new edges connect. It ignores direction, validity and rules, so it is a
  cheap stand-in for "routable": a pair it misses has no path at all.

and compares that with the last accepted build (its report in ``urn:rr:network:{env}``). A build
is rejected when it has more than ``max_drop_pct`` percent fewer edges or links, when a graph or
a graph's micro topology is gone, or when the sample share falls by more than
``max_share_drop`` points. A rejected build leaves the running network, the links, the tracks
and the caches as they were; its report goes to ``urn:rr:network-rejected:{env}``.
``RR_BUILD_FORCE=1`` accepts a build anyway, for a change that is meant (docs/operations.md).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from .links import Op
from .materialise import Edge, vertex_place

log = logging.getLogger(__name__)


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Thresholds:
    """When a build counts as clearly worse; RR_BUILD_* in .env.example."""

    max_drop_pct: float = field(default_factory=lambda: float(_env("RR_BUILD_MAX_DROP_PCT", "5")))
    max_share_drop: float = field(default_factory=lambda: float(_env("RR_BUILD_MAX_SHARE_DROP", "2")))
    force: bool = field(default_factory=lambda: _env("RR_BUILD_FORCE", "").strip().lower() in ("1", "true", "yes"))
    sample_path: str = field(default_factory=lambda: _env("RR_BUILD_SAMPLE_PATH", "/app/data/build-sample.json"))


def sample_pairs(path: str) -> list[tuple[str, str]]:
    """The sample's (origin, destination) UOPID pairs; none when the file is missing."""
    p = Path(path)
    if not p.is_file():
        log.warning("build sample %s not found: the build guard skips the sample check", path)
        return []
    return [(a.strip().upper(), b.strip().upper()) for a, b, *_ in json.loads(p.read_text())["pairs"]]


class _Components:
    """Union-find over vertices and operational points."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        root = self.parent.setdefault(x, x)
        while root != self.parent[root]:
            root = self.parent[root]
        while x != root:  # path compression
            self.parent[x], x = root, self.parent[x]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def connected_share(edges: Iterable[Edge], ops: Sequence[Op], pairs: Sequence[tuple[str, str]]) -> dict:
    """How many sample pairs the edges connect, ignoring direction. An operational point joins
    its vertices (``<op>#dep``, ``<op>#arr``) and the elements it stands on (``Edge.ops``)."""
    c = _Components()
    for e in edges:
        c.union(e.source, e.target)
        for v in (e.source, e.target):
            if (place := vertex_place(v)) and place != v:
                c.union(place, v)
        for op in e.ops:
            c.union(op, e.source)
    by_uopid: dict[str, list[str]] = {}
    for op in ops:
        by_uopid.setdefault(op.uopid, []).append(op.iri)

    def roots(uopid: str) -> set[str]:
        return {c.find(i) for i in by_uopid.get(uopid, ()) if i in c.parent}

    connected = sum(1 for a, b in pairs if roots(a) & roots(b))
    return {
        "pairs": len(pairs),
        "id": hashlib.sha256(json.dumps(sorted(pairs)).encode()).hexdigest()[:12],  # which sample
        "connected": connected,
        "share": round(100 * connected / len(pairs), 1) if pairs else None,
    }


def measure(
    edges: Sequence[Edge], links: int, micro_graphs: Iterable[str], ops: Sequence[Op], pairs: Sequence[tuple[str, str]]
) -> dict:
    """What the guard compares, kept in the build report as ``guard``."""
    return {
        "edges": len(edges),
        "links": links,
        "graphs": sorted({op.graph for op in ops}),
        "micro_graphs": sorted(micro_graphs),
        "sample": connected_share(edges, ops, pairs),
    }


def previous(report: dict | None) -> dict | None:
    """The measures of an accepted build's report. A report from before #431 has no ``guard``;
    its edges, links and micro graphs are read from the rest of it."""
    if not report:
        return None
    if "guard" in report and report["guard"].get("edges") is not None:
        return report["guard"]
    links = (report.get("links") or {}).get("links") or {}
    return {
        "edges": (report.get("network") or {}).get("materialised_edges"),
        "links": sum(links.values()) if links else None,
        "micro_graphs": report.get("micro_graphs"),
    }


def _drop_pct(before: float | None, after: float) -> float | None:
    if not before:
        return None
    return 100 * (before - after) / before


def compare(before: dict | None, now: dict, t: Thresholds) -> list[str]:
    """Why ``now`` is clearly worse than ``before``; empty when it is not (or nothing came
    before)."""
    if not before:
        return []
    reasons = []
    for key, what in (("edges", "edges"), ("links", "links between infrastructure managers")):
        drop = _drop_pct(before.get(key), now[key])
        if drop is not None and drop > t.max_drop_pct:
            reasons.append(f"{drop:.1f} % fewer {what} ({before[key]} → {now[key]}), more than {t.max_drop_pct:g} %")
    if before.get("graphs") is not None:
        for g in sorted(set(before["graphs"]) - set(now["graphs"])):
            reasons.append(f"graph {g} is gone")
    if before.get("micro_graphs") is not None:
        gone = set(before.get("graphs") or ()) - set(now.get("graphs") or ())
        for g in sorted(set(before["micro_graphs"]) - set(now["micro_graphs"]) - gone):
            reasons.append(f"graph {g} lost its micro topology (quality gate)")
    was = (before.get("sample") or {}).get("share")
    share = now["sample"]["share"]
    if was is not None and share is not None and before["sample"].get("id") == now["sample"]["id"]:
        if was - share > t.max_share_drop:
            reasons.append(
                f"sample pairs connected fell from {was:g} % to {share:g} %, more than {t.max_share_drop:g} points"
            )
    return reasons
