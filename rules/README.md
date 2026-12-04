# Rules

`rules.ttl` is the only place compatibility rules are defined ([ADR 0005](../planning/decisions/0005-rules-as-data.md)).
A new or changed rule needs no code and no reindex.

Each rule is a `compat:Rule` (TripleTrail's vocabulary) with these RINF Routing annotations
(defined in [`ontology/rr.ttl`](../ontology/rr.ttl)):

| Property | Required | Meaning |
|---|---|---|
| `rr:key` | yes | Stable key used in vehicle JSON, the API and links. Never rename one. |
| `rr:category` | yes | `rr:Technical` or `rr:Operational` |
| `rr:derogable` | technical rules | Exceptional transport can lift a failure |
| `rr:scope` | yes | Which vehicles set the train's value |
| `rr:mitigation` | yes | One or more `rr:Mitigation`, best first |
| `sh:message` | yes | Sentence when both values exist. Placeholders `{edge}`, `{vehicle}`, `{setBy}`, `{element}` |
| `rr:messageWhenMissing` | yes | Sentence when the infrastructure has no value |
| `rr:group` | yes | Band of the plan strip: `gauge`, `energy`, `signalling`, `load`, `length`, `speed` |

Messages are English first, with a language tag, so translations can follow.

The planner's tests load this file and check every rule has the required annotations
(`planner/tests/test_rules.py`, added with the rules port).
