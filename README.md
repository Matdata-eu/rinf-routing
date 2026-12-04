# RINF Routing

**How do I move this cargo or these passengers by rail from A to B?** RINF Routing answers that
question with journey plans: a route, an outcome level for the train on that route, a plain
sentence for every finding, and the alternatives when the answer is "no": another route,
another vehicle, a traction change or a transloading point.

It builds on the ERA Register of Infrastructure (RINF) and the ERA vehicle register (ERATV), and
uses [TripleTrail](https://github.com/Matdata-eu/tripletrail) as its database, routing engine
and map tile server. It is the journey-first sibling of
[RINF Atlas](https://github.com/Matdata-eu/rinf-atlas) (explore the network),
[RINF Routebook](https://github.com/Matdata-eu/rinf-routebook) (what a driver meets on a route)
and [RINF Describe](https://github.com/Matdata-eu/rinf-describe) (the page behind every element).

> **Status:** planning. Nothing runs yet. The plan is in [docs/PLAN.md](docs/PLAN.md) and the
> releases in [planning/roadmap.md](planning/roadmap.md).

## Outcome levels

| Level | Meaning |
|---|---|
| A | Compatible with the infrastructure and its operational rules |
| B | No incompatibility found, but data is missing (infrastructure or vehicle) |
| C | Technically compatible, but not all operational rules are respected |
| D | Not technically compatible; exceptional transport may be possible |
| E | Not compatible |

The app supports a route compatibility check; it does not replace the check the railway
undertaking is responsible for under Directive (EU) 2016/797.

## Working on it

Work is tracked on the [RINF apps board](https://github.com/orgs/Matdata-eu/projects/4).
See [CONTRIBUTING.md](CONTRIBUTING.md) and, for the agent roles, [planning/agents/](planning/agents/).
