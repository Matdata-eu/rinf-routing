"""Tiered search: ranked plans for a journey request (ADR 0014, issue #25).

- The five search tiers (ADR 0004) run concurrently, each a Router call for ``k`` routes. Tier 5
  has no rule filter: its first route is the shortest route, always shown as reference.
- Candidates with the same **signature**, the operational points they pass in order, differ only
  inside stations: the stricter tier's is kept (the shorter within a tier). A looser tier's route
  is often a little shorter through a station track the train cannot use (#276).
- Every distinct candidate is reported (journeys/report.py), then ranked by level, handovers,
  length and tier. Up to ``max_plans`` are returned, the reference always among them.

Via points split the route into legs; avoided places and tracks are left out of every tier's
network (#155). With either, the best route without them is found too, and a plan that is worse
than it says so (``Plan.constraint_cost``).

Only the main train (``trains[0]``) is routed: staged journeys with the alternative trains, and
so handovers, come in release 0.3.0.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

import httpx

from ..config import get_settings
from ..engine import (
    Avoid,
    Diagnoser,
    HandoverPlace,
    Reporter,
    Route,
    Router,
    Snapped,
    Snapper,
    StagedSearch,
    StagedSequence,
)
from ..models import (
    ConstraintCost,
    Diagnosis,
    DiagnosisKind,
    Handover,
    JourneyOptions,
    JourneyRequest,
    JourneyResponse,
    Leg,
    Level,
    Place,
    PlaceRef,
    Plan,
    Stop,
    Train,
)
from ..network import facilities, places, validity
from ..network.tiers import TIERS
from ..tripletrail import TripleTrail, TripleTrailError
from . import differs, report

log = logging.getLogger(__name__)

DEFAULT_K = 3
_ORDER = list(Level)

# (env, origin, destination, the tier-5 route's GeoJSON line, request) → the handover places
HandoverPlaces = Callable[[str, Snapped, Snapped, dict | None, JourneyRequest], Awaitable[list[HandoverPlace]]]


@dataclass
class Staging:
    """What a staged journey needs (ADR 0015): the layered search and where handovers may happen."""

    search: StagedSearch
    places: HandoverPlaces


@dataclass
class Changes:
    """What a dated search needs to list what differs from today (#294)."""

    tt: TripleTrail


@dataclass
class Candidate:
    route: Route
    signature: tuple[str, ...]
    tier: int
    is_shortest: bool = False


def signature(route: Route) -> tuple[str, ...]:
    """The operational points a route passes, in order; a run of edges inside one point counts once."""
    out: list[str] = []
    edges = route.edges
    for i, e in enumerate(edges):
        places = e.places
        if len(places) > 1:  # several points on one element: the one the route comes from first,
            ahead = next((x.places for x in edges[i + 1 :] if x.places), [])  # the one it goes to last
            places = sorted(places, key=lambda p: 0 if out and p == out[-1] else 2 if p in ahead else 1)
        for p in places:
            if not out or out[-1] != p:
                out.append(p)
    return tuple(out)


def stops(route: Route) -> list[Stop]:
    """The points of ``signature`` with the km where the route passes each, and the elements run
    over since the previous one (their sections of line are filled in later, #385). On an edge with
    several points the last is at its end (a section of line), the others at its start."""
    out: list[Stop] = []
    run: list[str] = []

    def close(p: str, km: float) -> None:
        nonlocal run
        if not out or out[-1].place != p:
            stop = Stop(place=p, km=round(km, 3))
            stop._elements = list(dict.fromkeys(run))
            out.append(stop)
            run = []

    edges = route.edges
    for i, e in enumerate(edges):
        places = e.places
        if len(places) > 1:  # the same order as signature()
            ahead = next((x.places for x in edges[i + 1 :] if x.places), [])
            places = sorted(places, key=lambda p: 0 if out and p == out[-1].place else 2 if p in ahead else 1)
        at_end = places[-1:] if len(places) > 1 else []
        for p in places[: len(places) - len(at_end)]:
            close(p, e.from_km)
        run.append(e.element)
        for p in at_end:
            close(p, e.to_km)
    return out


def distinct(found: dict[int, list[Route]]) -> list[Candidate]:
    """One candidate per signature: the stricter tier's route, then the shorter. The first route of
    tier 5 is the shortest route; the candidate standing for its signature is marked.

    Not the shorter first: on Oslo S to Bergen, tier 5 runs through non-electrified station tracks
    (Evanger, Vaksdal, Hønefoss, ...) a few metres shorter than the electrified through tracks of
    tier 2, with the same points passed, and the electric train got level E (#276)."""
    best: dict[tuple[str, ...], Candidate] = {}
    for tier in sorted(found):
        for route in found[tier]:
            c = Candidate(route, signature(route), tier)
            kept = best.get(c.signature)
            if kept is None or (tier == kept.tier and route.length_km < kept.route.length_km - 1e-9):
                best[c.signature] = c
    shortest = found.get(5) or []
    if shortest:
        best[signature(shortest[0])].is_shortest = True
    return list(best.values())


def accepted_level(options: JourneyOptions) -> Level:
    """The worst level the options accept (docs/api.md): A, or B, C, D when admitted."""
    out = Level.A
    for flag, lvl in (
        (options.accept_missing_data, Level.B),
        (options.accept_operational, Level.C),
        (options.accept_exceptional_transport, Level.D),
    ):
        if flag:
            out = lvl
    return out


def place_segments(leg: Leg, route: Route) -> None:
    """Name each segment's first and last operational point (with the names the router read), and
    the leg's points in order. A
    segment that starts or ends inside a micro element takes the last point before it and the
    first point after it."""
    edges = route.edges
    seen: list[list[str]] = []  # places of the edges of each segment
    i = 0
    for n, seg in enumerate(leg.segments):
        last = n == len(leg.segments) - 1
        here: list[str] = []
        while i < len(edges) and (last or edges[i].to_km <= seg.to_km + 1e-6):
            here.extend(edges[i].places)
            i += 1
        seen.append(here)
    before: str | None = None
    for n, seg in enumerate(leg.segments):
        seg.from_place = seen[n][0] if seen[n] else before
        after = next((p for later in seen[n:] for p in later), None)
        seg.to_place = seen[n][-1] if seen[n] else after
        before = seg.to_place or before
        seg.from_place_label = route.labels.get(seg.from_place or "")
        seg.to_place_label = route.labels.get(seg.to_place or "")
        seg.infrastructure_manager_label = route.labels.get(seg.infrastructure_manager or "")
        seg.from_place_uopid = route.uopids.get(seg.from_place or "")
        seg.to_place_uopid = route.uopids.get(seg.to_place or "")
    leg.places = list(signature(route))
    leg.stops = stops(route)
    leg.place_uopids = [route.uopids.get(p) for p in leg.places]


def _plan_id(keys: Sequence[str]) -> str:
    return "p-" + hashlib.sha256("\x1f".join(keys).encode()).hexdigest()[:12]


def _plan(c: Candidate, findings, train_id: str) -> Plan:
    lg = report.leg(c.route, findings, train_id)
    place_segments(lg, c.route)
    return report.plan(
        _plan_id(c.signature or [e.edge_id for e in c.route.edges]), [lg], c.tier, is_shortest=c.is_shortest
    )


async def with_sections(env: str, plans: Sequence[Plan], reporter: Reporter) -> None:
    """Fill the segments' sections of line and national line numbers of ``plans``, in one call."""
    legs = [lg for p in plans for lg in p.legs]
    if legs:
        report.fill_sections(legs, await reporter.sections(env, report.elements(legs)))


async def report_legs(env: str, legs: Sequence[tuple[Route, Train]], reporter: Reporter) -> list[Leg]:
    """Each leg of a staged journey reported with its own train (ADR 0015, #211), side by side."""
    found = await asyncio.gather(*(reporter.report(env, route, train) for route, train in legs))
    out = []
    for (route, train), findings in zip(legs, found, strict=True):
        lg = report.leg(route, findings, train.id)
        place_segments(lg, route)
        out.append(lg)
    return out


async def staged_plan(
    env: str, legs: Sequence[tuple[Route, Train]], handovers: Sequence[Handover], tier: int, reporter: Reporter
) -> Plan:
    """A staged journey as one plan: each leg reported with its train, the level the worst leg's
    (ADR 0015). ``handovers`` come from the staged search, ``after_leg`` counting from 0."""
    reported = await report_legs(env, legs, reporter)
    keys = [
        x
        for (route, train), lg in zip(legs, reported, strict=True)
        for x in (train.id, *(lg.places or [e.edge_id for e in route.edges]))
    ]
    p = report.plan(_plan_id(keys), reported, tier, handovers)
    await with_sections(env, [p], reporter)
    return p


def rank(plans: Sequence[Plan], max_plans: int) -> list[Plan]:
    """Best first by level, handovers, length and tier; the shortest route stays in."""
    ordered = sorted(plans, key=lambda p: (_ORDER.index(p.level), len(p.handovers), p.length_km, p.tier))
    out = ordered[:max_plans]
    if not any(p.is_shortest for p in out):
        ref = next((p for p in ordered if p.is_shortest), None)
        if ref is not None:
            out[-1] = ref
    for n, p in enumerate(out, 1):
        p.rank = n
    return out


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 1)


