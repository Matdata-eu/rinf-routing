"""The engine seam (ADR 0006).

Each capability the planner needs is a Protocol here. An implementation either calls a
TripleTrail function (preferred) or carries a temporary planner-side implementation until
TripleTrail ships it. Endpoints depend on these Protocols only, so swapping the implementation
never changes the HTTP contract or the web app.

| Protocol        | Phase | TripleTrail target                     | Temporary implementation         |
|-----------------|-------|----------------------------------------|----------------------------------|
| Router          | 1     | rail:route with pgr:vehicle, pgr_KSP   | none needed                      |
| Reporter        | 1     | rail:compatibilityReport (#864, 0015)  | rules evaluator ported from Atlas|
| Snapper         | 1     | search + pgr_findCloseEdges            | none needed                      |
| Diagnoser       | 2     | gap 7 (no-route diagnosis)             | two rail:reachable + join        |
| StagedSearch    | 3     | gap 9 (layered search)                 | cost matrices + small search     |
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from ..models import Diagnosis, Finding, HandoverKind, JourneyOptions, NetworkLevel, PlaceRef, Train


@dataclass
class RouteEdge:
    """One edge of a route as the router returns it."""

    edge_id: str
    element: str  # focus node of the rules: a track (micro) or a section of line (sol)
    from_km: float
    to_km: float
    network_level: NetworkLevel
    country: str | None = None
    infrastructure_manager: str | None = None
    line_speed_kmh: float | None = None
    places: list[str] = field(default_factory=list)  # operational points passed on the edge, in order


@dataclass
class Route:
    edges: list[RouteEdge]
    length_km: float
    tier: int
    geometry: dict | None = None
    meta: dict = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)  # operational points and IMs: IRI to name
    uopids: dict[str, str] = field(default_factory=dict)  # operational points: IRI to era:uopid


@dataclass
class Snapped:
    """A place on the routing network: a route starts at one of ``depart`` and ends at one of
    ``arrive`` (``<op>#dep`` / ``<op>#arr`` on micro topology, the point's IRI on sections of line)."""

    ref: PlaceRef
    vertices: list[str]
    label: str
    depart: list[str] = field(default_factory=list)
    arrive: list[str] = field(default_factory=list)
    network_level: NetworkLevel | None = None
    place_iri: str | None = None


@dataclass(frozen=True)
class Avoid:
    """What routes keep away from (#155): operational points (no edge passing them) and tracks
    (no edge over them; a section of line or line given to avoid stands for its tracks)."""

    places: tuple[str, ...] = ()
    tracks: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()  # what the request named, for messages

    def __bool__(self) -> bool:
        return bool(self.places or self.tracks)


class Snapper(Protocol):
    async def snap(self, env: str, ref: PlaceRef, day: str | None = None) -> Snapped: ...

    async def tracks_of(self, env: str, iri: str) -> list[str]:
        """The tracks of a section of line or line given to avoid, itself included."""
        ...


class Router(Protocol):
    async def routes(
        self,
        env: str,
        origin: Snapped,
        destination: Snapped,
        via: Sequence[Snapped],
        train: Train,
        tier: int,
        k: int,
        date: str | None,
        avoid: Avoid = Avoid(),
    ) -> list[Route]: ...


class Reporter(Protocol):
    async def report(self, env: str, route: Route, train: Train) -> dict[str, dict[str, list[Finding]]]:
        """Every rule's finding per RouteEdge.element, per track: on a micro edge the element's
        own track; on a section-of-line edge every running track of the section, since the route
        does not pick one (ADR 0014)."""
        ...

    async def sections(self, env: str, elements: Sequence[str]) -> dict[str, tuple[list[str], list[str]]]:
        """Per element the sections of line it is part of (a section of line: itself) and their
        national line numbers (ADR 0015, for the driver cover). A station track has none."""
        ...


class Diagnoser(Protocol):
    async def diagnose(
        self,
        env: str,
        stops: Sequence[Snapped],
        train: Train,
        tier: int,
        date: str | None,
        avoid: Avoid = Avoid(),
    ) -> Diagnosis:
        """Where and why the network is cut between consecutive stops under ``tier``."""
        ...


@dataclass(frozen=True)
class HandoverPlace:
    """A place where trains may hand over (ADR 0015): its snapped vertices and the handover
    kinds it allows (``facility`` names the facility that allows them, if any)."""

    place: Snapped
    kinds: frozenset[HandoverKind]
    facility: str | None = None


@dataclass(frozen=True)
class StagedLeg:
    train: str  # Train.id
    origin: str  # place IRI, as in Snapped.place_iri (else the reference's IRI)
    destination: str
    km: float


@dataclass(frozen=True)
class StagedHandover:
    place: str
    kind: HandoverKind
    from_train: str
    to_train: str
    cost_km: float
    after_leg: int
    facility: str | None = None


@dataclass(frozen=True)
class StagedSequence:
    """One sequence of trains from origin to destination: its legs, the handovers between them,
    and its cost in km-equivalent (the legs' length plus the handovers' fixed costs)."""

    legs: tuple[StagedLeg, ...]
    handovers: tuple[StagedHandover, ...]
    cost_km: float


class StagedSearch(Protocol):
    async def sequences(
        self,
        env: str,
        origin: Snapped,
        destination: Snapped,
        trains: Sequence[Train],
        places: Sequence[HandoverPlace],
        tier: int,
        options: JourneyOptions,
        date: str | None,
        avoid: Avoid = Avoid(),
    ) -> list[StagedSequence]:
        """The best sequences of trains with at least one handover, cheapest first: the best for
        each handover count and each set of handover places, at most ``options.max_plans``. Each
        leg is routed under its train's rules at ``tier``; the Router then fetches each leg."""
        ...
