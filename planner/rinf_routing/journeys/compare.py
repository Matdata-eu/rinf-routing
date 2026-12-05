"""Vehicle alternatives matrix (issue #160): one journey, up to five trains side by side.

Each train gets the tiered search of ``search.py`` and keeps its best plan. Shared work runs
once: the places are snapped once, and tier 5, which has no rule filter, is routed once for
all trains (its routes are still reported per train). Via and avoided places apply to every train,
as in ``/api/journeys``. The answer lists, per train, the best
plan's level, and the rules whose result differs between the trains on their best plans.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Sequence

from ..engine import Reporter, Router, Snapper
from ..models import CompareRequest, CompareResponse, CompareRule, CompareTrain, Plan, RuleResult, Train
from .search import DEFAULT_K, _below, _ms, _plans, _snap

# worst first: the result a rule shows for a plan is the worst over its segments
_WORST = [RuleResult.FAIL, RuleResult.UNKNOWN, RuleResult.NOT_CHECKED, RuleResult.NOT_APPLICABLE, RuleResult.PASS]


def rule_results(plan: Plan | None) -> dict[str, tuple[str, RuleResult]]:
    """Per rule key, the rule IRI and its worst result over the plan's segments. Segments hold
    only findings that are not a pass, so a rule that is absent passed."""
    out: dict[str, tuple[str, RuleResult]] = {}
    if plan is None:
        return out
    for leg in plan.legs:
        for seg in leg.segments:
            for f in seg.findings:
                had = out.get(f.key)
                if had is None or _WORST.index(f.result) < _WORST.index(had[1]):
                    out[f.key] = (f.rule, f.result)
    return out


def differing(trains: Sequence[Train], best: Sequence[Plan | None]) -> list[CompareRule]:
    """The rules whose result differs between the trains that have a plan, in order of first
    appearance. A train without a plan has no column in a row."""
    per = {t.id: rule_results(p) for t, p in zip(trains, best, strict=True) if p is not None}
    order: dict[str, str] = {}
    for results in per.values():
        for key, (iri, _) in results.items():
            order.setdefault(key, iri)
    rows = []
    for key, iri in order.items():
        results = {tid: res.get(key, (iri, RuleResult.PASS))[1] for tid, res in per.items()}
        if len(set(results.values())) > 1:
            rows.append(CompareRule(rule=iri, key=key, results=results))
    return rows


async def compare(
    req: CompareRequest, snapper: Snapper, router: Router, reporter: Reporter, k: int = DEFAULT_K
) -> CompareResponse:
    """Raises places.NotSnappable when a place is not on the routing network."""
    timings: dict[str, float] = {}
    t0 = time.perf_counter()
    snapped, avoid = await _snap(req, snapper)
    timings["snap"] = _ms(t0)
    origin, destination, via = snapped[0], snapped[1], snapped[2:]

    t1 = time.perf_counter()
    shared = {5: await router.routes(req.env, origin, destination, via, req.trains[0], 5, k, req.date, avoid)}
    timings["tier_5"] = _ms(t1)

    per_train: list[dict[str, float]] = [{} for _ in req.trains]
    t1 = time.perf_counter()
    found = await asyncio.gather(
        *(_plans(req, t, snapped, avoid, router, reporter, k, per_train[i], shared) for i, t in enumerate(req.trains))
    )
    timings["trains"] = _ms(t1)
    for t, tm in zip(req.trains, per_train, strict=True):
        timings |= {f"{t.id}.{name}": ms for name, ms in tm.items()}

    best = [plans[0] if plans else None for plans in found]
    columns = [
        CompareTrain(
            train=t.id,
            level=p.level if p is not None else None,
            plan=p,
            diagnosis_available=_below(plans, req.options),
        )
        for t, p, plans in zip(req.trains, best, found, strict=True)
    ]
    timings["total"] = _ms(t0)
    return CompareResponse(
        request_id=str(uuid.uuid4()),
        trains=columns,
        rules=differing(req.trains, best),
        timings_ms=timings,
    )
