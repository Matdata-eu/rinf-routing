# 0013. Route on a materialised network in its own dataset; cache vehicle profiles by content

**Status:** Accepted (2026-12-04), including the vehicle-profile cache (part 2), which Mathias
approved on 2026-12-04. Supersedes the `--union-default-graph` note in ADR 0009. Issue #44.

## Context
Spike #37 on TripleTrail 0.3.4 found that no setup lets the vehicle filter work on data split
over named graphs (tripletrail#949):
- With `--union-default-graph`, every query with `pgr:vehicle` or `pgr:shapes` is refused
  (400 "not available with access to only some graphs").
- Without it, the filter reads the default graph or one `pgr:data_graph`. RINF is one named
  graph per infrastructure manager, so a vehicle and tracks in named graphs are ignored and the
  route comes back unfiltered, with no error.
- Any write to a dataset drops every cached vehicle filter of that dataset, so a per-request
  vehicle write costs a full filter run for each tier (tripletrail#942 would remove the write).

The map, facets, search and OGC API need the union default graph; routing needs one graph.

## Decision

### 1. Two datasets per environment
| Dataset | Flag | Holds | Used by |
|---|---|---|---|
| `prod`, `uat` | `--union-default-graph` | The worker's named graphs, unchanged | Tiles, search, OGC API, describe, every planner SELECT/CONSTRUCT |
| `net-prod`, `net-uat` | none | **Default graph:** the routing subgraph of that environment plus vehicle profiles | `rail:route` with `pgr:vehicle`, `rail:reachable`, cost matrices |

- The **routing subgraph** is built by `planner/rinf_routing/network/`: CONSTRUCT queries
  (`network/queries/materialise-*.rq`) over the union of `prod`/`uat` that copy what the network
  profiles and the rules read (operational points, sections of line, tracks, linear elements,
  net relations and references, border links, and every `compat:edgePath` in `rules/rules.ttl`),
  then one Graph Store PUT into the default graph of `net-{env}`. The rules graph is loaded into
  `net-{env}` too, as a named graph (`pgr:rules` reads it by name).
- It is rebuilt when the environment's data version changes (the worker's sync), and atomically:
  build into a named graph, then move it to default in one update. The planner records the
  source data version in `routing` and refuses to route on a stale network (503, "network
  rebuilding") only when none exists yet.
- The planner never writes `prod` or `uat`. The web reaches only `prod`/`uat` tiles and search
  (nginx, unchanged); `net-*` is not exposed.
- Edge queries run against `net-{env}`'s default graph, so `pgr:data_graph` is not needed.

### 2. Vehicle profiles
- The planner writes a train's **combined technical values only** (no label, no ids, no
  vehicle names, no driver data) as a node `urn:rr:profile:<sha256 of the canonical values>`
  into the default graph of `net-{env}`, after an ASK shows it is absent. The same train in a
  later request reuses the node and TripleTrail's cached filters, with no write.
- Example vehicles and ERATV types the app ships are written at network build time.
- Profiles not used for 30 days are deleted at the next network rebuild (one write, which the
  rebuild causes anyway).
- Both go away when tripletrail#942 (vehicle values in the query) ships: the Router passes the
  values in the query and writes nothing. The code lives in `engine/stopgap/profiles.py`.

## Consequences
- Disk: `net-{env}` holds a subset of RINF, well under the full 41 M triples; measured on
  staging when ADR 0010 is settled.
- A network rebuild takes seconds to minutes; routing keeps using the previous network meanwhile.
- One TripleTrail serves all four datasets; with an external RINF Atlas TripleTrail
  (`RR_TRIPLETRAIL_URL`), the `net-*` datasets must be added to it.
- Fixtureland loads into `prod` as named graphs, exactly like RINF, so FX-06 tests the real path.
- `net-{env}` is not only a copy of RINF: the build also writes the rules' implied values where
  RINF states none (#126), such as `era:energySupplySystem` "not electrified" on a contact line
  whose type says so. They are recorded in the named graph
  `http://w3id.org/rinf-routing/graph/derived` as well; see "Derived facts" in
  docs/architecture.md. Stopgap until TripleTrail reads `rr:impliedValue` (tripletrail#979).

## Alternatives
- `pgr:data_graph` on one of the existing named graphs: RINF has one graph per IM, and a journey
  crosses several.
- Ask the worker to also write a merged default graph: changes RINF Atlas's worker for this app.
- Wait for tripletrail#949: blocks the Router on an upstream change.
