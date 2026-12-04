# 0011. Plan on a chosen date, including future infrastructure; switch PROD and UAT

**Status:** Accepted (2026-12-04, Mathias in the plan review)

## Context
RINF publishes validity periods for its elements. Mathias asked to plan traffic on future
infrastructure (a date in the future), and to switch between RINF PROD and UAT as RINF Atlas
does. PROD and UAT run different ontology versions (3.3.4 and 4.0.0).

## Decision
- `JourneyRequest.date` is the day the journey runs; any date, past or future. Empty means today.
- Every routing network and every rule evaluation filters elements on `era:validity` for that
  date. Until TripleTrail does this in the engine (issue #315), the filter is in the network's
  edge query (`network/queries/*.rq` take the date as a parameter).
- Networks are cached per environment and per validity window, not per date: a request reuses a
  network whose window contains its date.
- `JourneyRequest.env` selects `prod` or `uat`. The web keeps the choice in the link and shows
  it on every plan and export. Queries and rules are tested on both in CI.
- The plan shows the date and the dataset publication dates it was computed for.

## Consequences
The date is part of every cache key. A future date can show elements that exist in RINF only as
planned; plans say so.

## Alternatives
Today only: rejected, planning for timetable changes needs future states.
