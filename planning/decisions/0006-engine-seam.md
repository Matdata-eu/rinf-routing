# 0006. TripleTrail first, behind an engine seam in the planner

**Status:** Accepted (2026-12-04)

## Context
Thirteen TripleTrail gaps separate 0.3.4 from what the app needs (plan, "TripleTrail gaps").
None blocks phase 1 if the planner carries temporary implementations; but temporary code tends
to stay.

## Decision
- `planner/rinf_routing/tripletrail.py` is the only module that speaks HTTP to TripleTrail.
- `planner/rinf_routing/engine/` defines one Protocol per capability (Snapper, Router, Reporter,
  later Diagnoser and StagedSearch). Endpoints and journey logic depend only on these.
- Each Protocol has a TripleTrail implementation, and, where TripleTrail lacks the function, a
  temporary implementation in `engine/stopgap/` whose module docstring names the TripleTrail
  issue that replaces it.
- When TripleTrail ships the function, the stopgap is deleted in the same PR that switches the
  implementation. The web app never changes for it.
- Generic network features (reports, penalties, staged search, diagnosis, profiles) go to
  TripleTrail; domain orchestration (tiers, ranking, handovers, drivers, messages) stays here.
- TripleTrail issues are filed only after Mathias agrees (project rule).

## Consequences
The architect's weekly sweep lists every module in `engine/stopgap/` with its issue's state.

## Alternatives
Call TripleTrail from anywhere in the planner: faster at first, then every endpoint changes when
the engine catches up.
