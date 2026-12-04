"""The hybrid network's queries (ADR 0009, 0012, 0013).

The *source* edge query runs over the environment's union of RINF graphs (``prod``/``uat``) and is
composed from the blocks in queries/. The build adds the tracks and links and materialises every
row as an ``rr:Edge`` in the default graph of ``net-{env}``; the network's own edge query
(``NET_EDGE_QUERY``) reads only that graph.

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
HYBRID = RR + "net-hybrid"


def net_dataset(env: str) -> str:
    """The dataset routing runs on: ``net-prod`` for ``prod`` (ADR 0013)."""
    return f"net-{env}"


# The planner's derived graphs in the ``routing`` dataset, one per environment (ADR 0013).
def links_graph(env: str) -> str:
    return f"urn:rr:links:{env}"


def tracks_graph(env: str) -> str:
    return f"urn:rr:element-tracks:{env}"


def network_graph(env: str) -> str:
    return f"urn:rr:network:{env}"


# The named graph of net-{env} a build is written to before it is moved to the default graph.
BUILD_GRAPH = "urn:rr:build"

PREFIXES = f"""PREFIX era: <http://data.europa.eu/949/>
PREFIX nav: <http://data.europa.eu/949/concepts/navigabilities/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rr: <{RR}>
PREFIX pgr: <{PGR}>
"""

COLUMNS = "?id ?source ?target ?cost ?reverse_cost ?c_track ?c_country ?c_im ?c_level ?c_speed"
# The source blocks also give the micro element an edge enters, to add its track.
SOURCE_COLUMNS = COLUMNS + " ?element"
DEFAULT_REVERSAL_PENALTY_M = 1000.0


@cache
def _read(name: str) -> str:
    text = (Q / f"{name}.rq").read_text()
    return "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip()


def render(name: str, **params: str) -> str:
    """A block with its placeholders filled; {{op_elements}} is a block too."""
    out = _read(name).replace("{{op_elements}}", _read("micro-op-elements"))
    for k, v in params.items():
        out = out.replace("{{" + k + "}}", v)
    if "{{" in out:
        raise ValueError(f"unfilled placeholder in {name}: {out[out.index('{{') :][:40]}")
    return out


def graph_list(graphs: list[str]) -> str:
    return ", ".join(f"<{g}>" for g in sorted(graphs)) or "<urn:rinf-routing:none>"


def source_edge_query(micro_graphs: list[str], reversal_penalty_m: float = DEFAULT_REVERSAL_PENALTY_M) -> str:
    """Micro topology where a graph publishes it, sections of line elsewhere (links are added by
    the build). Runs over the environment's union of RINF graphs."""
    p = {"micro_graphs": graph_list(micro_graphs), "reversal_penalty": f"{reversal_penalty_m:g}"}
    blocks = ["micro-ab", "micro-ba", "micro-op-attach", "micro-reverse-op", "sol-tracks"]
    body = "\nUNION\n".join("{\n" + render(b, **p) + "\n}" for b in blocks)
    return PREFIXES + f"SELECT {SOURCE_COLUMNS} WHERE {{\n{body}\n}}"


# The pgr:Network's edge query: the materialised edges in net-{env}'s default graph.
NET_EDGE_QUERY = (
    PREFIXES
    + f"""SELECT {COLUMNS} WHERE {{
  ?e a rr:Edge ; rr:edgeId ?id ; rr:source ?source ; rr:target ?target ; rr:cost ?cost ;
     rr:level ?c_level .
  OPTIONAL {{ ?e rr:reverseCost ?rc }}
  BIND(COALESCE(?rc, -1) AS ?reverse_cost)
  OPTIONAL {{ ?e rr:track ?c_track }}
  OPTIONAL {{ ?e rr:country ?c_country }}
  OPTIONAL {{ ?e rr:im ?c_im }}
  OPTIONAL {{ ?e rr:speed ?c_speed }}
}}"""
)


def query(name: str, **params: str) -> str:
    """A whole query file (track-behind-element, neighbours) with its placeholders filled."""
    return PREFIXES + render(name, **params)
