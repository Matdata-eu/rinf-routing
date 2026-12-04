# 0012. The track behind a micro edge is the track whose net reference lists the element

**Status:** Proposed (2026-12-04). Measured by phase 0 spike 2 (issue #16) on ERA PROD.

## Context
On micro topology an edge of the routing graph is a move into an `era:LinearElement`
(TripleTrail's era-micro profile). The compatibility rules read track parameters (gauge,
energy supply, line category, ...), so each edge needs the `era:Track` that is its focus node.
RINF has no property from an element to its track: the link runs the other way, through the
track's net reference.

## Findings
Queried on ERA's PROD endpoint on 4 December 2026 (graphs 0076 Bane NOR and 1224 LTG Infra,
the two networks with micro topology). Queries: `spikes/network/queries/track-behind-element.rq`
and `spikes/network/track_behind_edge.py`, which rerun them on a local copy.

| | Norway (0076) | Lithuania (1224) |
|---|---|---|
| Linear elements | 7,759 | 5,683 |
| How a track references elements | `era:NetLinearReference` with `era:hasSequence` (an `rdf:List` of elements) and `era:startsAt`/`era:endsAt` offsets, for every track | Same |
| Elements with exactly one track | 7,051 (91 %) | 5,174 (91 %) |
| Elements with two or more tracks | 0 | 13 (11 with two, 2 with three) |
| Elements with no track | 708 (9 %) | 496 (9 %) |
| Parent link of a track | `era:isPartOf` on the track and `era:hasPart` on the parent | `era:hasPart` on the parent only |
| Tracks with no parent | 254 (228 sidings, 26 running tracks) | 0 |
| Elements whose one track is part of a section and a point | 72 | 0 (8 elements have a line track and a station track, the two-track case) |

Elements with tracks, by the kind of track: Norway 3,713 running tracks of an operational
point, 2,178 sidings, 622 running tracks of a section of line, 466 tracks without a parent
(mostly sidings); Lithuania 2,684, 2,223 and 272, plus the 8 with a line and a station track.

Elements without a track, by what surrounds them:

| | Norway | Lithuania |
|---|---|---|
| Navigable neighbours all on one track (a gap that track can fill) | 242 | 441 |
| Neighbours on several tracks (typically a switch between them) | 128 | 21 |
| No tracked neighbour | 338 (52 of them isolated stubs of 24 m on average) | 34 |
| Inside an operational point's area | 252 | 0 |

Other findings that change the queries:

- PROD has no `era:track` at all. Every query must reach a section's or a point's tracks
  through `era:hasPart` or `^era:isPartOf`; the spike's `sol-tracks.rq` does.
- Platform edges (754 in Norway) also reference elements through `era:hasSequence`, so the
  query must keep `?track a era:Track`.

## Decision (proposed)
1. The focus node of a micro edge into element E is the `era:Track` whose
   `era:netReference/era:hasSequence` list contains E. The planner materialises it as an edge
   column (`track`) of the micro network (ADR 0009: edge columns).
2. **Several tracks** (a track boundary inside the element): the edge carries all of them and
   each rule takes the worst result over them, since the train runs over each part.
3. **No track, and the navigable neighbours share one track**: the edge takes that track,
   flagged as *derived* in the finding ("track inferred from the neighbouring elements").
4. **No track otherwise**: the edge has no focus node; every track rule returns Unknown for it,
   and the plan says which elements lack a track (level B at worst, never a false A).
5. The parent (section of line or operational point) is read with `(^era:hasPart|era:isPartOf)`
   and only matters for parameters published on the parent; a missing parent changes nothing
   for track rules.

## Consequences
- The micro network query gains an `OPTIONAL` track column; elements with several tracks
  produce one row per track, which the planner groups by edge.
- 3 % of Norway's elements (242) and 8 % of Lithuania's (441) get a derived track, which must be shown
  as derived in the explanation.
- 466 Norwegian and 55 Lithuanian elements stay without a focus node: worth reporting to the
  infrastructure managers through the Datasets dialog.
- `spikes/network/fixtures/tracks.ttl` has one element per case, shaped as Norway and Lithuania
  publish them, and `spikes/network/test_track_behind_edge.py` runs the query on it with
  rdflib: the network lane's test for the track column starts from it.

## Alternatives
- Take the track from the section of line or operational point the element lies in: there is
  no direct element-to-section link, and a station has many tracks, so the choice would be a
  guess.
- Treat an element without a track as failing every rule: turns missing data into a level E
  and hides real routes.
