# 0009. Hybrid micro and section-of-line network with derived border links

**Status:** Accepted with changes (2026-12-04), after phase 0 spike 1 on full PROD (issue #15).

## Context
Only Norway and Lithuania publish micro topology in the PROD export of 2026-10-31. National
section-of-line networks are not joined at borders: 16 % of random EU pairs connect. Early samples
of Norway's micro topology, before the spike, gave 16 % of pairs without reversing and 89 % with
it; the spike's numbers below replace them.

## Decision
- One named network `rr:net-hybrid`: TripleTrail's era-micro profile where an infrastructure
  manager publishes era:LinearElement and era:NetRelation, era-sol elsewhere, joined by
  connector edges at operational points and by border links.
- Cross-border navigability is usually missing from the data, so border links are inferred
  after each sync: same UOPID in two graphs, else two border points within 300 m (Routebook's
  rule), else the nearest snapping points of the two networks at a border point. Stored as
  `rr:BorderLink` in a derived graph and shown as derived on every plan.
- A graph uses micro topology only when it passes a quality gate after each sync: its share of
  routable pairs on micro topology is at least its share on the section-of-line level. Otherwise
  the graph falls back to era-sol. On PROD this keeps Norway on micro (98 % against 47 %) and
  puts Lithuania on sections of line (17 % against 100 %).
- Graphs whose linear elements no operational point is placed on (3035, 3782, 3787 on PROD,
  each under 60 elements) stay on era-sol.
- Reversal allowed only on elements an operational point is placed on, and only on elements up
  to 2 km long (a starting value, tuned in phase 1), with a cost for the train length and a time penalty. Area references of
  operational points include elements up to 41.6 km, so without the length cap a train could
  turn on open line.
- Cost is length times a factor per track type (main tracks first).
- Edge columns: the track behind the edge (rule focus node), country, infrastructure manager,
  network level, line speed.
- Every plan states the network level of each segment.

## Engine constraint found by QA (2026-12-04)
TripleTrail 0.3.4's rule filter (pgr:vehicle) reads the default graph or one pgr:data_graph.
With tracks in per-IM named graphs and no union default graph it silently filters nothing, or
finds no route; with `--union-default-graph` it refuses `pgr:vehicle` queries (spike #37).
Superseded by ADR 0013: routing runs on a materialised network in its own `net-{env}` dataset.

## Spike 1 results on full PROD (2026-12-04)
Export of 2026-12-04: 108 graphs, 42.9 M triples, 7.6 GB of N-Triples, exported in about
20 min. Loading into TripleTrail 0.3.4 took 206 s for a 2 GB store. Pairs are drawn with seed
20261204: 200 EU-wide pairs of operational points, 100 pairs inside each graph.

| Network | Edges | Vertices | Largest component | Build | EU pairs routable | Cross-graph pairs routable |
|---|---|---|---|---|---|---|
| sol | 76,346 | 60,238 | 19,152 | 1.0 s | 15.5 % | 1.2 % |
| sol+links | 83,710 | 61,905 | 57,005 | 0.8 s | 87.5 % | 85.4 % |
| hybrid | 154,102 | 87,791 | 19,152 | 1.3 s | 17.5 % | 1.8 % |
| hybrid+links | 161,466 | 89,474 | 70,051 | 1.3 s | 86.5 % | 83.9 % |

Micro topology, pairs inside the graph:

| Graph | Points placed | No reversal | Reversal at operational points | Reversal anywhere | Section of line |
|---|---|---|---|---|---|
| 0076 Norway | 734 | 83 % | 95 % | 95 % | 47 % |
| 1224 Lithuania | 178 | 16 % | 23 % | 23 % | 100 % |

What this confirms or changes:
- Border links are what join Europe: 15.5 % to 87.5 % of EU pairs. All of them come from the
  UOPID rule, 204 links between distinct operational points of two graphs (another 3,478 join
  the same operational point IRI published in two graphs, 3,257 of them Switzerland's 0085 and
  3915). The 300 m border-point rule and the dead-end rule add no link on PROD: of the 377
  border points left unmatched, 328 have no geometry (Finland 164, EU-prefixed 70, Poland 66).
  The rules stay, since they cost nothing and other exports may need them.
- Reversal restricted to operational points connects as well as reversal anywhere, so the
  restriction stays, with the length cap above.
- Lithuania's micro topology connects far worse than its sections of line, with a navigability
  profile like Norway's (two thirds Both, one third None). Hence the quality gate.
- One TripleTrail network is fast enough: the whole hybrid network builds in 1.3 s and a
  reachability query takes 2 to 6 ms. Joining three networks in the planner is not needed.
- Graphs with section-of-line pairs below 50 % routable even with links: 0081 (42 %), 3023
  (28 %) and 0064 (52 %). They are data gaps to report, not network rules.
- TripleTrail 0.3.4 stalls on the operational-point-to-element query when a UNION with an
  rdf:rest* path sits inside GRAPH ?g with a FILTER on ?g; one GRAPH block per branch with
  VALUES runs in 0.2 s (`spikes/network/queries/micro-op-elements.rq`).

Reproduce: `TT_BIN=<tripletrail> ENV=prod ./spikes/network/run.sh`.

## Still open
The reversal cost and the track-type factors (phase 1, with real journeys).

## Alternatives
Section of line only: loses track-exact answers where they exist. Micro only: two countries.
