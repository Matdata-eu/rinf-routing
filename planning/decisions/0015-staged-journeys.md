# 0015. Staged journeys: train configurations, facilities and handover search

- Status: Proposed
- Date: 2026-12-05
- Release: 0.3.0 (exit: the ERA presentation's 1520 mm → transloading → 1435 mm grain journey
  from published data alone)

## Context
Phase 3 lets one journey use more than one train. A traction change keeps the load and swaps
the locomotive. Transloading moves the cargo to another train, which usually means new
traction too. A change of trains is the passenger form of the same thing. The plan
(`docs/PLAN.md`, "Staged journeys") describes this as a shortest path through a layered
network: one layer per train configuration, with handover edges between layers at eligible
places. TripleTrail has no layered search yet (tripletrail#947, gap 9), so the planner carries
a temporary one (ADR 0006).

The contract already has `JourneyRequest.trains` (a list), `GroupKind` (traction or load),
`Leg`, `Handover` and `HandoverKind`, and the options `allow_traction_change`,
`allow_transloading` and `max_handovers`. What is missing: where a handover may happen
(facilities), how the planner finds the best sequence of trains, and how a plan with several
legs is reported.

## Decision

### Configurations are the user's trains
Every train in `JourneyRequest.trains` is a configuration. The planner does not invent
trains. Combining "this load with every locomotive I own" stays a convenience in the web
(the train builder can derive the trains), so the planner always checks exactly what the user
built. The planner classifies a handover between two trains from their groups:

- the load groups are the same (vehicle, count, order) and the traction groups differ:
  `traction_change`;
- the load groups differ: `transloading`;
- the trains have no load groups (passenger trains): `change_of_trains`.

A kind that the options don't allow is never used. `change_of_trains` is allowed whenever
`max_handovers` > 0.

### Facilities
- `rr:Facility` (in `ontology/rr.ttl`) is a place where a handover can happen. It has a label,
  the operational point's primary location code (`rr:uopid`, the same link the ERA
  presentation uses), `rr:kind` (one or more of `transloading`, `traction_change`,
  `gauge_change`) and optionally `rr:handlesGauge` (the track gauge concepts it serves).
- A curated list lives in the repository as `data/facilities.ttl`. It starts with the
  presentation's three transloading points (Zamość Bortatycze, Biłgoraj LHS, Sławków LHS) and
  the Adriatic port terminals, and only uses public sources. At each network build it is
  matched by UOPID to the operational points of each environment and written into
  `net-{env}`, in the graph `http://w3id.org/rinf-routing/graph/facilities`. A UOPID that
  doesn't match is logged as a build warning and never fails the build.
- The user's own facilities live in the browser (ADR 0007). They travel in
  `JourneyRequest.facilities` and are never stored.
- `GET /api/facilities?env=` returns the curated facilities matched to places, for the map
  layer and the journey form.
- When ERA publishes rail service facilities in RINF (Article 6), they replace the curated
  list behind the same endpoint.

### Handover places
- `transloading` happens only at a facility of kind `transloading`.
- `traction_change` happens at a facility of kind `traction_change` or `transloading`. Where
  the option `handover_at_stations` is on (default on), it may also happen at any operational
  point whose type is station, freight terminal or border point, because locomotive changes
  at borders are routine and rarely recorded as a facility.
- `change_of_trains` happens at any station.
- Candidate places are those facilities and places, plus the frontier places from the
  no-route diagnosis (ADR 0014). They are limited to places within the corridor of the
  unconstrained (tier 5) route, which is 200 km by default (`RR_HANDOVER_CORRIDOR_KM`), and
  capped at 40 candidates, nearest to the corridor first.

### Search (stopgap, `engine/stopgap/staged.py`, protocol `StagedSearch`)
1. For each configuration, the planner makes one cost-matrix call to TripleTrail, using the
   configuration's vehicle profile and the rule graph of the accepted tier (ADR 0014). The
   nodes are origin, destination and the candidates. Configurations run concurrently.
2. A layered graph is built in memory:
   - nodes are (place, configuration);
   - edges within a layer come from that configuration's matrix;
   - handover edges link (p, c) to (p, c′) where p is eligible for the kind of c → c′.
3. A handover adds a fixed cost in km-equivalent: `RR_COST_TRACTION_CHANGE_KM` (default 50),
   `RR_COST_TRANSLOADING_KM` (default 300) and `RR_COST_CHANGE_OF_TRAINS_KM` (default 20).
   These are planning weights, not timetable times.
4. Dijkstra runs over state (node, handovers used) with at most `max_handovers` handovers. The
   planner keeps the best sequence for each handover count and each distinct set of handover
   places, up to `max_plans`.
5. For each kept sequence, the Router fetches each leg's full route with that leg's train, and
   the Reporter reports each leg with its own train. The plan's level is the worst leg level.
   Ranking is unchanged: level, then handovers, then length.
6. Single-train plans (0 handovers) still come from the normal tiered search for each train,
   run concurrently. Staged search runs only when the options allow a handover and the request
   has at least two trains, or, for change_of_trains, when `max_handovers` > 0.

If TripleTrail's cost matrix can't be combined with `pgr:vehicle`, Builder 1's spike is the
fallback: one one-to-many Dijkstra call per node (about 40 calls per configuration). Either
way the search is replaced by tripletrail#947 when it ships, behind the same protocol.

### Contract changes (architect, one PR before the lanes start)
- `Facility` {`iri` | None, `label`, `uopid`, `place`: `PlaceRef` | None,
  `kinds`: list[`FacilityKind`], `gauges`: list[str], `source`: curated | user}.
- `JourneyRequest.facilities`: list[`Facility`] (user additions).
- `JourneyOptions.handover_at_stations`: bool = True.
- `Handover` gains `from_train`, `to_train`, `facility`: str | None and `cost_km`.
- `Leg.train` already names the train, and `Plan.handovers` already exists.
- `GET /api/facilities`.

### Segments carry what the driver analysis (0.4.0) needs
From 0.3.0 on, each `Segment` carries `sections` (the IRIs of the sections of line it runs
over), `line_ids` (national line numbers) and `im` (infrastructure manager code), so a driver
cover can be computed from a plan without another network call. This is filled in by the
Reporter in the 0.3.0 leg reporting work.

## Consequences
- A journey with C configurations costs C cost-matrix calls, plus one route and one report per
  leg of each kept plan, plus the normal tiered search per train. With 2 to 3 trains and 40
  candidates, that stays within the request timeout on PROD. Builder 1's spike measures it,
  and the candidate cap is lowered if it doesn't.
- Handover costs are rough weights. Real timings belong to a later release, if users ask.
- Curated facility data needs looking after. It is small, public and replaced by RINF when ERA
  publishes it.
- Nothing about a staged plan is stored server-side, and user facilities follow ADR 0007.
