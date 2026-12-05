"""RINF validity periods, so the network holds one version of each element (issue #91).

RINF gives an element ``era:validity``: a temporal feature with ``time:hasBeginning`` and/or
``time:hasEnd``, each an instant with ``time:inXSDDate`` or ``time:inXSDDateTimeStamp``. Both ends
are inclusive: Germany publishes one version until 2026-12-31 and the next from 2027-01-01. An
element without a validity, or an end left open, is valid always (on that side). The rare element
with several validities is valid over their hull.

A version is a separate IRI (sharing ``era:canonicalURI``), so filtering every entity an edge
names on the build date keeps one version. Stopgap until TripleTrail's validity view
(Matdata-eu/tripletrail#315) ships, as ADR 0011 allows.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from ..tripletrail import TripleTrail
from .queries import PREFIXES, is_iri


@dataclass(frozen=True)
class Period:
    start: str | None = None  # ISO date, inclusive; None: open
    end: str | None = None  # ISO date, inclusive; None: open

    def contains(self, day: str) -> bool:
        return (self.start is None or self.start <= day) and (self.end is None or day <= self.end)

    def __and__(self, other: Period) -> Period:
        starts = [d for d in (self.start, other.start) if d]
        ends = [d for d in (self.end, other.end) if d]
        return Period(max(starts) if starts else None, min(ends) if ends else None)

    @property
    def empty(self) -> bool:
        return self.start is not None and self.end is not None and self.start > self.end

    def overlaps(self, other: Period) -> bool:
        return not (self & other).empty

    def hull(self, other: Period) -> Period:
        start = None if self.start is None or other.start is None else min(self.start, other.start)
        end = None if self.end is None or other.end is None else max(self.end, other.end)
        return Period(start, end)


ALWAYS = Period()

_PATTERN = """?s era:validity ?v .
  OPTIONAL { ?v time:hasBeginning ?b . ?b time:inXSDDate|time:inXSDDateTimeStamp ?start }
  OPTIONAL { ?v time:hasEnd ?e . ?e time:inXSDDate|time:inXSDDateTimeStamp ?end }"""
_TIME = "PREFIX time: <http://www.w3.org/2006/time#>\n"


def query(subjects: Iterable[str] | None = None) -> str:
    """Every validity of the dataset, or of ``subjects`` only."""
    values = ""
    if subjects is not None:
        values = "VALUES ?s { " + " ".join(f"<{s}>" for s in sorted(set(subjects)) if is_iri(s)) + " }\n  "
    return PREFIXES + _TIME + f"SELECT ?s ?v ?start ?end WHERE {{\n  {values}{_PATTERN}\n}}"


_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _day(value: str | None) -> str | None:
    """The date of an xsd:date or xsd:dateTimeStamp; anything else counts as an open end."""
    return value[:10] if value and _ISO_DAY.match(value) else None


def periods(rows: Iterable[Mapping[str, str]]) -> dict[str, Period]:
    """One period per subject from the rows of ``query``."""
    by_validity: dict[tuple[str, str], Period] = {}
    for r in rows:
        key = (r["s"], r.get("v") or "")
        p = Period(_day(r.get("start")), _day(r.get("end")))
        by_validity[key] = by_validity[key] & p if key in by_validity else p
    out: dict[str, Period] = {}
    for (s, _), p in by_validity.items():
        out[s] = out[s].hull(p) if s in out else p
    return out


async def load(tt: TripleTrail, env: str, subjects: Iterable[str] | None = None, timeout: float | None = None):
    if subjects is not None:
        subjects = [s for s in subjects if is_iri(s)]
        if not subjects:
            return {}
    return periods(await tt.select(env, query(subjects), timeout=timeout))


class InvalidDate(ValueError):
    """Not an ISO date (YYYY-MM-DD) of the calendar."""


def iso_day(value: str) -> str:
    """``value`` if it is an ISO date, else InvalidDate: the only form written into SPARQL."""
    if not isinstance(value, str) or not _ISO_DAY.fullmatch(value):
        raise InvalidDate(f"not an ISO date: {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as e:
        raise InvalidDate(f"not a date: {value!r}") from e
    return value


def today() -> str:
    """Today in UTC, as the build dates its network."""
    return datetime.now(UTC).date().isoformat()


def base(vertex_or_id: str | None) -> str | None:
    """The entity a vertex or edge id names: ``<element>#fwd``, ``<op>#dep``, ``<relation>#ab``,
    ``<op>#reverse#<element>`` and ``<op>#dep#<element>#fwd`` all start with it."""
    return vertex_or_id.split("#", 1)[0] if vertex_or_id else None


