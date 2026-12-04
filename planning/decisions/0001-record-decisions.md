# 0001. Record decisions as ADRs in this repository

**Status:** Accepted (2026-12-04)

## Context
Several agent threads (PM, architect, three builders, reviewer, QA) work on RINF Routing in
parallel. Choices made implicitly in one PR get contradicted in the next unless they are
written down where every thread reads them. tripletrail-enterprise keeps its decision records
in a private repository because they carry customer and pricing context; RINF Routing is a
public MIT project with no such context.

## Decision
Decisions live in `planning/decisions/` of this repository, next to the roadmap. The architect writes them; anyone may
propose one in a PR. The plan ("Railway routing application: plan", 2026-12-04, `docs/PLAN.md`) is
the source of the first decisions.

## Consequences
Builders cite an ADR in a PR when they follow a non-obvious choice. A PR that contradicts an
ADR is sent back, or comes with a new ADR that supersedes it.

## Alternatives
Decisions in tripletrail-enterprise/planning/decisions: private, so contributors to a public
app could not read them.