async def resolve_avoid(snapper: Snapper, env: str, refs: Sequence[PlaceRef], day: str | None = None) -> Avoid:
    """Avoided places: an operational point on the network by its point, anything else named by
    IRI (a section of line, a line, a track) by its tracks."""
    pts, tracks, labels = [], [], []
    for ref in refs:
        try:
            s = await snapper.snap(env, ref, day)
        except places.NotSnappable:
            if not ref.iri:
                raise
            tracks += await snapper.tracks_of(env, ref.iri)
            labels.append(ref.iri)
            continue
        pts.append(s.place_iri or s.ref.iri or "")
        labels.append(s.label)
    return Avoid(tuple(p for p in pts if p), tuple(dict.fromkeys(tracks)), tuple(labels))


def _worse(p: Plan, level: Level, length_km: float) -> bool:
    return _ORDER.index(p.level) > _ORDER.index(level) or (p.level is level and p.length_km > length_km + 0.05)


async def _free_best(req, origin, destination, train, router: Router, reporter: Reporter, k: int):
    """The best route without via and avoid: the first route of the strictest tier with one,
    reported for its level."""
    found = await asyncio.gather(
        *(router.routes(req.env, origin, destination, [], train, t, 1, req.date) for t in TIERS)
    )
    for t, routes in zip(TIERS, found, strict=True):
        if routes:
            r = routes[0]
            lg = report.leg(r, await reporter.report(req.env, r, train), train.id)
            return lg.level, r.length_km
    return None


