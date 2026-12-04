"""Edge queries for the spike's networks, composed from the blocks in queries/.

Vertex naming (shared by every network, so links and pairs work on all of them):

- micro topology: "<element>#fwd" / "<element>#bwd", as in TripleTrail's era-micro profile;
- an operational point on micro topology: "<op>#dep" (start a route there) and "<op>#arr"
  (end a route there). Departure arcs only leave and arrival arcs only enter, so a route can
  never jump between two elements of a station through the point;
- an operational point on the section-of-line level: the point's IRI as a string.

Link arcs (rr:LinkArc, written by links.py) join these vertices across networks.
"""

from __future__ import annotations

from pathlib import Path

Q = Path(__file__).parent / "queries"

PREFIXES = """PREFIX era: <http://data.europa.eu/949/>
PREFIX nav: <http://data.europa.eu/949/concepts/navigabilities/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rr: <http://w3id.org/rinf-routing/ns#>
"""

REVERSAL = ("none", "op", "all")


def body(name: str, **params: str) -> str:
    text = (Q / f"{name}.rq").read_text()
    out = "\n".join(line for line in text.splitlines() if not line.startswith(("#", "PREFIX"))).strip()
    if "{{op_elements}}" in out:
        out = out.replace("{{op_elements}}", body("micro-op-elements", **params))
    if "graphs" in params:
        out = out.replace("{{graph_values}}", params["graphs"].replace(", ", " "))
    for k, v in params.items():
        out = out.replace("{{" + k + "}}", v)
    return out


def block(name: str, **params: str) -> str:
    return "{\n" + body(name, **params) + "\n}"


def graph_list(graphs: list[str]) -> str:
    return ", ".join(f"<{g}>" for g in graphs) or "<urn:none>"


def micro_blocks(micro_graphs: list[str], reversal: str, reversal_cost: float) -> list[str]:
    g = graph_list(micro_graphs)
    out = [block("micro-ab", graphs=g), block("micro-ba", graphs=g), block("micro-op-attach", graphs=g)]
    if reversal == "op":
        out.append(block("micro-reverse-op", graphs=g, penalty=str(reversal_cost)))
    elif reversal == "all":
        out.append(block("micro-reverse-all", graphs=g, penalty=str(reversal_cost)))
    return out


def sol_blocks(exclude_graphs: list[str]) -> list[str]:
    return [block("sol-tracks", exclude=graph_list(exclude_graphs))]


def link_blocks(level: str) -> list[str]:
    """Link arcs for one vertex scheme: "sol" (every point is a section-of-line vertex) or "hybrid"."""
    return [block("links", level=f'"{level}"')]


def edge_query(blocks: list[str]) -> str:
    return "SELECT ?id ?source ?target ?cost ?reverse_cost WHERE {\n" + "\nUNION\n".join(blocks) + "\n}"


def network_specs(micro_graphs: list[str], reversal_cost: float = 1000.0) -> dict[str, list[str]]:
    """The networks the spike measures, by short name."""
    specs = {
        "sol": sol_blocks([]),
        "sol+links": sol_blocks([]) + link_blocks("sol"),
    }
    for rev in REVERSAL:
        specs[f"micro-rev-{rev}"] = micro_blocks(micro_graphs, rev, reversal_cost)
    specs["hybrid"] = micro_blocks(micro_graphs, "op", reversal_cost) + sol_blocks(micro_graphs)
    specs["hybrid+links"] = specs["hybrid"] + link_blocks("hybrid")
    return specs
