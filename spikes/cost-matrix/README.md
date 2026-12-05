# Spike #201: cost matrix under a vehicle profile

Staged journeys (ADR 0015) need the cost between every pair of candidate handover points for
one train. Item B1 asks whether TripleTrail 0.3.4 can give that as a single
`pgr_dijkstraCostMatrix` call under the train's vehicle profile and a tier's rule graph, and how
long it takes for 40 points on PROD.

## How to run

On a built `net-{env}` (the planner's network build):

```sh
python spikes/cost-matrix/spike.py --url http://127.0.0.1:7878 --token "$TOKEN" --env prod -n 40
# options: --tier 2 --energy AC25 --country <IRI> --seed 201 --repeat 3 --date 2026-12-05
```

It prints JSON:

- `matrix_unfiltered`: the matrix with no filter (tier 5).
- `profile`: the time to write or reuse the train's vehicle profile.
- `matrix_filtered`: the matrix under the profile and the tier's rules, cold and then warm, with the number of pairs that have a route.
- `one_to_many_*`: the fallback, one `pgr_dijkstraCost` query per point, run in sequence and in parallel.
- `agree`: whether the fallback gives the same costs as the matrix.

## The call

With TripleTrail 0.3.4, the matrix takes the points twice: once as start vertices and once as end vertices. Every listed vertex is repeated in one `pgr:start_vid` and one `pgr:end_vid`. Then come the output variables:

```sparql
[] pgr:function pgr:pgr_dijkstraCostMatrix ; pgr:network <net> ; pgr:directed true ;
   pgr:start_vid "a", "b", "c" ; pgr:end_vid "a", "b", "c" ;
   pgr:vehicle <urn:rr:profile:…> ; pgr:rules <…/graph/rules> ; pgr:focus "c_track" ;
   pgr:start_vid ?s ; pgr:end_vid ?t ; pgr:agg_cost ?c .
```

The filter works on the matrix the same way it does on `pgr_KSP`. Pairs with no route under the rules are absent from the result, not returned with -1.

The points are sampled from the vertices of the dated network. A section-of-line vertex is the operational point itself, and a micro vertex is `<op>#dep`. A real handover matrix would start from `#dep` and end at `#arr`. This spike uses one vertex per point, which is enough to measure timing.

## Results

Fixtureland (14 points, local TripleTrail 0.3.4, tier 2, 1435 mm AC 25 kV train):

| | s |
|---|---|
| matrix, unfiltered | 0.003 (84 pairs) |
| matrix, filtered, cold / warm | 0.004 / 0.001 (56 of 182 pairs) |
| one-to-many, sequential / parallel | 0.011 / 0.012 |

The matrix and the fallback agree.

PROD (40 points): to be measured on the PROD instance.