async def _snap(req: JourneyRequest, snapper: Snapper) -> tuple[list[Snapped], Avoid]:
    """Origin, destination, then the via points; and the avoided places."""
    snapped, avoid = await asyncio.gather(
        asyncio.gather(*(snapper.snap(req.env, ref, req.date) for ref in [req.origin, req.destination, *req.via])),
        resolve_avoid(snapper, req.env, req.avoid, req.date),
    )
    return list(snapped), avoid


async def _plans(
    req: JourneyRequest,
    train: Train,
    snapped: Sequence[Snapped],
    avoid: Avoid,
    router: Router,
    reporter: Reporter,
    k: int,
    timings: dict[str, float],
    shared: dict[int, list[Route]] | None = None,
    candidates_out: list[Candidate] | None = None,
) -> list[Plan]:
    """The ranked plans of one train. ``shared`` holds tiers already routed (tier 5 does not
    depend on the train); ``timings`` gets the route and report times; ``candidates_out`` gets
    the candidate routes."""
    origin, destination, via = snapped[0], snapped[1], snapped[2:]
    shared = shared or {}

    async def tier(t: int) -> list[Route]:
        if t in shared:
            return shared[t]
        t1 = time.perf_counter()
        routes = await router.routes(req.env, origin, destination, via, train, t, k, req.date, avoid)
        timings[f"tier_{t}"] = _ms(t1)
        return routes

    async def free():
        t1 = time.perf_counter()
        out = await _free_best(req, origin, destination, train, router, reporter, k)
        timings["without_via_avoid"] = _ms(t1)
        return out

    t1 = time.perf_counter()
    constrained = bool(via) or bool(avoid)
    tiers_found, free_best = await asyncio.gather(
        asyncio.gather(*(tier(t) for t in TIERS)), free() if constrained else asyncio.sleep(0)
    )
    found = dict(zip(TIERS, tiers_found, strict=True))
    timings["route"] = _ms(t1)
    candidates = distinct(found)
    if candidates_out is not None:
        candidates_out.extend(candidates)

    t1 = time.perf_counter()
    many = getattr(reporter, "report_many", None)  # one read of the tracks the candidates share (#275)
    if many is not None:
        reports = await many(req.env, [c.route for c in candidates], train)
    else:
        reports = await asyncio.gather(*(reporter.report(req.env, c.route, train) for c in candidates))
    timings["report"] = _ms(t1)

    plans = rank([_plan(c, f, train.id) for c, f in zip(candidates, reports, strict=True)], req.options.max_plans)
    await with_sections(req.env, plans, reporter)
    if free_best:
        level, length = free_best
        named = ", ".join([s.label for s in via] + [f"avoiding {x}" for x in avoid.labels])
        for p in plans:
            if _worse(p, level, length):
                p.constraint_cost = ConstraintCost(
                    level=level,
                    length_km=length,
                    message=f"Without the via and avoid places ({named}) the best route is level {level} "
                    f"and {length:g} km; this plan is level {p.level} and {p.length_km:g} km.",
                )
    return plans


