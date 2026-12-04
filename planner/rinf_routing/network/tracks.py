"""The track behind each micro element (ADR 0012), put on the edges into that element.

1. The tracks whose net reference lists the element (one row each when there are several).
2. An element without a track whose navigable neighbours all sit on one track takes that track,
   marked derived (rr:trackDerived true), so the explanation can say so.
3. Otherwise the element has no track: its edges carry no focus node, and track rules return
   Unknown for it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..tripletrail import TripleTrail
from .queries import graph_list, query


@dataclass
class TrackAssignment:
    tracks: dict[str, set[str]] = field(default_factory=dict)  # element -> tracks
    derived: dict[str, str] = field(default_factory=dict)  # element -> track taken from neighbours
    missing: set[str] = field(default_factory=set)

    def stats(self) -> dict[str, int]:
        return {
            "elements": len(self.tracks) + len(self.derived) + len(self.missing),
            "one_track": sum(1 for t in self.tracks.values() if len(t) == 1),
            "several_tracks": sum(1 for t in self.tracks.values() if len(t) > 1),
            "derived": len(self.derived),
            "missing": len(self.missing),
        }


def assign(element_tracks: list[tuple[str, str | None]], neighbours: list[tuple[str, str]]) -> TrackAssignment:
    tracks: dict[str, set[str]] = defaultdict(set)
    elements: set[str] = set()
    for e, t in element_tracks:
        elements.add(e)
        if t:
            tracks[e].add(t)
    near: dict[str, set[str]] = defaultdict(set)
    for e, n in neighbours:
        near[e].add(n)
    out = TrackAssignment(tracks=dict(tracks))
    for e in sorted(elements - tracks.keys()):
        around = set().union(*(tracks.get(n, set()) for n in near.get(e, ())))
        if len(around) == 1:
            out.derived[e] = next(iter(around))
        else:
            out.missing.add(e)
    return out


async def load(tt: TripleTrail, dataset: str, micro_graphs: list[str], timeout: float | None = None) -> TrackAssignment:
    g = graph_list(micro_graphs)
    rows = await tt.select(dataset, query("track-behind-element", micro_graphs=g), timeout=timeout)
    near = await tt.select(dataset, query("neighbours", micro_graphs=g), timeout=timeout)
    return assign([(r["e"], r.get("track")) for r in rows], [(r["e"], r["n"]) for r in near])


def turtle(a: TrackAssignment) -> str:
    lines = ["@prefix rr: <http://w3id.org/rinf-routing/ns#> .", ""]
    for e, ts in sorted(a.tracks.items()):
        lines.append(f"<{e}> rr:track " + ", ".join(f"<{t}>" for t in sorted(ts)) + " .")
    for e, t in sorted(a.derived.items()):
        lines.append(f"<{e}> rr:track <{t}> ; rr:trackDerived true .")
    for e in sorted(a.missing):
        lines.append(f"<{e}> rr:trackMissing true .")
    return "\n".join(lines) + "\n"


async def attributes(
    tt: TripleTrail, dataset: str, micro_graphs: list[str], timeout: float | None = None
) -> dict[str, dict[str, str | None]]:
    """Country, infrastructure manager and maximum speed of every track in the micro graphs."""
    if not micro_graphs:
        return {}
    rows = await tt.select(dataset, query("track-attributes", micro_graphs=graph_list(micro_graphs)), timeout=timeout)
    return {r["track"]: {k: r.get(k) for k in ("country", "im", "speed")} for r in rows}
