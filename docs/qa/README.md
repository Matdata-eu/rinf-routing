# Quality and acceptance

How RINF Routing is tested, what has to pass before a pull request merges, and what QA checks
every night on the running product. Owner: the QA role (`planning/agents/04-qa.md`).

The product question is "can I move this train, or this cargo, from A to B, and if not, why
not?". Every layer of testing below exists to keep that answer **correct, explained and fast**.

## What we protect, in order

1. **The outcome level is right.** A plan shown as A (compatible) that is not, or a plan shown
   as E (not compatible) that is, is the worst defect this product can have. A wrong level
   blocks a release.
2. **Every no is explained.** No plan and no failed rule without a sentence that names the
   rule, both values, the place and the vehicle that sets the train's value.
3. **The honest data story.** "Not yet available", "not applicable" and "the train has no
   value" are never shown as a pass or as a fail.
4. **Fast enough to explore.** A journey with a known train under 2 s, a staged journey under
   5 s, on the production data set.
5. **User data stays with the user.** Drivers, vehicles and trains are never stored or logged
   server-side and never travel in a share link unless the plan says so.

## Test layers

| Layer | Where | Runs | Data | Gate |
|---|---|---|---|---|
| Rule tests | `rules/tests/` (architect's layout) | every PR | tiny Turtle per rule | required |
| Planner unit tests | `planner/tests/` | every PR | in-memory, no TripleTrail | required |
| Scenario files | `tests/acceptance/test_scenario_files.py` | every PR | none | required |
| Fixture scenarios | `tests/acceptance/` with `RR_DATA=fixture` | every PR | Fixtureland in TripleTrail | required from M1 |
| Browser tests | `web/e2e/` (Playwright) | every PR | Fixtureland | required from M1 |
| Real-data scenarios | `tests/acceptance/` with `RR_DATA=rinf-prod` | nightly | PROD and UAT RINF | QA reports, does not gate a PR |
| Exploratory QA | `planning/agents/04-qa.md` | nightly | PROD on staging | issues in Inbox |
| Load test | `tests/load/` | before a release | PROD | release gate from M5 |

### Rule tests

The rule file is data, so every rule gets data tests: for each rule, one Turtle track and one
vehicle per result (pass, fail, unknown, not checked), plus the rule's message rendered with
both values. A new rule without its four cases fails CI. The test also checks each rule has a
category, a derogable flag, a scope, a message template and a mitigation, because the outcome
level and the suggestions are computed from them.

### Fixture scenarios: Fixtureland

`tests/fixtures/fixtureland/` is a 13-point synthetic network with one known answer per
outcome level, a detour that beats the shortest route, two places that are not connected, and
a miniature of the ERA grain train (1520 mm, transload, 1435 mm). It loads in a second and
needs nothing from ERA, so it runs on every pull request. It was checked against TripleTrail
0.3.4's own vehicle filter (see its README).

### Acceptance scenarios

`tests/acceptance/scenarios/` holds one YAML file per user-visible promise, grouped by data:

- `fixture/FX-01..13`: the five levels, the reference route, not electrified, the vehicle
  matrix, "not connected", "cut by gauge", transloading, share links and driver cover.
- `rinf/RINF-01..06`: the milestone demos on real data: Oslo S to Bergen (micro topology),
  Antwerp to Milan (sections of line, three borders), the ERA grain train, explained no-route
  answers in Lithuania, plausible reversal in Norway, and the same journeys on UAT.

Each scenario names its milestone (M1 to M5 from the plan). The runner marks scenarios of a
milestone not yet reached as expected failures, so the dashboard shows progress towards the
next milestone without turning CI red. When the PM declares a milestone reached, its
scenarios become required (the repository variable `RR_MILESTONE`, e.g. `M1,M2`, read by
`acceptance.yml` and `staging.yml`).

Only `tests/acceptance/adapter.py` knows the shape of `POST /api/journeys`; when the planner's
models change, that file changes and the scenarios do not.

Expectations on real data are ranges (a length between 460 and 500 km, a level in A or B),
tightened after the first green run. A range that has to widen is a finding: QA says why in
the PR that widens it.

### Browser tests

Playwright, as in RINF Atlas: desktop at 1440 px and phone at 390 px, against the compose
stack with Fixtureland loaded. One test per journey of `planning/agents/04-qa.md` once it passes by hand,
with an axe accessibility check on each screen and a fail on any console error.

### Performance budgets

| Operation | Budget | Measured in |
|---|---|---|
| Journey, known train, PROD | 2 s | RINF-01, RINF-02 |
| Journey, new train (filter not cached) | 5 s | nightly, first call of the run |
| Staged journey with one handover | 10 s | RINF-03 |
| No-route diagnosis | 3 s | RINF-04 |
| EU section view for one train | 1 s | nightly |

Budgets are steady state. Each scenario with `max_seconds` first sends untimed warm-up
requests (`RR_WARMUPS`, default 2, 6 on staging), each on a new connection so that they reach
every planner worker: each worker keeps its own cache (#365). The end of the pytest output lists each timed scenario's cold time, its warm wall time
(the budget, measured at the runner), the planner's own `timings_ms.total` and the answer's size,
also in the JUnit XML as `cold_seconds`, `warm_seconds`, `planner_seconds` and `response_kb`. A
warm time far above the planner's points at the network, nginx or the answer's size. On staging the runner reaches
the planner through an SSH tunnel that no user goes through (#371), so there the budget gates on
the same request timed by curl on the server (`RR_SERVER_TIME_CMD`, the `server` column);
elsewhere it gates on the warm wall time.

A budget missed twice in a row is an issue with the label `perf`.

## Definition of done (what QA checks on a closed issue)

- Each acceptance criterion holds on the running build, not only in the code.
- A user-visible change has a scenario or a browser test that would have caught its absence.
- Findings read as sentences; nothing in the UI says "compatible" for level B.
- No new console errors, no new unexplained empty state.

## Where things run

- **Every PR**: lint, unit, rule and scenario-file tests, then the compose stack with
  Fixtureland and the fixture scenarios and browser tests.
- **Nightly and on demand**: `staging.yml` rents a Hetzner server with a persistent data volume,
  starts the stack at the commit under test, waits for the PROD and UAT sync (about 6 GB in
  TripleTrail), runs the real-data scenarios for `rinf-prod` and `rinf-uat` through an SSH
  tunnel, and deletes the server (ADR 0010). The exploratory run in
  `planning/agents/04-qa.md` uses the same workflow, started by hand.

## Reporting a defect

One issue per finding in the right repository, in Inbox, with **Steps, Expected, Actual,
Evidence** (screenshot, request and response), **Severity** (wrong answer / blocks a journey /
degrades / polish) and the scenario or journey it belongs to. A wrong outcome level is always
severity "wrong answer". Engine bugs go to TripleTrail with a reproduction on Fixtureland or
public RINF data. Every issue in a rinf repository is added to the "rinf apps" project board.
