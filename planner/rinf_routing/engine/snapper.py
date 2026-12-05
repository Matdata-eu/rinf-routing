"""Snapper on the routing network (ADR 0006): operational points and map positions to the
vertices of ``rr:net-hybrid`` (network/places.py). TripleTrail target: search plus
pgr_findCloseEdges, for points along an edge (later)."""

from __future__ import annotations

from ..models import PlaceRef
from ..network import places
from ..tripletrail import TripleTrail
from . import Snapped


class NetworkSnapper:
    def __init__(self, tt: TripleTrail) -> None:
        self._tt = tt

    async def snap(self, env: str, ref: PlaceRef, day: str | None = None) -> Snapped:
        """Raises places.NotSnappable when the place is not on the network. A map position snaps
        to a point valid on ``day`` (default today, issue #93); an operational point to its
        version valid on ``day`` (#403)."""
        if ref.iri:
            s = await places.snap_point(self._tt, env, await places.version_on(self._tt, env, ref.iri, day))
        elif ref.lon is not None and ref.lat is not None:
            s = await places.snap_position(self._tt, env, ref.lon, ref.lat, day)
        else:
            raise places.NotSnappable("a place needs an IRI or a position")
        return Snapped(
            ref=ref,
            vertices=list(dict.fromkeys(s.depart + s.arrive)),
            label=s.place.label,
            depart=s.depart,
            arrive=s.arrive,
            network_level=s.network_level,
            place_iri=s.place.iri,
        )

    async def tracks_of(self, env: str, iri: str) -> list[str]:
        return await places.tracks_of(self._tt, env, iri)
