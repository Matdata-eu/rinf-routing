# Vehicle cache spike (issue #37)

What a request-scoped vehicle does to TripleTrail's filter caches, so the Router knows how to
pass a train that exists only in the user's browser until Matdata-eu/tripletrail#942 ships.
The write-up and the recommendation are in
[ADR 0013](../../planning/decisions/0013-routing-datasets.md) (by the architect, from these findings).

## Run

```sh
pip install httpx
TT_BIN=/path/to/tripletrail ./spikes/vehicle-cache/run.sh   # TripleTrail 0.3.4 binary
```

`run.sh` starts TripleTrail twice on a scratch on-disk store: once with
`--union-default-graph` (as `docker-compose.yml` runs `prod` and `uat`), to check whether
`pgr:vehicle` is accepted there, and once without it for the measurements. `spike.py` builds a
synthetic grid (`--grid 150`: 22,500 operational points, 44,700 sections of line with one track
each; 2 % broad gauge, 10 % not electrified, 15 % DC 3 kV, the rest AC 25 kV, seed 37), loads the
two rules of `rules/rules.ttl` (gauge, power supply) into a named graph, and routes corner to
corner with `pgr_dijkstraCost`, `pgr:vehicle`, `pgr:rules` and `pgr:focus "c_track"` on a named
network. Every step's time is in `out/grid150.json`.

## Results (TripleTrail 0.3.4, on-disk store, 4 vCPU cloud container, 4 December 2026)

| Step | Route time |
|---|---|
| Stored vehicle, first journey (filter built) | 343 ms |
| Same vehicle again (filter cached) | 1.2 ms |
| Same vehicle after a write to an unrelated graph and predicate | 327 ms: the cache was dropped |
| Stopgap: insert a temporary vehicle, route, delete (new IRI each time, 5 runs) | insert 1.4 to 8.5 ms, route 298 to 333 ms, delete 5.4 to 9.3 ms |
| The same, reusing one IRI | route 302 to 388 ms: no gain, the delete dropped the cache |
| Two concurrent users, each 5 insert/route/delete cycles | 366 to 458 ms per route, no errors, consistent costs |
| Content-addressed IRI: first journey | 329 ms |
| Second journey in the same request | 2.3 ms |
| Next request restates the same triples (`INSERT DATA` of what is there) | insert 1.1 ms, route 1.1 ms: restating is not a write |
| Another vehicle routed meanwhile, then this one again | 1.1 ms: filters of several vehicles coexist |
| After another user's new train was written | 341 ms: any real write drops every filter |

Findings beyond the numbers:

1. **`pgr:vehicle` is refused with `--union-default-graph`**: `400 pgr: pgr:shapes or pgr:vehicle
   is not available with access to only some graphs`, on an in-memory and an on-disk dataset
   (`tripletrail-pgr/src/service.rs`, `unscoped`: any query dataset counts as "some graphs").
   A `FROM` clause would do the same. So the vehicle, the network's edge query and the track
   values must all be in the default graph of a dataset served without that flag.
2. **A vehicle in a named graph is silently not read** (without the union flag): it has no
   values, no rule is checked, and the route is the unfiltered one (2,478 km of cost where the same DC train stored in the default graph has no route at
   all). The Router must never rely on that failing loudly.
3. `pgr:networkInfo`'s `pgr:filters` stayed 0 throughout with `pgr:vehicle`, so the cache was
   observed through times only.
4. Inserting and deleting take a few milliseconds; the cost is the filter build that every real
   write forces on the next query of every vehicle (about 7 µs per focus node here, with two
   rules).
