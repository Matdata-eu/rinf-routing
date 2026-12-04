# 0013. A request's train is written to the routing dataset's default graph for that request only

**Status:** Proposed (2026-12-04). Measured by phase 0 spike 3 (issue #37). Replaced when
Matdata-eu/tripletrail#942 (vehicle values in the query) ships.

## Context
The Router filters the network with `pgr:vehicle` and `pgr:rules`, and TripleTrail 0.3.4 reads
the vehicle's values from the store. The train exists only in the user's browser (ADR 0007), so
the planner must write a node with the combined values (`POST /api/trains/combine`), route, and
delete it. Gap 3 of the plan asked what that does to TripleTrail's filter caches.

## Findings
`spikes/vehicle-cache/` (README there for every number), TripleTrail 0.3.4 on a synthetic grid of
44,700 sections of line with the gauge and power supply rules:

- A filter is built on the first route with a vehicle (about 330 ms here, about 7 µs per focus
  node) and cached per vehicle: the next route takes 1 to 2 ms. Filters of several vehicles
  coexist.
- **Any write to the dataset drops every cached filter**, also one to an unrelated graph with a
  predicate no rule reads. Inserting or deleting a vehicle takes 1 to 10 ms, but the next query of
  every vehicle then rebuilds its filter. An `INSERT DATA` that restates triples already there is
  not a write and drops nothing.
- Insert, route and delete with a new IRI per request costs one filter build per request
  (route about 300 ms here). Reusing the IRI gains nothing, since the delete drops the filter.
  Two concurrent users with different trains saw no errors and consistent results, at 370 to
  460 ms per route.
- **`pgr:vehicle` is refused on a dataset served with `--union-default-graph`** ("not available
  with access to only some graphs"), and a `FROM` clause would do the same. Without the flag,
  the vehicle, the edge query's data and the track values must be in the default graph.
- **A vehicle in a named graph is silently ignored**: no values, no rule checked, the unfiltered
  route comes back.

## Decision
- The Router's stopgap (`engine/stopgap/`, naming tripletrail#942) writes the combined train,
  values only (no label, no vehicle names), to the **default graph** of the dataset it routes on,
  under `urn:rinf-routing:train:<sha256 of the sorted values>`, with one `INSERT DATA` before the
  first route of a request.
- Every search of that request (all tiers, K shortest paths, alternatives) uses the same node,
  so the filter is built once per request and reused.
- The node is deleted when the request ends, in a `finally`, as ADR 0007 requires (nothing kept
  beyond the request). A content hash makes two concurrent requests with the same train share
  one node; the delete then happens only when the last of them ends (an in-process reference
  count per hash; with several planner workers, a delete that comes too early costs a rebuild,
  never a wrong result, as the other request re-inserts before each search).
- Before each search the Router checks the node is there (`ASK`), and re-inserts it if not: a
  missing node would silently route unfiltered.
- The dataset the Router queries runs **without** `--union-default-graph`, with RINF in its
  default graph. That changes `docker-compose.yml`, which serves `prod` and `uat` with the flag
  (its comment says rule filtering needs the flag; in 0.3.4 it is the opposite). How RINF gets
  into a default graph (the worker loads one named graph per infrastructure manager) is for the
  network lane and the architect; asking TripleTrail to accept `pgr:vehicle` under
  `--union-default-graph` is listed for the PM as a TripleTrail gap.

## Consequences
- Every request pays one filter build per train (about 0.3 s per 45,000 focus nodes with two
  rules; more with all rules and with micro topology), and every request's insert and delete
  make other users' next searches rebuild theirs. Fine for phase 1 and a few users; the reason
  to push tripletrail#942.
- The planner needs the update token on its read path until #942 ships.
- No user data stays in TripleTrail after a request (ADR 0007), except when the planner dies
  mid-request: a start-up sweep deletes every `urn:rinf-routing:train:` node.

## Alternatives
- Keep content-addressed trains across requests and sweep them after a few idle minutes: a
  repeated search of the same train would hit the cache (1 ms instead of 300 ms) as long as
  nobody else writes. Rejected for now: it stores user data beyond the request (ADR 0007), and
  with several users the cache is dropped by their writes anyway.
- Evaluate rules only in the planner and route without `pgr:vehicle`: loses engine-side
  filtering, so tiers could not leave out incompatible edges (ADR 0005).
- One dataset per request: far slower than a filter build.
