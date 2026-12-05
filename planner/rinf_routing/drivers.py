"""Driver cover for a chosen plan (ADR 0016, issue #233): which drivers can take which stretch of
each leg, a cover with the fewest drivers, and the gaps.

Driver records are personal data (ADR 0007): this module only computes. It never logs, stores or
caches a driver, and no error it raises names one.

- A leg's **stretches** are the runs between the operational points it passes (its stops; for an
  older plan without them, its segments), consecutive ones merged where nothing a driver needs
  changes (sections of line, national lines, infrastructure manager, operating language). A
  driver changes only at the operational point between two stretches, so at every point where a
  section of line ends (#385).
- A driver can take a stretch when every requirement holds; otherwise the reasons say why:
  ``category`` (category B drives trains, Directive 2007/59/EC), ``vehicle`` (a competence for
  the leading traction unit: its vehicle id, ERATV type, or a series matched against its label),
  ``route_knowledge`` (every section of line of the stretch, known by section, by national line
  in its country, or between two operational points of the leg), ``system`` (one of the train
  protection systems the leading cab carries), ``language`` (the stretch's operating language at
  the required level) and ``expired`` (the competence exists but its date has passed).
- The **cover** takes, from the first stretch on, the driver who can go furthest, and so on: the
  fewest drivers for consecutive stretches. A stretch nobody can take is a **gap**; the cover
  starts again after it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date as Date

from . import im_languages
from .im_languages import Required
from .models import (
    CoverageRun,
    CoverPart,
    CoverRequest,
    CoverResponse,
    Driver,
    DriverCoverage,
    DriverReason,
    GapRun,
    GroupKind,
    Leg,
    LegCover,
    Stretch,
    StretchCoverage,
    Train,
    Vehicle,
    VehicleRole,
)

LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2", "native")
DEFAULT_LEVEL = im_languages.DEFAULT_LEVEL
PROTECTION_KEYS = ("etcsLevel", "protectionLegacySystem")  # rr:anyOf "trainProtection"

# ISO 3166 alpha-2 (RouteKnowledge.country) to the alpha-3 code RINF's country IRIs end with
ALPHA3 = {
    "AT": "AUT", "BE": "BEL", "BG": "BGR", "CH": "CHE", "CZ": "CZE", "DE": "DEU", "DK": "DNK", "EE": "EST",
    "EL": "GRC", "GR": "GRC", "ES": "ESP", "FI": "FIN", "FR": "FRA", "HR": "HRV", "HU": "HUN", "IE": "IRL",
    "IT": "ITA", "LT": "LTU", "LU": "LUX", "LV": "LVA", "NL": "NLD", "NO": "NOR", "PL": "POL", "PT": "PRT",
    "RO": "ROU", "SE": "SWE", "SI": "SVN", "SK": "SVK", "GB": "GBR", "UK": "GBR",
}  # fmt: skip


Languages = Callable[[str | None, str | None], Required | None]
"""What a stretch requires, from its infrastructure manager and country: ``im_languages.required``."""


@dataclass
class _Stretch:
    model: Stretch
    country: str | None
    languages: tuple[str, ...]  # the operating languages, any one is enough
    level: str | None  # language level required
    places: list[str]  # the leg's operational points from the stretch's start to its end


def _valid(until: str | None, day: str) -> bool:
    return until is None or until >= day


def leading_vehicle(train: Train) -> Vehicle | None:
    """The leading traction unit: the traction group with the leading cab, else the first."""
    by_id = {v.id: v for v in train.vehicles}
    traction = [g for g in train.groups if g.kind is GroupKind.TRACTION]
    lead = next((g for g in traction if VehicleRole.LEADING_CAB in g.roles), traction[0] if traction else None)
    return by_id.get(lead.vehicle) if lead is not None else None


@dataclass
class _Part:
    """A piece of a leg with what a driver needs on it: a segment, or the run between two stops."""

    from_place: str
    to_place: str
    from_km: float
    to_km: float
    sections: list[str]
    line_ids: list[str]
    im: str | None
    country: str | None


def _parts(leg: Leg) -> list[_Part]:
    """The runs between consecutive stops, each with the infrastructure manager and country of the
    segment it lies in, so a driver can change at any stop where something changes (#385). A plan
    without stops (made before them) gives its segments."""
    segs = leg.segments
    if len(leg.stops) < 2 or not segs:
        return [
            _Part(
                s.from_place or "",
                s.to_place or "",
                s.from_km,
                s.to_km,
                list(s.sections),
                list(s.line_ids),
                s.infrastructure_manager,
                s.country,
            )
            for s in segs
        ]

    def segment_at(km: float):
        return next((s for s in segs if s.from_km <= km < s.to_km), segs[-1])

    out = []
    for a, b in zip(leg.stops, leg.stops[1:], strict=False):
        seg = segment_at((a.km + b.km) / 2)
        out.append(
            _Part(
                a.place,
                b.place,
                a.km,
                b.km,
                list(b.sections),
                list(b.line_ids),
                seg.infrastructure_manager,
                seg.country,
            )
        )
    out[-1].to_km = max(out[-1].to_km, segs[-1].to_km)  # the leg's end lies past its last stop
    out[0].from_km = min(out[0].from_km, segs[0].from_km)
    return out


def stretches(leg: Leg, languages: Languages = im_languages.required) -> list[_Stretch]:
    out: list[_Stretch] = []
    for seg in _parts(leg):
        req = languages(seg.im, seg.country)
        lang = (req.languages, req.level) if req is not None and req.languages else None
        key = (tuple(seg.sections), tuple(seg.line_ids), seg.im, lang)
        last = out[-1] if out else None
        if last is not None and _key(last) == key:
            last.model.to_place = seg.to_place or last.model.to_place
            last.model.length_km = round(last.model.length_km + seg.to_km - seg.from_km, 3)
            continue
        out.append(
            _Stretch(
                Stretch(
                    from_place=seg.from_place,
                    to_place=seg.to_place,
                    length_km=round(seg.to_km - seg.from_km, 3),
                    sections=list(seg.sections),
                    line_ids=list(seg.line_ids),
                    im=seg.im,
                    language="/".join(lang[0]) if lang else None,
                ),
                seg.country,
                lang[0] if lang else (),
                lang[1] if lang else None,
                [],
            )
        )
    order = {p: i for i, p in enumerate(leg.places)}
    for s in out:
        a, b = order.get(s.model.from_place), order.get(s.model.to_place)
        s.places = leg.places[a : b + 1] if a is not None and b is not None and a <= b else []
    return out


def _key(s: _Stretch) -> tuple:
    m = s.model
    return (tuple(m.sections), tuple(m.line_ids), m.im, (s.languages, s.level) if s.languages else None)


def _knows(driver: Driver, s: _Stretch, order: dict[str, int], day: str) -> DriverReason | None:
    """None when the driver knows the stretch: the route between two operational points of the
    leg that enclose it, or every section of line (by section, or all its national lines in its
    country). ``expired`` when only knowledge past its date would do."""
    m = s.model
    if not m.sections and not m.line_ids:
        return None  # inside a station or across a border link: nothing to know
    ends = (order.get(m.from_place), order.get(m.to_place))

    def between(k) -> bool:
        a, b = order.get(k.from_op or ""), order.get(k.to_op or "")
        if a is None or b is None or None in ends:
            return False
        return all(min(a, b) <= e <= max(a, b) for e in ends)

    def line(k) -> bool:
        return k.line_id in m.line_ids and (
            k.country is None or ALPHA3.get(k.country.upper(), k.country.upper()) == s.country
        )

    def known(valid_only: bool) -> bool:
        ks = [k for k in driver.routes if not valid_only or _valid(k.valid_until, day)]
        if any(k.kind == "between" and between(k) for k in ks):
            return True
        by_section = {k.section for k in ks if k.kind == "section"}
        lines = {k.line_id for k in ks if k.kind == "line" and line(k)}
        if m.sections and all(x in by_section for x in m.sections):
            return True
        return bool(m.line_ids) and set(m.line_ids) <= lines

    if known(True):
        return None
    return "expired" if known(False) else "route_knowledge"


def _vehicle(driver: Driver, v: Vehicle | None, day: str) -> DriverReason | None:
    if v is None:
        return None
    hits = [
        c
        for c in driver.vehicles
        if (c.vehicle and c.vehicle == v.id)
        or (c.eratv and v.eratv and c.eratv == v.eratv)
        or (c.series and c.series.casefold() in v.label.casefold())
    ]
    if not hits:
        return "vehicle"
    return None if any(_valid(c.valid_until, day) for c in hits) else "expired"


def _systems(v: Vehicle | None) -> set[str]:
    if v is None:
        return set()
    out: set[str] = set()
    for k in PROTECTION_KEYS:
        val = v.values.get(k)
        out.update(str(x) for x in (val if isinstance(val, list) else [val] if val is not None else []))
    return out


def _system(driver: Driver, systems: set[str], day: str) -> DriverReason | None:
    if not systems:
        return None
    hits = [c for c in driver.systems if c.system in systems]
    if not hits:
        return "system"
    return None if any(_valid(c.valid_until, day) for c in hits) else "expired"


def _language(driver: Driver, s: _Stretch) -> DriverReason | None:
    if not s.languages:
        return None
    need = LEVELS.index(s.level if s.level in LEVELS else DEFAULT_LEVEL)
    wanted = {x.lower() for x in s.languages}
    ok = any(x.lang.lower() in wanted and LEVELS.index(x.level) >= need for x in driver.languages)
    return None if ok else "language"


def coverage(driver: Driver, strs: Sequence[_Stretch], leg: Leg, v: Vehicle | None, day: str) -> DriverCoverage:
    fixed: list[DriverReason] = []
    if driver.category != "B":
        fixed.append("category")
    for r in (_vehicle(driver, v, day), _system(driver, _systems(v), day)):
        if r and r not in fixed:
            fixed.append(r)
    parts = []
    order = {p: i for i, p in enumerate(leg.places)}  # once per driver, not per stretch (#428)
    for i, s in enumerate(strs):
        reasons = list(fixed)
        for r in (_knows(driver, s, order, day), _language(driver, s)):
            if r and r not in reasons:
                reasons.append(r)
        parts.append(StretchCoverage(stretch=i, ok=not reasons, reasons=reasons))
    return DriverCoverage(driver=driver.id, parts=parts)


def _free(s: _Stretch) -> bool:
    """A stretch with no route to know: inside a station, or across a border link."""
    return not s.model.sections and not s.model.line_ids


def greedy_cover(strs: Sequence[_Stretch], cov: Sequence[DriverCoverage]) -> tuple[list[CoverPart], list[Stretch]]:
    """From each uncovered stretch the driver who can go furthest; a stretch nobody can take is a
    gap. With stretches in a row this gives the fewest drivers. Where the driver changes, the
    stretches with nothing to know just before the change go to the next driver (#237)."""
    ok = [[p.ok for p in c.parts] for c in cov]
    parts: list[CoverPart] = []
    gaps: list[Stretch] = []
    i = 0
    while i < len(strs):
        best, reach = None, i
        for d, row in enumerate(ok):
            j = i
            while j < len(strs) and row[j]:
                j += 1
            if j > reach:
                best, reach = d, j
        if best is None:
            gaps.append(strs[i].model)
            i += 1
            continue
        if reach < len(strs):
            # The next driver takes over at `reach`. Stretches with nothing to know (a border link,
            # a run inside a station) just before it go to that driver too, if one can take them,
            # so the change is at the point where this driver's knowledge ends: the border point
            # of their own network, not its twin across the border.
            while (
                reach - 1 > i
                and _free(strs[reach - 1])
                and any(d != best and all(row[reach - 1 : reach + 1]) for d, row in enumerate(ok))
            ):
                reach -= 1
        parts.append(
            CoverPart(
                driver=cov[best].driver, from_place=strs[i].model.from_place, to_place=strs[reach - 1].model.to_place
            )
        )
        i = reach
    return parts, gaps


def runs(c: DriverCoverage) -> list[CoverageRun]:
    """A driver's parts grouped where ok and the reasons stay the same (#428)."""
    out: list[CoverageRun] = []
    for p in c.parts:
        last = out[-1] if out else None
        if last is not None and last.ok == p.ok and last.reasons == p.reasons and last.to_stretch + 1 == p.stretch:
            last.to_stretch = p.stretch
        else:
            out.append(CoverageRun(from_stretch=p.stretch, to_stretch=p.stretch, ok=p.ok, reasons=list(p.reasons)))
    return out


def gap_runs(strs: Sequence[_Stretch], cov: Sequence[DriverCoverage]) -> list[GapRun]:
    """The stretches nobody can take, grouped where they follow each other (#428)."""
    out: list[GapRun] = []
    for i, s in enumerate(strs):
        if any(c.parts[i].ok for c in cov):
            continue
        m = s.model
        last = out[-1] if out else None
        if last is not None and last.to_stretch + 1 == i:
            last.to_stretch, last.to_place = i, m.to_place
            last.length_km = round(last.length_km + m.length_km, 3)
        else:
            out.append(
                GapRun(
                    from_stretch=i, to_stretch=i, from_place=m.from_place, to_place=m.to_place, length_km=m.length_km
                )
            )
    return out


def cover(req: CoverRequest, languages: Languages = im_languages.required, today: Date | None = None) -> CoverResponse:
    day = req.date or (today or Date.today()).isoformat()
    trains = {t.id: t for t in req.trains}
    out = []
    for n, leg in enumerate(req.plan.legs):
        train = trains.get(leg.train)
        v = leading_vehicle(train) if train is not None else None
        strs = stretches(leg, languages)
        cov = [coverage(d, strs, leg, v, day) for d in req.drivers]
        parts, gaps = greedy_cover(strs, cov)
        grouped = gap_runs(strs, cov)
        for c in cov:
            c.runs = runs(c)
            if req.detail == "runs":
                c.parts = []
        if req.detail == "runs":
            gaps = []
        out.append(
            LegCover(
                leg=n,
                required_vehicle=v.id if v is not None else None,
                stretches=[s.model for s in strs],
                coverage=cov,
                cover=parts,
                gaps=gaps,
                gap_runs=grouped,
            )
        )
    return CoverResponse(legs=out)