def _below(plans: Sequence[Plan], options: JourneyOptions) -> bool:
    """No plan reaches the level the options accept."""
    accepted = _ORDER.index(accepted_level(options))
    return not any(_ORDER.index(p.level) <= accepted for p in plans)


def staging_wanted(req: JourneyRequest) -> bool:
    """A staged search runs with two trains or more, a handover allowed, and no via points
    (ADR 0015). Which kinds the trains allow is the staged search's to decide."""
    return len(req.trains) >= 2 and req.options.max_handovers > 0 and not req.via


async def _staged_plans(
    req: JourneyRequest,
    snapped: Sequence[Snapped],
    avoid: Avoid,
    router: Router,
    reporter: Reporter,
    staging: Staging,
    timings: dict[str, float],
) -> list[Plan]:
    """Plans with handovers: the staged search's sequences, each leg routed and reported with
    its own train at the accepted tier (ADR 0015, #203)."""
    origin, destination = snapped[0], snapped[1]
    tier = accepted_tier(req.options)
    t1 = time.perf_counter()
    free = await router.routes(req.env, origin, destination, [], req.trains[0], 5, 1, req.date, avoid)
    found = await staging.places(req.env, origin, destination, free[0].geometry if free else None, req)
    timings["handover_places"] = _ms(t1)
    t1 = time.perf_counter()
    seqs = await staging.search.sequences(
        req.env, origin, destination, req.trains, found, tier, req.options, req.date, avoid
    )
    timings["staged_search"] = _ms(t1)
    by_key = {s.place_iri or s.ref.iri: s for s in [origin, destination, *(h.place for h in found)]}
    trains = {t.id: t for t in req.trains}

    async def plan(seq: StagedSequence) -> Plan | None:
        keys = [k for lg in seq.legs for k in (lg.origin, lg.destination)] + [h.place for h in seq.handovers]
        if not all(k in by_key for k in keys) or not all(lg.train in trains for lg in seq.legs):
            log.warning("staged sequence left out: a place or train the search was not given")
            return None
        legs = await asyncio.gather(
            *(
                router.routes(
                    req.env, by_key[lg.origin], by_key[lg.destination], [], trains[lg.train], tier, 1, req.date, avoid
                )
                for lg in seq.legs
            )
        )
        if not all(legs):
            return None
        handovers = [
            Handover(
                place=Place(iri=h.place, label=by_key[h.place].label),
                kind=h.kind,
                after_leg=h.after_leg,
                from_train=h.from_train,
                to_train=h.to_train,
                facility=h.facility,
                cost_km=h.cost_km,
            )
            for h in seq.handovers
        ]
        pairs = [(routes[0], trains[lg.train]) for routes, lg in zip(legs, seq.legs, strict=True)]
        return await staged_plan(req.env, pairs, handovers, tier, reporter)

    t1 = time.perf_counter()
    plans = [p for p in await asyncio.gather(*(plan(s) for s in seqs)) if p is not None]
    timings["staged_legs"] = _ms(t1)
    return plans


