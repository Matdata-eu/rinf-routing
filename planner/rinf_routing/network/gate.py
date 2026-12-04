"""The micro-topology quality gate (ADR 0009, after the PROD spike of issue #15).

A graph that publishes micro topology is routed on it only when it connects at least as well as
the graph's own sections of line: over a fixed sample of pairs of operational points placed on
its micro topology, the share routable on micro topology (from ``<op>#dep`` to ``<op>#arr``) must
be at least the share routable on the section-of-line level (point IRI to point IRI), both inside
the graph. A graph with no operational point placed on its elements stays on sections of line.
On PROD of 2026-12-04 this keeps Norway on micro (98 % against 47 %) and Lithuania on sections of
line (17 % against 100 %).
"""

from __future__ import annotations

import random
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass

SAMPLE_PAIRS = 100
SEED = 20261204


@dataclass
class GateResult:
    points: int
    pairs: int
    micro_share: float
    sol_share: float

    @property
    def use_micro(self) -> bool:
        return self.pairs > 0 and self.micro_share >= self.sol_share

    def as_dict(self) -> dict:
        return {
            "points": self.points,
            "pairs": self.pairs,
            "micro": round(self.micro_share, 3),
            "sol": round(self.sol_share, 3),
            "use_micro": self.use_micro,
        }


def _adjacency(rows: Iterable[dict]) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        adj[r["source"]].append(r["target"])
        rc = r.get("reverse_cost")
        if rc not in (None, "") and float(rc) >= 0:
            adj[r["target"]].append(r["source"])
    return adj


def _reachable(adj: dict[str, list[str]], start: str, end: str) -> bool:
    seen, todo = {start}, deque([start])
    while todo:
        v = todo.popleft()
        if v == end:
            return True
        for w in adj.get(v, ()):
            if w not in seen:
                seen.add(w)
                todo.append(w)
    return False


def evaluate(rows: list[dict], candidates: list[str], sample: int = SAMPLE_PAIRS) -> dict[str, GateResult]:
    """The gate for each candidate graph, from the source edge query's rows (which hold both
    levels of the candidates)."""
    out = {}
    for g in candidates:
        mine = [r for r in rows if r.get("g") == g]
        micro = [r for r in mine if r["c_level"] in ("micro", "connector")]
        sol = [r for r in mine if r["c_level"] == "sol"]
        placed = sorted({r["source"][: -len("#dep")] for r in micro if r["source"].endswith("#dep")})
        rng = random.Random(f"{SEED}:{g}")
        pairs = [tuple(rng.sample(placed, 2)) for _ in range(sample)] if len(placed) >= 2 else []
        m_adj, s_adj = _adjacency(micro), _adjacency(sol)
        m = sum(_reachable(m_adj, f"{a}#dep", f"{b}#arr") for a, b in pairs)
        s = sum(_reachable(s_adj, a, b) for a, b in pairs)
        n = len(pairs) or 1
        out[g] = GateResult(points=len(placed), pairs=len(pairs), micro_share=m / n, sol_share=s / n)
    return out


def keep(rows: list[dict], micro_graphs: set[str]) -> list[dict]:
    """One level per graph: micro and connector rows of the graphs on micro topology, the
    section-of-line rows of every other graph."""
    return [r for r in rows if (r["c_level"] == "sol") != (r.get("g") in micro_graphs)]
