"""Staged journeys (issue #202, ADR 0015): the StagedSearch of the engine seam until TripleTrail
searches a layered network itself (tripletrail#947, gap 9).

1. For each train (a configuration), one ``pgr_dijkstraCostMatrix`` call under the train's
   vehicle profile and the tier's rule graph gives the length between every pair of origin,
   destination and handover places (spike #201: about 3 ms warm on PROD for 40 places).
2. A layered graph in memory: nodes are (place, train); edges within a layer come from that
   train's matrix; handover edges join (p, a) to (p, b) where p allows the kind of a → b, at a
   fixed cost in km-equivalent (``RR_COST_*``).
3. A label-setting Dijkstra over (place, train, handovers used), at most ``max_handovers``, keeps
   the best sequence for each handover count and each set of handover places, up to
   ``max_plans``.

A matrix entry is already a shortest path, so a sequence alternates one matrix hop and one
handover: origin → p1 (train a), handover at p1, p1 → p2 (train b), … → destination.
"""

from __future__ import annotations

import asyncio
import heapq
import itertools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ...config import Settings
from ...models import GroupKind, HandoverKind, JourneyOptions, Train
from ...network import build, tiers, validity
from ...network.queries import PGR, net_dataset
from ...tripletrail import TripleTrail
from .. import Avoid, HandoverPlace, Snapped, StagedHandover, StagedLeg, StagedSequence
from ..tt_router import DateOutOfRange, TripleTrailRouter, avoid_constraint

TIMEOUT_S = 60.0

Matrix = Mapping[tuple[str, str], float]  # (from place, to place) → km


def classify(a: Train, b: Train) -> HandoverKind | None:
    """The kind of handover from train ``a`` to train ``b`` (ADR 0015): the same load behind other
    traction is a traction change; another load is transloading; trains without load (passenger
    trains) change. None when the two trains are the same."""

    def groups(t: Train, kind: GroupKind) -> list[tuple[str, int]]:
        return [(g.vehicle, g.count) for g in t.groups if g.kind is kind]

    load_a, load_b = groups(a, GroupKind.LOAD), groups(b, GroupKind.LOAD)
    if not load_a and not load_b:
        return HandoverKind.CHANGE_OF_TRAINS if a.id != b.id else None
    if load_a != load_b:
        return HandoverKind.TRANSLOADING
    return HandoverKind.TRACTION_CHANGE if groups(a, GroupKind.TRACTION) != groups(b, GroupKind.TRACTION) else None


def allowed(kind: HandoverKind, options: JourneyOptions) -> bool:
    if options.max_handovers < 1:
        return False
    if kind is HandoverKind.TRACTION_CHANGE:
        return options.allow_traction_change
    if kind is HandoverKind.TRANSLOADING:
        return options.allow_transloading
    return True


def costs(settings: Settings) -> dict[HandoverKind, float]:
    return {
        HandoverKind.TRACTION_CHANGE: settings.cost_traction_change_km,
        HandoverKind.TRANSLOADING: settings.cost_transloading_km,
        HandoverKind.CHANGE_OF_TRAINS: settings.cost_change_of_trains_km,
    }


@dataclass(frozen=True)
class _Label:
    cost: float
    place: str
    train: int  # index into trains
    hops: tuple[tuple[int, str, str, float], ...]  # (train, from, to, km) per leg
    handovers: tuple[tuple[str, HandoverKind, int, int, float], ...]  # (place, kind, from, to, cost)
    arrived: bool  # came by a leg: the next step is a handover (or the destination)


