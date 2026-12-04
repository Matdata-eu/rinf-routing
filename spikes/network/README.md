# Network spikes

Phase 0 spikes for the network and routing lane. Re-runnable scripts; the numbers they produce
are written up in [ADR 0009](../../planning/decisions/0009-hybrid-network.md) and
[docs/architecture.md](../../docs/architecture.md). Nothing here is production code: the router
moves the queries it keeps into `planner/rinf_routing/network/queries/`.

| Issue | Question | Script |
|---|---|---|
| #15 | How well does a hybrid network connect Europe, with which links and which reversal rule? | `links.py`, `connectivity.py` |
| #16 | Which track is behind a micro element (the rules' focus node)? | `track_behind_edge.py`, `queries/track-behind-element.rq` |

## Run

```sh
pip install httpx pytest rdflib
TT_BIN=/path/to/tripletrail ENV=prod ./spikes/network/run.sh   # export, load, measure (outputs in spikes/network/out/)
pytest spikes/network                                         # link rules, no server needed
```

`run.sh` exports every provider graph of ERA's `rinf-plus` repository (`era_export.py`, about
7.5 GB of N-Triples for PROD), bulk-loads them into an on-disk TripleTrail store, serves it with
`--union-default-graph`, then runs the three scripts. Each script also runs on its own against
any TripleTrail dataset holding RINF graphs (`--tt`, `--dataset`, `--token`).

Pairs of places are drawn with a fixed seed (`--seed`), so a second run gives the same numbers.

## The networks measured

All networks share one vertex naming, so links and pairs work on each of them
(`networks.py`):

| Vertex | Meaning |
|---|---|
| `<element>#fwd`, `<element>#bwd` | A micro element travelled from its origin to its end, or back (TripleTrail's era-micro profile) |
| `<op>#dep`, `<op>#arr` | Start or end of a route at an operational point on micro topology. Departure arcs only leave and arrival arcs only enter, so a route never jumps between two elements through the point |
| `<op>` | An operational point on the section-of-line level |

| Network | Edge blocks (`queries/`) |
|---|---|
| `sol` | `sol-tracks`: one edge per running track of every section of line, all graphs |
| `sol+links` | `sol` plus the derived links |
| `micro-rev-none`, `-op`, `-all` | `micro-ab`, `micro-ba`, `micro-op-attach`, and no reversal, reversal on elements of an operational point (`micro-reverse-op`), or on every element (`micro-reverse-all`) |
| `hybrid` | `micro-rev-op` in graphs with micro topology, `sol-tracks` in the others |
| `hybrid+links` | `hybrid` plus the derived links |

## Links between networks

`links.py` derives them in this order, marks each one derived, assumes navigability both ways,
and writes them to the graph `http://w3id.org/rinf-routing/graph/links` as `rr:BorderLink`
with one `rr:LinkArc` per direction and vertex scheme:

1. **uopid**: the same UOPID in two graphs;
2. **border**: two border points (op type 90 or 140) of different graphs within 300 m;
3. **dead-end**: an element end on micro topology with no navigable relation, within 300 m of an
   operational point of another graph that has no link yet.

Border points left without a partner are listed as unmatched in `out/<env>/links.json`.

## Fixtures

`fixtures/mini-*.ttl` is a three-graph network small enough to check by hand: a micro graph
with a branch that needs a reversal, a section-of-line graph sharing a UOPID with it, and a
third graph whose border point is 120 m from the second's. Load each into graph
`http://data.europa.eu/949/graph/900N` to try the scripts without ERA data.
`fixtures/tracks.ttl` has one micro element per track case of ADR 0012, shaped as Norway and
Lithuania publish them; `test_track_behind_edge.py` runs the query on it with rdflib.
`track_behind_edge.py --fixture <file>` writes a sample of real elements per category from a
loaded copy.