def row_entities(r: Mapping[str, str]) -> set[str]:
    """Every RINF entity a source edge row names: the relation, track or section of line it is,
    the elements or points at its ends, the element it enters, the section it runs along, its
    track, and the element of an attach or reversal id."""
    out = {base(r.get(k)) for k in ("id", "source", "target")}
    out |= {r.get(k) for k in ("element", "part", "c_track")}
    tail = r.get("id", "").split("#")
    if len(tail) >= 3:  # <op>#dep#<element>#fwd, <op>#reverse#<element>
        out.add(tail[2])
    return {e for e in out if e}


def period_of(entities: Iterable[str], known: Mapping[str, Period]) -> Period:
    p = ALWAYS
    for e in entities:
        if e in known:
            p = p & known[e]
    return p


def _day_after(d: str) -> str | None:
    try:
        return (date.fromisoformat(d) + timedelta(days=1)).isoformat()
    except (ValueError, OverflowError):  # 9999-12-31, or no such day
        return None


def _day_before(d: str) -> str:
    return (date.fromisoformat(d) - timedelta(days=1)).isoformat()


def windows(periods: Iterable[Period], day: str, back_days: int = 366) -> list[Period]:
    """Validity windows from ``back_days`` before ``day`` on: within a window no element becomes
    or stops being valid, so one network serves every date in it (issue #92). The last window is
    open; a date before the first window is outside the network."""
    lo = (date.fromisoformat(day) - timedelta(days=back_days)).isoformat()
    changes = set()
    for p in periods:
        for d in (p.start, _day_after(p.end) if p.end else None):
            if d and d > lo and _ISO_DAY.fullmatch(d):
                try:
                    date.fromisoformat(d)
                except ValueError:
                    continue
                changes.add(d)
    starts = [lo, *sorted(changes)]
    return [Period(s, _day_before(n)) for s, n in zip(starts, starts[1:], strict=False)] + [Period(starts[-1])]


def window_of(windows: list[Period], day: str) -> Period | None:
    return next((w for w in windows if w.contains(day)), None)


def next_change(periods: Iterable[Period], day: str) -> str | None:
    """The first date after ``day`` on which some element becomes or stops being valid: a start,
    or the day after an end. A network built on ``day`` holds until then."""
    after = []
    for p in periods:
        if p.start and p.start > day:
            after.append(p.start)
        if p.end and p.end >= day:
            try:
                after.append((date.fromisoformat(p.end) + timedelta(days=1)).isoformat())
            except (ValueError, OverflowError):  # 9999-12-31, or no such day
                continue
    return min(after, default=None)


CHANGE_DATES_UNTIL = "2032-12-31"


def change_dates(periods: Iterable[Period], frm: str, until: str = CHANGE_DATES_UNTIL) -> list[tuple[str, int, int]]:
    """The dates from ``frm`` to ``until`` (inclusive) on which the network changes, each with how
    many RINF entities become valid that day (``starts``) and how many no longer are (``ends``:
    their last day was the day before). A date picker marks them (#94)."""
    starts: dict[str, int] = {}
    ends: dict[str, int] = {}
    for p in periods:
        if p.start and frm <= p.start <= until:
            starts[p.start] = starts.get(p.start, 0) + 1
        if p.end and (after := _day_after(p.end)) and frm <= after <= until:
            ends[after] = ends.get(after, 0) + 1
    return [(d, starts.get(d, 0), ends.get(d, 0)) for d in sorted(starts.keys() | ends.keys())]
