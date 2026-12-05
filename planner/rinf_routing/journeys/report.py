"""A candidate route as a leg of segments with levels and findings (ADR 0014, issue #24).

The Reporter gives every rule's finding per element and track; this module turns them into what
the web app shows. Levels come from ``levels.py`` only.

- A section-of-line element takes the track with the best level (the route picks no track), and
  its findings say "at least one track of this section".
- A segment is a run of consecutive edges with the same network level, country, infrastructure
  manager and findings ``(rule, result, infra_value)`` that are fail, unknown or not checked; it
  holds only those (a pass or not applicable is no issue, #172). Every result with both values is for /api/journeys/explain.
- Each segment suggests, per finding, the change that would resolve it and the level it would
  then reach (#138).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from ..engine import Route, RouteEdge
from ..levels import best_of, level_of, worst_of
from ..models import (
    Finding,
    Handover,
    Leg,
    Level,
    LevelCount,
    NetworkLevel,
    Plan,
    RuleCategory,
    RuleResult,
    Segment,
    Suggestion,
)

SECTION_SUFFIX = " (at least one track of this section)"

Findings = Mapping[str, Mapping[str, list[Finding]]]  # element -> track -> findings
Sections = Mapping[str, tuple[Sequence[str], Sequence[str]]]  # element -> (sections of line, line ids)


def element_findings(element: str, level: NetworkLevel, per_track: Mapping[str, list[Finding]]) -> list[Finding]:
    """The findings of one element: its track's, or on a section of line its best track's."""
    if not per_track:
        return []
    if level is not NetworkLevel.SECTION_OF_LINE or list(per_track) == [element]:
        return list(per_track.get(element) or next(iter(per_track.values())))
    best = best_of(level_of(fs) for fs in per_track.values())
    track = next(t for t in sorted(per_track) if level_of(per_track[t]) is best)
    return [
        f.model_copy(update={"message": f.message.rstrip() + SECTION_SUFFIX, "elements": [element]})
        for f in per_track[track]
    ]


# results a segment shows (docs/api.md): a pass or a rule that does not apply to the train is not an issue
_SHOWN = (RuleResult.FAIL, RuleResult.UNKNOWN, RuleResult.NOT_CHECKED)


def _order(f: Finding) -> tuple:
    return (f.rule, f.result.value, f.infra_value or "")


def _key(edge: RouteEdge, findings: list[Finding]) -> tuple:
    issues = sorted(_order(f) for f in findings if f.result in _SHOWN)
    return (edge.network_level, edge.country, edge.infrastructure_manager, tuple(issues))


def segments(route: Route, findings: Findings) -> list[Segment]:
    """Consecutive edges with the same key merged into segments, in route order."""
    out: list[Segment] = []
    last = None
    for edge in route.edges:
        fs = element_findings(edge.element, edge.network_level, findings.get(edge.element, {}))
        key = _key(edge, fs)
        issues = sorted((f for f in fs if f.result in _SHOWN), key=_order)
        if out and key == last:
            seg = out[-1]
            seg.to_km = edge.to_km
            if edge.element not in seg.elements:
                seg.elements.append(edge.element)
                for f, g in zip(seg.findings, issues, strict=True):
                    f.elements = list(dict.fromkeys(f.elements + g.elements))
            continue
        out.append(
            Segment(
                index=len(out),
                from_km=edge.from_km,
                to_km=edge.to_km,
                level=level_of(fs),
                network_level=edge.network_level,
                country=edge.country,
                infrastructure_manager=edge.infrastructure_manager,
                elements=[edge.element],
                findings=issues,
            )
        )
        last = key
    return out


def suggestions(segment: Segment) -> list[Suggestion]:
    """Per non-pass finding of a segment the change that would resolve it, and the segment's level
    then (#138): a vehicle value that passes, or one to enter where the train has none; a
    derogation for a derogable technical rule (ADR 0004); RINF data where the track lacks it.
    Best resulting level first."""
    out = []
    for i, f in enumerate(segment.findings):
        if f.result is RuleResult.UNKNOWN:
            kind = "data"
        elif f.result is RuleResult.FAIL and f.category is RuleCategory.TECHNICAL and f.derogable:
            kind = "derogation"
        else:
            kind = "vehicle"
        level = level_of(g for j, g in enumerate(segment.findings) if j != i)
        out.append(Suggestion(rule=f.rule, key=f.key, kind=kind, passes_with=f.passes_with, level=level))
    return sorted(out, key=lambda s: list(Level).index(s.level))


def leg(route: Route, findings: Findings, train_id: str) -> Leg:
    """One leg for one train: its segments and their worst level."""
    segs = segments(route, findings)
    for s in segs:
        s.suggestions = suggestions(s)
    return Leg(
        train=train_id,
        level=worst_of(s.level for s in segs),
        length_km=route.length_km,
        segments=segs,
        geometry=route.geometry,
    )


def finding_counts(legs: Iterable[Leg]) -> list[LevelCount]:
    """How many segments of a plan are at each level, A to E, levels without segments left out."""
    counts: dict[Level, int] = {}
    for lg in legs:
        for s in lg.segments:
            counts[s.level] = counts.get(s.level, 0) + 1
    return [LevelCount(level=lvl, count=counts[lvl]) for lvl in Level if lvl in counts]


def fill_sections(legs: Iterable[Leg], sections: Sections) -> None:
    """Each segment's sections of line and national line numbers, from its elements, in order
    (ADR 0015: the driver cover of 0.4.0 needs them without another network call)."""
    for lg in legs:
        for s in lg.segments:
            sols = [x for e in s.elements for x in sections.get(e, ((), ()))[0]]
            lines = [x for e in s.elements for x in sections.get(e, ((), ()))[1]]
            s.sections, s.line_ids = list(dict.fromkeys(sols)), list(dict.fromkeys(lines))
        for st in lg.stops:  # between the previous stop and this one (#385)
            st.sections = list(dict.fromkeys(x for e in st._elements for x in sections.get(e, ((), ()))[0]))
            st.line_ids = list(dict.fromkeys(x for e in st._elements for x in sections.get(e, ((), ()))[1]))


def elements(legs: Iterable[Leg]) -> list[str]:
    return list(dict.fromkeys(e for lg in legs for s in lg.segments for e in s.elements))


def plan(
    plan_id: str, legs: Sequence[Leg], tier: int, handovers: Sequence[Handover] = (), is_shortest: bool = False
) -> Plan:
    """A plan of one or more legs (a staged journey: one per train, ADR 0015). Its level is the
    worst leg's, its length the legs' together; ``rank`` is set by the search."""
    segs = [s for lg in legs for s in lg.segments]
    return Plan(
        id=plan_id,
        rank=0,
        level=worst_of(lg.level for lg in legs),
        is_shortest=is_shortest,
        tier=tier,
        length_km=sum(lg.length_km for lg in legs),
        countries=list(dict.fromkeys(s.country for s in segs if s.country)),
        legs=list(legs),
        handovers=list(handovers),
        finding_counts=finding_counts(legs),
        network_levels=list(dict.fromkeys(s.network_level for s in segs)),
    )
