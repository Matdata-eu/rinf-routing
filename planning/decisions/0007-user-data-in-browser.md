# 0007. User data stays in the browser; drivers never leave it except in an export

**Status:** Accepted (2026-12-04)

## Context
Vehicles, trains, journeys and drivers are the user's. Driver records are personal data.

## Decision
- Vehicles, trains, journey requests and drivers live in the browser (localStorage), as RINF
  Atlas keeps profiles. They travel to the planner inside a request and are not stored.
- The planner never logs request bodies. Driver data is never written to TripleTrail, never
  logged, and never part of a shareable link.
- Sharing is a link (journey request and the train's values, never drivers) or a file.
- No accounts and no server-side storage in 1.0.
- A train given in a request must not be stored in TripleTrail beyond the request; how to pass
  it to `pgr:vehicle` is phase 0 spike 3 (gap 3).

## Consequences
The planner is stateless apart from caches and can scale horizontally.

## Alternatives
Server-side accounts: deferred until shared driver pools are asked for.
