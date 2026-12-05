# 0004. Four rule results, five outcome levels, five search tiers

**Status:** Accepted (2026-12-04). The classification of each rule is a separate review
(rules/rules.ttl) and stays open.

## Context
Mathias asked for five outcomes: compatible; no incompatibility but data missing; technically
compatible but operational rules not respected; not technically compatible but exceptional
transport may be possible; not compatible.

## Decision
- One rule on one element and one train returns `pass`, `fail`, `unknown` (infrastructure has
  no value), `not_checked` (train has no value) or `not_applicable` (the rule does not concern
  this train). `not_applicable` never lowers a level.
- A rule is `not_applicable` when its `rr:scope` selects no vehicle of the train (for example
  the pantograph and contact wire rules on a train with no raised pantograph), or when the train
  declares the rule's `compat:noneValue` among its values (it can run on its own whatever the
  track states). A diesel vehicle therefore declares energy supply "not electrified"
  (contact-line-systems/40), and a bi-mode one declares /40 next to its electric systems; the
  vehicle editor sets it from a traction-type choice, and the energy rule is then
  `not_applicable` everywhere. The Router leaves such a rule out of the request's rule graph, so
  TripleTrail's handling of a list that mixes the none value with other values (it drops the
  none value and compares the rest) never applies: a bi-mode train on a track stating /40 is
  `not_applicable`, not `fail`. An electric-only train on such a track still fails. Leaving the
  value empty stays `not_checked` (level B at best), because the app cannot tell a diesel
  vehicle from an incomplete one.
- A rule may declare that a missing infrastructure value means not applicable, when RINF only
  requires the value on part of the network (`rr:whenMissing rr:NotApplicable`; the TEN-T
  freight train length, rinf-atlas#161). A rule is also `not_applicable` when the train's
  value for an input names the rule's `rr:notApplicableWhen` value (a passenger train and the
  freight train length).
- A track (or its contact line) that states `era:notApplicable` for the property a rule reads
  makes the rule `not_applicable` there: RINF's own statement, not missing data. An
  `rr:impliedValue` for that case wins (architect, rinf-atlas#212).
- Each rule is classified `technical` or `operational`, and technical rules `derogable` or not.
- Levels, first that applies wins: **E** non-derogable technical fail; **D** derogable technical
  fail; **C** operational fail; **B** unknown or not checked; **A** all pass.
- Aggregation: a route takes the worst level of its segments, a journey the worst of its legs;
  a section of line (where the route picks no track) takes the best of its running tracks.
- Search tiers 1 to 5 leave out edges worse than A, B, C, D, and nothing.
- `planner/rinf_routing/levels.py` is the only code that computes a level. The web never
  computes one.
- A level never hides the others: a plan lists all findings, not only those that set its level.

## Consequences
Every level is explainable by the findings that produced it. Changing a rule's class changes
results without code.

## Alternatives
Hard-coded levels per rule: rejected, the classification differs per infrastructure manager.
