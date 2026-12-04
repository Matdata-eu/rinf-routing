# 0005. One rule file in compat: with rr: annotations; planner evaluator only as a stopgap

**Status:** Accepted (2026-12-04)

## Context
Two rule vocabularies exist: RINF Atlas's `atlas:` (29 characteristics, evaluated in Python)
and TripleTrail's `compat:` (about a dozen, executed by the engine). Two files drift.

## Decision
- `rules/rules.ttl` is the single rule source, written in TripleTrail's `compat:` vocabulary and
  annotated with `rr:` (category, derogable, scope, mitigation, messages, group).
- The planner installs it into a named graph of the `routing` dataset at start.
- Rules TripleTrail cannot execute yet (atlas:requires, option/matches/maybe, implied and
  "without" values, linked tunnel classes, braking distance, noneFrom, section fallback) are
  evaluated by the evaluator ported from RINF Atlas, reading the same file, on the tracks of a
  candidate route only.
- Missing compat: constructs are proposed to TripleTrail (gap 4), with Mathias's agreement.
- Every message is a template in the file (`sh:message`, `rr:messageWhenMissing`), never in code.

## Consequences
A new rule is a Turtle change plus a test. RINF Atlas can later read the same file.

## Alternatives
Keep the atlas: shape and evaluate everything in Python: loses engine-side filtering, so routing
could not exclude incompatible edges.
