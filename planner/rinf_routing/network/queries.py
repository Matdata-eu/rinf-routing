"""The hybrid network's edge query, composed from the blocks in queries/ (ADR 0009, 0012).

Vertices, shared by every block so links and endpoints work across levels:

- micro topology: ``<element>#fwd`` / ``<element>#bwd`` (TripleTrail's era-micro profile);
- an operational point on micro topology: ``<op>#dep`` (start there) and ``<op>#arr`` (end there);
- an operational point on the section-of-line level: the point's IRI as a string.

Columns besides pgRouting's: ``?c_track`` (the rules' focus node, ``pgr:focus "c_track"``),
``?c_country``, ``?c_im``, ``?c_level`` (a ``NetworkLevel`` value) and ``?c_speed`` (km/h).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

Q = Path(__file__).parent / "queries"

RR = "http://w3id.org/rinf-routing/ns#"

PGR = "http://w3id.org/tripletrail/pgr#"
# Graphs the planner owns inside each environment's dataset (the edge query runs there).
GRAPH_BASE = "http://w3id.org/rinf-routing/graph/"
NETWORK_GRAPH = GRAPH_BASE + "network"
LINKS_GRAPH = GRAPH_BASE + "links"
TRACKS_GRAPH = GRAPH_BASE + "element-tracks"
HYBRID = RR + "net-hybrid"

PREFIXES = f"""PREFIX era: <http://data.europa.eu/949/>
PREFIX nav: <http://data.europa.eu/949/concepts/navigabilities/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rr: <{RR}>
PREFIX pgr: <{PGR}>
"""

COLUMNS = "?id ?source ?target ?cost ?reverse_cost ?c_track ?c_country ?c_im ?c_level ?c_speed"
DEFAULT_REVERSAL_PENALTY_M = 1000.0


@cache
def _read(name: str) -> str:
    text = (Q / f"{name}.rq").read_text()
    return "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip()


def render(name: str, **params: str) -> str:
    """A block with its placeholders filled; {{op_elements}} and {{track_columns}} are blocks too."""
    out = _read(name)
    for inner, block in (("op_elements", "micro-op-elements"), ("track_columns", "track-columns")):
        out = out.replace("{{" + inner + "}}", _read(block))
    params = {"tracks_graph": TRACKS_GRAPH, "links_graph": LINKS_GRAPH, **params}
    for k, v in params.items():
        out = out.replace("{{" + k + "}}", v)
    if "{{" in out:
        raise ValueError(f"unfilled placeholder in {name}: {out[out.index('{{') :][:40]}")
    return out


def graph_list(graphs: list[str]) -> str:
    return ", ".join(f"<{g}>" for g in sorted(graphs)) or "<urn:rinf-routing:none>"


def hybrid_edge_query(micro_graphs: list[str], reversal_penalty_m: float = DEFAULT_REVERSAL_PENALTY_M) -> str:
    """Micro topology where a graph publishes it, sections of line elsewhere, derived links."""
    p = {"micro_graphs": graph_list(micro_graphs), "reversal_penalty": f"{reversal_penalty_m:g}"}
    blocks = ["micro-ab", "micro-ba", "micro-op-attach", "micro-reverse-op", "sol-tracks", "links"]
    body = "\nUNION\n".join("{\n" + render(b, **p) + "\n}" for b in blocks)
    return f"SELECT {COLUMNS} WHERE {{\n{body}\n}}"


def query(name: str, **params: str) -> str:
    """A whole query file (track-behind-element, neighbours) with its placeholders filled."""
    return PREFIXES + render(name, **params)
