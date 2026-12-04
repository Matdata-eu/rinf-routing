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
  declares the rule's `compat:noneValue` as its only value. A diesel vehicle therefore declares
  energy supply "not electrified" (contact-line-systems/40); the vehicle editor sets it from a
  traction-type choice, and the energy rule is then `not_applicable` everywhere. Leaving the
  value empty stays `not_checked` (level B at best), because the app cannot tell a diesel
  vehicle from an incomplete one.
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
