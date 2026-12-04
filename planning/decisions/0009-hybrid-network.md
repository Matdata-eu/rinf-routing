# 0009. Hybrid micro and section-of-line network with derived border links

**Status:** Proposed (2026-12-04). Confirmed or changed by phase 0 spike 1.

## Context
Only Norway and Lithuania publish micro topology in the PROD export of 2026-10-31. National
section-of-line networks are not joined at borders: 16 % of random EU pairs connect. On Norway's
micro topology 16 % of pairs connect without reversing and 89 % with it.

## Decision (proposed)
- One named network `rr:net-hybrid`: TripleTrail's era-micro profile where an infrastructure
  manager publishes era:LinearElement and era:NetRelation, era-sol elsewhere, joined by
  connector edges at operational points and by border links.
- Cross-border navigability is usually missing from the data, so border links are inferred
  after each sync: same UOPID in two graphs, else two border points within 300 m (Routebook's
  rule), else the nearest snapping points of the two networks at a border point. Stored as
  `rr:BorderLink` in a derived graph and shown as derived on every plan.
- Where a country publishes sections of line and operational points but no micro topology, the
  spike checks whether those elements are placed on a usable topology of their own (net
  elements or linear elements they reference) before falling back to the section-of-line graph.
- Reversal allowed only on elements inside an operational point, with a cost for the train
  length and a time penalty.
- Cost is length times a factor per track type (main tracks first).
- Edge columns: the track behind the edge (rule focus node), country, infrastructure manager,
  network level, line speed.
- Every plan states the network level of each segment.

## Engine constraint found by QA (2026-12-04)
TripleTrail 0.3.4's rule filter (pgr:vehicle) reads the default graph or one pgr:data_graph.
With tracks in per-IM named graphs and no union default graph it silently filters nothing, or
finds no route; with `--union-default-graph` it refuses `pgr:vehicle` queries (spike #37).
Superseded by ADR 0013: routing runs on a materialised network in its own `net-{env}` dataset.

## Open until the spike
The reversal cost, the track-type factors, whether the hybrid network is one TripleTrail
network or three joined in the planner, and the build time on full PROD.

## Alternatives
Section of line only: loses track-exact answers where they exist. Micro only: two countries.
