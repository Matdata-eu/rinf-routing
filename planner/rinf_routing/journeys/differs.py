"""What differs from today along a plan for another date (#294, PLAN.md "Time and validity").

RINF publishes a new version of an element as a separate IRI that shares ``era:canonicalURI``
with the old one (Germany's 2026 and 2027 networks). For each element a plan runs over on its
date:

- **new**: it is not valid today and no version of it is: a section or track that opens;
- **changed**: another version of it is valid today, and a rule reads a different value (or
  gives another result) on the two versions, with both values. A new version with the same
  values is not a change;
- **closed**: an element today's shortest route runs over that is not valid on the date, and no
  version of it is (``closed_today``). The plans cannot show these, since they avoid them.

Nothing is listed for today's date.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence

from ..engine import Route
from ..models import Change, Finding, NetworkLevel, Plan, Train
from ..network import validity
from ..network.queries import is_iri
from ..tripletrail import TripleTrail

BATCH = 500


def versions_query(elements: Sequence[str]) -> str:
    values = " ".join(f"<{e}>" for e in elements)
    return f"""PREFIX era: <http://data.europa.eu/949/>
SELECT DISTINCT ?e ?t WHERE {{ VALUES ?e {{ {values} }} ?e era:canonicalURI ?c . ?t era:canonicalURI ?c FILTER(?t != ?e) }}"""


async def versions(tt: TripleTrail, env: str, elements: Iterable[str]) -> dict[str, list[str]]:
    """Per element its other versions: the entities that share its ``era:canonicalURI``."""
    named = sorted({e for e in elements if is_iri(e)})
    batches = [named[i : i + BATCH] for i in range(0, len(named), BATCH)]
    out: dict[str, list[str]] = {}
    for rows in await asyncio.gather(*(tt.select(env, versions_query(b)) for b in batches)):
        for r in rows:
            out.setdefault(r["e"], []).append(r["t"])
    return out


def _elements(plan: Plan) -> list[tuple[int, int, str, bool]]:
    """(leg, segment, element, is a track with findings) for every element a plan runs over."""
    out: dict[tuple[int, str], tuple[int, int, str, bool]] = {}
    for li, leg in enumerate(plan.legs):
        for seg in leg.segments:
            tracks = {e for f in seg.findings for e in f.elements}
            for e in [*seg.sections, *seg.elements, *sorted(tracks)]:
                if is_iri(e) and (li, e) not in out:
                    out[(li, e)] = (li, seg.index, e, e in tracks)
    return list(out.values())


def _values(findings: Iterable[Finding]) -> dict[str, tuple[str, str | None]]:
    return {f.key: (f.result.value, f.infra_value) for f in findings}


async def annotate(
    tt: TripleTrail,
    reporter,
    env: str,
    plans: Sequence[Plan],
    trains: dict[str, Train],
    day: str,
    today: str,
    today_route: Route | None = None,
) -> list[Change]:
    """Sets each plan's ``changes`` and returns the closures along ``today_route`` (today's
    shortest route). Does nothing for today's date."""
    if day == today or not plans:
        return []
    items = {id(p): _elements(p) for p in plans}
    on_route = {e for its in items.values() for _, _, e, _ in its}
    today_elements = {
        e.element
        for e in (today_route.edges if today_route else [])
        if e.network_level in (NetworkLevel.MICRO, NetworkLevel.SECTION_OF_LINE)
    }
    twins = await versions(tt, env, on_route | today_elements)
    known = await validity.load(tt, env, on_route | today_elements | {t for ts in twins.values() for t in ts})

    def valid(e: str, d: str) -> bool:
        return known.get(e, validity.ALWAYS).contains(d)

    def today_version(e: str) -> str | None:
        return next((t for t in sorted(twins.get(e, [])) if valid(t, today)), None)

    # changed: the rules on both versions of each track, per train
    pairs: dict[str, set[tuple[str, str]]] = {}  # train id: (element, today's version)
    for p in plans:
        for li, _, e, track in items[id(p)]:
            if track and not valid(e, today) and (t := today_version(e)):
                pairs.setdefault(p.legs[li].train, set()).add((e, t))
    found: dict[str, dict[str, list[Finding]]] = {}
    many = getattr(reporter, "findings", None)
    if many is not None and pairs:
        trains_ids = [tid for tid in pairs if tid in trains]
        results = await asyncio.gather(
            *(many(env, sorted({x for pair in pairs[tid] for x in pair}), trains[tid]) for tid in trains_ids)
        )
        found = dict(zip(trains_ids, results, strict=True))

    for p in plans:
        changes: list[Change] = []
        for li, si, e, _track in items[id(p)]:
            if valid(e, today):
                continue
            period = known.get(e, validity.ALWAYS)
            t = today_version(e)
            if t is None:
                changes.append(Change(kind="new", element=e, leg=li, segment=si, valid_from=period.start))
                continue
            by = found.get(p.legs[li].train, {})
            if e not in by or t not in by:
                continue
            now, then = _values(by[t]), _values(by[e])
            for key in sorted(set(now) | set(then)):
                if now.get(key) != then.get(key):
                    changes.append(
                        Change(
                            kind="changed",
                            element=e,
                            today_element=t,
                            leg=li,
                            segment=si,
                            key=key,
                            value=(then.get(key) or (None, None))[1],
                            today_value=(now.get(key) or (None, None))[1],
                            result=(then.get(key) or (None, None))[0],
                            today_result=(now.get(key) or (None, None))[0],
                            valid_from=period.start,
                        )
                    )
        p.changes = changes

    closed = []
    for e in sorted(today_elements):
        if is_iri(e) and not valid(e, day) and not any(valid(t, day) for t in twins.get(e, [])):
            closed.append(Change(kind="closed", element=e, valid_until=known.get(e, validity.ALWAYS).end))
    return closed