async def _staged_soft(
    req: JourneyRequest,
    snapped: Sequence[Snapped],
    avoid: Avoid,
    router: Router,
    reporter: Reporter,
    staging: Staging,
    timings: dict[str, float],
) -> list[Plan]:
    """The staged plans, or none when TripleTrail fails or times out: the single-train plans
    still answer the request, and ``timings`` gets ``staged_failed``."""
    try:
        return await _staged_plans(req, snapped, avoid, router, reporter, staging, timings)
    except (TripleTrailError, httpx.HTTPError) as e:
        log.warning("staged plans left out: %s", e)
        timings["staged_failed"] = 1
        return []


async def _checked_plans(
    req: JourneyRequest, train: Train, main: Awaitable[list[Plan]], candidates: list[Candidate], reporter: Reporter
) -> list[Plan]:
    """A train past the cap on full searches (#260): the main train's candidate routes reported
    for it, ranked; no routing of its own, so a route only it could take is not found."""
    await main
    reports = await asyncio.gather(*(reporter.report(req.env, c.route, train) for c in candidates))
    plans = rank([_plan(c, f, train.id) for c, f in zip(candidates, reports, strict=True)], req.options.max_plans)
    await with_sections(req.env, plans, reporter)
    return plans


async def search(
    req: JourneyRequest,
    snapper: Snapper,
    router: Router,
    reporter: Reporter,
    k: int = DEFAULT_K,
    staging: Staging | None = None,
    max_full: int | None = None,
    changes: Changes | None = None,
) -> JourneyResponse:
    """Raises places.NotSnappable when a place is not on the routing network. The first
    ``max_full`` trains (RR_MAX_TRAINS_FULL_SEARCH) each get their own tiered search; the others
    are reported along the main train's candidate routes (#260). With ``staging`` and two trains
    or more, plans that hand over between them join the ranking (ADR 0015)."""
    max_full = max(1, max_full if max_full is not None else get_settings().max_trains_full_search)
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    snapped, avoid = await _snap(req, snapper)
    timings["snap"] = _ms(t0)
    full, checked = req.trains[1:max_full], req.trains[max_full:]
    others: list[dict[str, float]] = [{} for _ in full]
    candidates: list[Candidate] = []
    main = asyncio.ensure_future(
        _plans(req, req.trains[0], snapped, avoid, router, reporter, k, timings, candidates_out=candidates)
    )
    work = [
        main,
        *(_plans(req, t, snapped, avoid, router, reporter, k, tm) for t, tm in zip(full, others, strict=True)),
        *(_checked_plans(req, t, main, candidates, reporter) for t in checked),
    ]
    if staging is not None and staging_wanted(req):
        work.append(_staged_soft(req, snapped, avoid, router, reporter, staging, timings))
    today = validity.today()
    dated = changes is not None and req.date is not None and req.date != today
    today_route = (
        asyncio.ensure_future(
            router.routes(req.env, snapped[0], snapped[1], snapped[2:], req.trains[0], 5, 1, today, avoid)
        )
        if dated
        else None
    )
    try:
        found = await asyncio.gather(*work)
    except BaseException:
        if today_route is not None:
            today_route.cancel()
        raise
    plans = found[0] if len(found) == 1 else rank([p for ps in found for p in ps], req.options.max_plans)
    closed = []
    if dated and today_route is not None:
        closed = await _changes_soft(req, plans, reporter, changes, today_route, today, timings)
    for t, tm in zip(full, others, strict=True):
        if "total" not in tm and tm:
            timings[f"train_{t.id}"] = round(sum(v for key, v in tm.items() if key in ("route", "report")), 1)
    timings["total"] = _ms(t0)
    return JourneyResponse(
        request_id=str(uuid.uuid4()),
        date=req.date or validity.today(),
        plans=plans,
        diagnosis_available=_below(plans, req.options),
        timings_ms=timings,
        trains_not_searched=[t.id for t in checked],
        closed_today=closed,
    )


