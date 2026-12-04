"""Outcome levels from rule results (ADR 0004).

The single place that turns findings into a level. Never assign a level anywhere else: the
level of a segment, a leg, a plan and a section of line is always computed here.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from .models import Level, RuleCategory, RuleResult

_ORDER = [Level.A, Level.B, Level.C, Level.D, Level.E]


class _Classified(Protocol):
    result: RuleResult
    category: RuleCategory
    derogable: bool


def level_of(findings: Iterable[_Classified]) -> Level:
    """Level for one element or segment. Top down, the first that applies wins:

    E  a technical, non-derogable rule fails
    D  a technical, derogable rule fails
    C  an operational rule fails
    B  no failure, but a result is unknown or not checked
    A  every applicable rule passes (not_applicable results are ignored)
    """
    worst = Level.A
    for f in findings:
        if f.result is RuleResult.FAIL:
            if f.category is RuleCategory.TECHNICAL:
                lvl = Level.D if f.derogable else Level.E
            else:
                lvl = Level.C
        elif f.result in (RuleResult.UNKNOWN, RuleResult.NOT_CHECKED):
            lvl = Level.B
        else:
            continue
        worst = worse(worst, lvl)
        if worst is Level.E:
            break
    return worst


def worse(a: Level, b: Level) -> Level:
    return a if _ORDER.index(a) >= _ORDER.index(b) else b


def better(a: Level, b: Level) -> Level:
    return a if _ORDER.index(a) <= _ORDER.index(b) else b


def worst_of(levels: Iterable[Level]) -> Level:
    """A route takes the worst level of its segments, a journey the worst of its legs."""
    out = Level.A
    for lvl in levels:
        out = worse(out, lvl)
    return out


def best_of(levels: Iterable[Level]) -> Level:
    """A section of line takes the best level of its running tracks (the route picks no track)."""
    out: Level | None = None
    for lvl in levels:
        out = lvl if out is None else better(out, lvl)
    return out if out is not None else Level.B


def tier_admits(tier: int, level: Level) -> bool:
    """Whether an edge at `level` stays in the network of search tier `tier` (1 strictest, 5 none)."""
    limit = {1: Level.A, 2: Level.B, 3: Level.C, 4: Level.D, 5: Level.E}[tier]
    return _ORDER.index(level) <= _ORDER.index(limit)
