# 0001: Record decisions

Status: Accepted (2026-12-04)

## Context
Several agent threads and Mathias shape RINF Routing. Choices made in issues and pull requests
get lost, and the plan (`docs/PLAN.md`) holds proposals, not decisions.

## Decision
Decisions that shape more than one issue are recorded here as `NNNN-<slug>.md` with Context,
Decision, Consequences and Alternatives. A record that changes user-facing behaviour, the rule
classification or the split between the app and TripleTrail is *Proposed* until Mathias accepts
it. The Architect writes most records; anyone may propose one in a pull request.

## Consequences
The plan stays a snapshot. Where a decision record and the plan differ, the record wins.
