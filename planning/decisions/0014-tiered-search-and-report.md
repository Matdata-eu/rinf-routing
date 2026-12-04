# 0014. Tiered search with generated rule graphs; segments from per-edge findings

**Status:** Accepted (2026-12-04). Design for #24 (report) and #25 (tiered search, journeys).

## Context
ADR 0004 defines five tiers and five levels; ADR 0006 the Router and Reporter seam; ADR 0013 the
`net-{env}` datasets. TripleTrail's vehicle filter is boolean per edge: a rule passes or the edge
is left out, and a missing value passes unless the rule says `compat:whenMissing compat:Fail`.

## Decision

### Tier rule graphs
`network/tiers.py` derives one rule graph per tier from `rules/rules.ttl` at each network build
and writes it into `net-{env}` next to the main rules graph (`rule_data.RULES_GRAPH`, i.e.
`http://w3id.org/rinf-routing/graph/rules`). Tier 2 reuses that graph; tiers 1, 3 and 4 get
`<RULES_GRAPH>/tier-1`, `/tier-3` and `/tier-4`; `tiers.graph(tier)` returns the name
(`None` for tier 5):

| Tier | Rules in the graph | Missing infrastructure value |
|---|---|---|
| 1 | all | `compat:whenMissing compat:Fail` added to every rule (unknown leaves the edge out) |
| 2 | all (the main rules graph) | as written (unknown passes) |
| 3 | technical only | as written |
| 4 | technical, `rr:derogable false` only | as written |
| 5 | none: no `pgr:vehicle` | — |

`not_checked` (the train has no value) cannot be filtered per edge: it is the same on every
edge, so it never changes the route, only the level (B at best), which the Reporter computes.
`not_applicable` rules are left out of a request's rule graph by the Router (the train
declares the noneValue only, or the rule's scope selects no vehicle).

### Search (`journeys/search.py`)
- The five tiers run **concurrently** (`asyncio.gather`), each a Router call asking for k = 3
  routes (`pgr_KSP`). Tier 5 always runs: its first route is the reference shortest route.
- **Signature** of a candidate: the ordered list of operational points it passes, where a run
  of micro edges inside one operational point collapses to that point. Two candidates with the
  same signature differ only inside stations: keep the shorter, drop the other.
- **Report** every distinct candidate (below), then rank by level (A first), handovers, length,
  then tier. Return up to `max_plans` (default 5), always including the tier 5 reference, marked
  `is_shortest`, even when it is level E.
- `diagnosis_available` is true when no plan reaches the level the options accept.
- Budget: under 2 s for a known train on PROD (#25's criterion). Measure tiers and reports in
  `timings_ms`; if the budget fails, drop to k = 2 before changing the design.

### Report (`journeys/report.py`, using the `Reporter`)
- The Reporter returns every rule result per route element: per track on micro edges, and per
  running track of the section on section-of-line edges.
- **Section of line:** take the track with the best level (`levels.best_of`), use its findings,
  and append " (at least one track of this section)" to their message (an `rr:` template suffix,
  not code-side wording, when the rules port adds one).
- **Segments:** walk the edges in order; a segment's key is the network level plus the set of
  non-pass findings `(rule, result, infra_value)`. Consecutive edges with the same key merge;
  `from_km`/`to_km` add up the edge lengths; `elements` collects the element IRIs.
- `Segment.findings` holds only non-pass results (fail, unknown, not_checked). Every rule with
  both values is for `/api/journeys/explain`.
- Levels: segment = `level_of(findings)`; leg = `worst_of(segments)`; plan = `worst_of(legs)`.
- `finding_counts` counts segments per level.

## Consequences
Three extra rule graphs per environment (tier 2 reuses the main one); the filtered-network cache in TripleTrail keys on rule
graph and vehicle, so a known train costs one cached filter per tier. ADR 0004's "five filter
runs per train" stays until TripleTrail grades edges (gap 5), which would replace the tier
graphs by one call.

## Alternatives
Sequential tiers that stop early: fewer calls, but slower in the common case where the
strict tiers find nothing on fragmented data.
