"""Workarounds for TripleTrail 0.3.4, each behind a setting (#433, tracker #36).

Each workaround keeps today's behaviour by default. When a TripleTrail release fixes the issue,
the upgrade is: bump the image, switch the setting off, run staging (docs/operations.md,
"TripleTrail upgrades"). The weekly "TripleTrail edge" workflow runs the TripleTrail tests
against TripleTrail's main branch with every setting off, and reports which pass.

| Setting | Default | TripleTrail issue | Workaround |
|---|---|---|---|
| ``RR_TT_SPLIT_VALUES_UNION`` | 1 | tripletrail#987 | the Reporter reads each rule chain in its own query |
| ``RR_TT_SPLIT_GRAPH_UNION`` | 1 | tripletrail#970 | an operational point's elements: one GRAPH block per branch |

tripletrail#949 (vehicle filter skipped with named graphs) and tripletrail#932 (text search
in tiles, features and facets) need no setting: the planner routes on ``net-{env}``'s default
graph by design (ADR 0013) and never sends a text search to the map API. The edge workflow's
probes show whether they are fixed.
"""

from __future__ import annotations

import os


def _on(name: str) -> bool:
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "no", "off")


def split_values_union() -> bool:
    """tripletrail#987: TripleTrail 0.3.4 does not push a VALUES block into UNION branches, so
    one query holding every rule chain took 1.7 s on PROD; one query per chain takes 5 ms."""
    return _on("RR_TT_SPLIT_VALUES_UNION")


def split_graph_union() -> bool:
    """tripletrail#970: a UNION with a long property path inside GRAPH ?g with a FILTER on ?g
    ran over 10 min on PROD; one GRAPH block per branch with VALUES takes 0.2 s."""
    return _on("RR_TT_SPLIT_GRAPH_UNION")


def settings() -> dict[str, bool]:
    """Every workaround and whether it is on, for logs and /readyz."""
    return {"RR_TT_SPLIT_VALUES_UNION": split_values_union(), "RR_TT_SPLIT_GRAPH_UNION": split_graph_union()}