def layered_search(
    matrices: Mapping[str, Matrix],
    origin: str,
    destination: str,
    trains: Sequence[Train],
    places: Mapping[str, HandoverPlace],
    options: JourneyOptions,
    handover_costs: Mapping[HandoverKind, float],
) -> list[StagedSequence]:
    """The cheapest sequences with at least one handover, one per (handover count, handover
    places), at most ``options.max_plans``. ``matrices`` maps a train id to its lengths."""
    kinds = {
        (i, j): k
        for (i, a), (j, b) in itertools.permutations(enumerate(trains), 2)
        if (k := classify(a, b)) is not None and allowed(k, options)
    }
    if not kinds:
        return []
    width = options.max_plans  # labels kept per (place, train, handovers): enough for max_plans sets
    popped: dict[tuple[str, int, int, bool], int] = {}
    found: dict[tuple[int, tuple[str, ...]], _Label] = {}
    tie = itertools.count()
    heap: list[tuple[float, int, _Label]] = []
    for i in range(len(trains)):
        heapq.heappush(heap, (0.0, next(tie), _Label(0.0, origin, i, (), (), False)))

    while heap and len(found) < options.max_plans:
        _, _, lab = heapq.heappop(heap)
        if lab.place == destination:
            if lab.handovers:
                key = (len(lab.handovers), tuple(h[0] for h in lab.handovers))
                found.setdefault(key, lab)
            continue
        state = (lab.place, lab.train, len(lab.handovers), lab.arrived)
        if popped.get(state, 0) >= width:
            continue
        popped[state] = popped.get(state, 0) + 1
        visited = {origin, *(h[2] for h in lab.hops)}
        if lab.arrived:  # hand over here to another train
            hp = places.get(lab.place)
            if hp is None or len(lab.handovers) >= options.max_handovers:
                continue
            for j in range(len(trains)):
                kind = kinds.get((lab.train, j))
                if kind is None or kind not in hp.kinds:
                    continue
                c = handover_costs[kind]
                nxt = _Label(
                    lab.cost + c,
                    lab.place,
                    j,
                    lab.hops,
                    (*lab.handovers, (lab.place, kind, lab.train, j, c)),
                    False,
                )
                heapq.heappush(heap, (nxt.cost, next(tie), nxt))
            continue
        matrix = matrices.get(trains[lab.train].id, {})
        for to in [destination, *places]:
            if to in visited or (km := matrix.get((lab.place, to))) is None:
                continue
            nxt = _Label(
                lab.cost + km,
                to,
                lab.train,
                (*lab.hops, (lab.train, lab.place, to, km)),
                lab.handovers,
                True,
            )
            heapq.heappush(heap, (nxt.cost, next(tie), nxt))

    out = []
    for lab in sorted(found.values(), key=lambda x: x.cost):
        legs = tuple(StagedLeg(trains[t].id, a, b, km) for t, a, b, km in lab.hops)
        handovers = tuple(
            StagedHandover(
                place=p,
                kind=k,
                from_train=trains[i].id,
                to_train=trains[j].id,
                cost_km=c,
                after_leg=n,
                facility=places[p].facility,
            )
            for n, (p, k, i, j, c) in enumerate(lab.handovers)
        )
        out.append(StagedSequence(legs, handovers, round(lab.cost, 3)))
    return out


def key(s: Snapped) -> str:
    return s.place_iri or s.ref.iri or s.label


def matrix_query(network: str, starts: Sequence[str], ends: Sequence[str], filt: str) -> str:
    def vids(vs: Sequence[str]) -> str:
        return ", ".join(json.dumps(v) for v in dict.fromkeys(vs))

    return f"""PREFIX pgr: <{PGR}>
SELECT ?s ?t ?c WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_dijkstraCostMatrix ; pgr:network <{network}> ; pgr:directed true ;
     pgr:start_vid {vids(starts)} ; pgr:end_vid {vids(ends)} ; {filt}
     pgr:start_vid ?s ; pgr:end_vid ?t ; pgr:agg_cost ?c . }} }}"""


def lengths(rows: Sequence[Mapping[str, str]], depart: Mapping[str, str], arrive: Mapping[str, str]) -> dict:
    """km between places from a matrix's rows (agg_cost in metres), the shortest over each
    place's departure and arrival vertices; a place to itself is left out."""
    out: dict[tuple[str, str], float] = {}
    for r in rows:
        a, b = depart.get(r["s"]), arrive.get(r["t"])
        if a is None or b is None or a == b:
            continue
        km = float(r["c"]) / 1000
        if km < out.get((a, b), float("inf")):
            out[(a, b)] = km
    return out


class StopgapStagedSearch:
    def __init__(self, tt: TripleTrail, router: TripleTrailRouter, settings: Settings | None = None) -> None:
        self._tt, self._router = tt, router
        self._costs = costs(settings or Settings())

    async def _matrix(
        self, env: str, network: str, train: Train, tier: int, nodes: Sequence[Snapped], avoid: Avoid
    ) -> dict[tuple[str, str], float]:
        vehicle = await self._router.vehicle(env, train, tier)
        rules = tiers.graph(tier)
        filt = f'pgr:vehicle <{vehicle}> ; pgr:rules <{rules}> ; pgr:focus "c_track" ; ' if vehicle and rules else ""
        if constraint := avoid_constraint(avoid):
            filt += f"pgr:constraint {json.dumps(constraint)} ; "
        depart = {v: key(n) for n in nodes for v in n.depart}
        arrive = {v: key(n) for n in nodes for v in n.arrive}
        q = matrix_query(network, list(depart), list(arrive), filt)
        rows = await self._tt.select(net_dataset(env), q, timeout=TIMEOUT_S)
        return lengths(rows, depart, arrive)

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
        if len(trains) < 2 or options.max_handovers < 1:
            return []
        day = date or validity.today()
        network = await build.network_for(self._tt, env, day)
        if network is None:
            raise DateOutOfRange(f"no network for {day} in {env}: before its first validity window")
        by_key = {key(p.place): p for p in places if key(p.place) not in (key(origin), key(destination))}
        nodes = [origin, destination, *(p.place for p in by_key.values())]
        found = await asyncio.gather(*(self._matrix(env, network, t, tier, nodes, avoid) for t in trains))
        matrices = {t.id: m for t, m in zip(trains, found, strict=True)}
        return layered_search(matrices, key(origin), key(destination), trains, by_key, options, self._costs)
