# 0016. Driver records and driver cover

- Status: Proposed
- Date: 2026-12-05
- Release: 0.4.0 (exit: for a plan and a pool of drivers, the app names who can drive what and
  where a change is needed)

## Context
The driver analysis (`docs/PLAN.md`, "Driver compatibility analysis") is a second pass over a
plan the user has chosen. Driver records are personal data (ADR 0007): they live in the
browser, go to the planner only for one analysis, and are never stored, logged, cached or
put in a link. The driver table (#196) and the coverage analysis share one shape, defined
here so the web can start before the endpoint exists.

## Decision

### Driver (browser, and the request body of `POST /api/drivers/cover`)
```
Driver {
  id: str                         # client id, stable in the browser
  code: str                       # what the user calls the driver; a code is enough
  name: str | None                # optional, never needed by the planner (the web may leave it out of the request)
  category: "A" | "B"             # Directive 2007/59/EC
  pool: str | None                # a free group name for filtering
  vehicles: [VehicleCompetence]
  routes: [RouteKnowledge]
  systems: [SystemCompetence]     # train protection and signalling systems trained on
  languages: [LanguageSkill]
}
VehicleCompetence {               # at least one of the three
  vehicle: str | None             # Vehicle.id from the user's vehicles
  eratv: str | None               # ERATV type id
  series: str | None              # free text, matched case-insensitively against Vehicle.label
  valid_until: date | None
}
RouteKnowledge {
  kind: "section" | "line" | "between"
  section: str | None             # sectionOfLine IRI (kind section)
  line_id: str | None             # national line number (kind line)
  country: str | None             # ISO 3166 alpha-2, makes line_id unambiguous (kind line)
  from_op: str | None             # operational point IRIs (kind between): every section on
  to_op: str | None               #   the shortest path between them, resolved at analysis time
  valid_until: date | None
}
SystemCompetence { system: str  # option IRI of the train protection rule (ETCS level, class B system)
                   valid_until: date | None }
LanguageSkill { lang: str  # ISO 639-1
                level: "A1" | "A2" | "B1" | "B2" | "C1" | "C2" | "native" }
```
Areas drawn on a map are converted to `section` entries by the web when they are saved, so
the planner never receives geometry about a person.

### Request and response
```
POST /api/drivers/cover
  { env, date, plan: Plan, trains: [Train], drivers: [Driver] }
→ { legs: [LegCover] }
LegCover {
  leg: int
  required_vehicle: str           # Train vehicle id of the leading traction unit
  stretches: [Stretch]            # the leg split at operational points where any requirement changes
  coverage: [DriverCoverage]
  cover: [CoverPart]              # smallest set of drivers, changing only at operational points
  gaps: [Stretch]                 # stretches no driver can take
}
Stretch { from_place: str, to_place: str, length_km: float, sections: [str],
          line_ids: [str], im: str | None, language: str | None }
DriverCoverage { driver: str, parts: [{ stretch: int, ok: bool,
                 reasons: ["route_knowledge" | "vehicle" | "system" | "language" | "category" | "expired"] }] }
CoverPart { driver: str, from_place: str, to_place: str }
```
- The required operating language per infrastructure manager comes from a small curated
  table in `data/im-languages.ttl`. The default required level is B1, and an IM entry can
  override it.
- A stretch needs one of its train protection systems that the train also carries (from the
  segment's train protection findings), and the driver must be trained on it. Otherwise the
  reason is `system`.
- Requirements are read from the plan's segments (`sections`, `line_ids`, `im`, ADR 0015), so
  the analysis makes no route call. Only `between` knowledge needs a TripleTrail path query.

### Privacy, enforced in code
- The planner logs only the request path, the status and the timing for
  `/api/drivers/cover`, never the body. A test checks this.
- No cache, no write to TripleTrail or the `routing` dataset, and no driver field in errors.
- Driver data is never part of a shared link (docs/urls.md). It leaves the browser only as
  an explicit export (CSV or JSON in this shape).

## Consequences
- The web can build the driver table (#196) and import/export against this shape now.
- The 0.3.0 Reporter must fill `sections`, `line_ids` and `im` on segments.
- Geometry-based route knowledge (areas) is a web-side convenience, so the contract stays
  free of personal location data.