async def _changes_soft(req, plans, reporter, changes: Changes, today_route, today: str, timings) -> list:
    """differs.annotate; a TripleTrail failure leaves the plans without their changes."""
    t1 = time.perf_counter()
    try:
        try:
            routes = await today_route
        except (TripleTrailError, httpx.HTTPError, LookupError):  # LookupError: no network for today
            routes = []
        trains = {t.id: t for t in req.trains}
        return await differs.annotate(
            changes.tt, reporter, req.env, plans, trains, req.date, today, routes[0] if routes else None
        )
    except (TripleTrailError, httpx.HTTPError) as e:
        log.warning("changes from today left out: %s", e)
        timings["changes_failed"] = 1
        return []
    finally:
        timings["changes"] = _ms(t1)


def accepted_tier(options: JourneyOptions) -> int:
    """The search tier whose network admits exactly the levels the options accept (ADR 0004)."""
    return _ORDER.index(accepted_level(options)) + 1


# Rules whose break a handover can bridge only at a curated facility of one of these kinds
# (ADR 0015): a gauge break needs transloading or a gauge change. A traction change can happen
# at any station, so a power or signalling break needs no facility.
FACILITY_FOR = {"wheelSetGauge": ("transloading", "gauge_change")}


async def diagnose(
    req: JourneyRequest, snapper: Snapper, diagnoser: Diagnoser, tt: TripleTrail | None = None
) -> Diagnosis:
    """Where and why the network is cut for the main train, at the tier the options accept.
    Raises places.NotSnappable when a place is not on the routing network. With ``tt``, a cut a
    handover could bridge also says whether a facility is there for it (#307)."""
    t0 = time.perf_counter()
    stops: list[Snapped] = await asyncio.gather(
        *(snapper.snap(req.env, ref, req.date) for ref in [req.origin, *req.via, req.destination])
    )
    avoid = await resolve_avoid(snapper, req.env, req.avoid, req.date)
    snap = _ms(t0)
    d = await diagnoser.diagnose(req.env, stops, req.trains[0], accepted_tier(req.options), req.date, avoid)
    if tt is not None:
        await _missing_facility(tt, req, d)
    d.timings_ms = {"snap": snap, **d.timings_ms, "total": _ms(t0)}
    return d


async def _missing_facility(tt: TripleTrail, req: JourneyRequest, d: Diagnosis) -> None:
    """A staged request (alternatives, transloading allowed) cut by a gauge break: say when no
    curated facility for the handover is at the cut's places (ADR 0015, #307)."""
    kinds = FACILITY_FOR.get(d.rule or "")
    o = req.options
    if (
        d.kind is not DiagnosisKind.CUT_BY_RULE
        or not kinds
        or len(req.trains) < 2
        or not o.allow_transloading
        or o.max_handovers < 1
        or not d.frontier
    ):
        return
    listed = await facilities.listed(tt, req.env)
    at = {f["place"]["iri"] for f in listed if f.get("place") and set(f["kinds"]) & set(kinds)}
    missing = [p for p in d.frontier if p.iri not in at]
    if len(missing) == len(d.frontier):
        names = " or ".join(p.label for p in missing[:3])
        d.message = (
            f"{d.message.rstrip()} No transloading or gauge change facility is listed at {names}, "
            "so the trains cannot hand over there."
        )
