# RINF Routing roadmap

Status: derived from `docs/PLAN.md` (phases and milestones); the plan's decisions table was agreed
by Mathias on 2026-12-04. Weeks are effort, not dates; no start date is set.

Each release is one or two trackers on the [RINF apps board](https://github.com/orgs/Matdata-eu/projects/4).
P1 means the current release needs it, P2 the next one, P3 later.

## Now

### 0.1.0: route from A to B (plan phases 0 and 1, about 6 weeks)
Goal: a planner picks origin, destination and a train, and gets three to five plans with an
outcome level and a sentence for every finding.
- Tracker: Foundations (scaffold, the three spikes, rule classification and the `rr:`
  vocabulary, one rule file, the ported evaluator).
- Tracker: Route from A to B (network and border links, snapping, tiered search, candidate
  report, Plan / Plans / Plan detail screens, PROD/UAT switch, vehicle editor, train builder, ERATV, shareable
  link, import and export, Datasets dialog).

Exit criteria: Oslo S → Bergen with an electric and a diesel train on micro topology, and
Antwerp → Milan on sections of line, each with a correct outcome and readable findings, checked
by QA on a running build.

## Next

### 0.2.0: explain and compare (phase 2, about 4 weeks)
Strip along the route, segments and suggestions; no-route diagnosis; vehicle alternatives
matrix; via and avoid; state date, including future infrastructure; Network view in five levels; plan exports; visual
parameter cards. RINF Atlas reads the shared rule file.
Exit: for any pair of places the app returns a plan or the rule and place that prevent one.

### 0.3.0: staged journeys (phase 3, about 4 weeks)
Traction and load roles, several trains per request, facilities, handover search.
Exit: the ERA presentation's 1520 mm → transloading → 1435 mm journey from published data alone.

## Later

### 0.4.0: driver analysis (phase 4, about 2 weeks)
Driver table, coverage per leg, proposed cover. Exit: for a plan and a pool of drivers, the app
names who can drive what and where a change is needed.

### 1.0.0: hardening and launch (phase 5, about 3 weeks)
Tour, What's new, help, About and disclaimer, privacy page; accessibility, phone layout,
end-to-end tests, load test; documentation; temporary planner logic replaced by TripleTrail
functions that shipped; a public demo instance (Hetzner) next to RINF Atlas, after Mathias agrees.

## TripleTrail dependencies
The plan's 13 gaps (`docs/PLAN.md`, "TripleTrail gaps and proposed issues") are tracked as
tripletrail#941 to #948 and a comment on tripletrail#315 (filed 2026-12-04), tracked in
rinf-routing#36. Development does not wait for them: the planner carries a stopgap for each and
switches when they ship.
