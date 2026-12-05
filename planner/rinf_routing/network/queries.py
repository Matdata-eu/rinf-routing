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
``?c_country``, ``?c_im``, ``?c_level`` (a ``NetworkLevel`` value) and ``?c_speed`` (km/h); the
network's edge query adds ``?c_at``, the operational points an edge passes (" a b "), for the
constraints that keep a route away from places (#155).
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from .. import tt_compat

Q = Path(__file__).parent / "queries"

RR = "http://w3id.org/rinf-routing/ns#"

PGR = "http://w3id.org/tripletrail/pgr#"
HYBRID = RR + "net-hybrid"

# An absolute IRI as SPARQL's IRIREF allows it, restricted to http(s) and urn: the only IRIs the
# planner writes into a query as <...>. Anything from a request must pass ``is_iri`` first, so it
# cannot close the IRI and add patterns (a SERVICE clause, for example).
# At most one "#": a fragment cannot hold another (RFC 3987), and the ids of connector edges
# ("<op>#dep#<element>#fwd") are not IRIs, so they never reach a query as one.
IRI = re.compile(r"(?:https?|urn):[^\x00-\x20<>\"{}|^`\\#]+(?:#[^\x00-\x20<>\"{}|^`\\#]*)?")


def is_iri(value: str | None) -> bool:
    return bool(value) and IRI.fullmatch(value) is not None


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


def rejected_graph(env: str) -> str:
    """The report of the last build the build guard rejected (#431)."""
    return f"urn:rr:network-rejected:{env}"


# The named graph of net-{env} a build is written to before it is moved to the default graph.
BUILD_GRAPH = "urn:rr:build"
# Curated data RINF lacks (#225), in net-{env} next to the default graph (network/curated.py).
CURATED_GRAPH = "http://w3id.org/rinf-routing/graph/curated"

PREFIXES = f"""PREFIX era: <http://data.europa.eu/949/>
PREFIX nav: <http://data.europa.eu/949/concepts/navigabilities/>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX rr: <{RR}>
PREFIX pgr: <{PGR}>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
"""

COLUMNS = "?id ?source ?target ?cost ?reverse_cost ?c_track ?c_country ?c_im ?c_level ?c_speed"
# The source blocks also give the micro element an edge enters, to add its track.
# The source blocks also give the section of line a sol edge runs along, for its geometry.
SOURCE_COLUMNS = COLUMNS + " ?element ?part ?g"
DEFAULT_REVERSAL_PENALTY_M = 1000.0
# Longest element a train may reverse on (ADR 0009 after the PROD spike; tuned in phase 1).
DEFAULT_REVERSAL_MAX_M = 2000.0


@cache
def _read(name: str) -> str:
    text = (Q / f"{name}.rq").read_text()
    return "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip()


def render(name: str, **params: str) -> str:
    """A block with its placeholders filled; {{op_elements}} is a block too."""
    # tripletrail#970: one GRAPH block per branch, unless RR_TT_SPLIT_GRAPH_UNION=0 (tt_compat.py)
    split = tt_compat.split_graph_union()
    out = _read(name).replace("{{op_elements}}", _read("micro-op-elements" if split else "micro-op-elements-plain"))
    if "{{micro_graph_list}}" in out and "micro_graphs" in params:
        params = params | {"micro_graph_list": ", ".join(params["micro_graphs"].split())}
    for k, v in params.items():
        out = out.replace("{{" + k + "}}", v)
    if "{{" in out:
        raise ValueError(f"unfilled placeholder in {name}: {out[out.index('{{') :][:40]}")
    return out


def graph_list(graphs: list[str]) -> str:
    """The graphs for a ``VALUES ?g { ... }`` block (TripleTrail 0.3.4 stalls on FILTER(?g IN ...)
    around property paths on PROD)."""
    return " ".join(f"<{g}>" for g in sorted(graphs)) or "<urn:rinf-routing:none>"


def source_edge_query(
    micro_graphs: list[str],
    reversal_penalty_m: float = DEFAULT_REVERSAL_PENALTY_M,
    reversal_max_m: float = DEFAULT_REVERSAL_MAX_M,
) -> str:
    """Micro topology of ``micro_graphs`` and the section-of-line level of every graph; the build
    keeps one level per graph (the micro quality gate) and adds tracks and links. Each row names
    its graph (``?g``). Runs over the environment's union of RINF graphs."""
    p = {
        "micro_graphs": graph_list(micro_graphs),
        "reversal_penalty": f"{reversal_penalty_m:g}",
        "reversal_max_m": f"{reversal_max_m:g}",
    }
    blocks = ["micro-ab", "micro-ba", "micro-op-attach", "micro-reverse-op", "sol-tracks"]
    body = "\nUNION\n".join("{\n" + render(b, **p) + "\n}" for b in blocks)
    return PREFIXES + f"SELECT {SOURCE_COLUMNS} WHERE {{\n{body}\n}}"


# The pgr:Network's edge query: the materialised edges in net-{env}'s default graph.
NET_EDGE_QUERY = (
    PREFIXES
    + f"""SELECT {COLUMNS} ?c_at ?geom WHERE {{
  ?e a rr:Edge ; rr:edgeId ?id ; rr:source ?source ; rr:target ?target ; rr:cost ?cost ;
     rr:level ?c_level .
  OPTIONAL {{ ?e rr:reverseCost ?rc }}
  BIND(COALESCE(?rc, -1) AS ?reverse_cost)
  OPTIONAL {{ ?e rr:track ?c_track }}
  OPTIONAL {{ ?e rr:country ?c_country }}
  OPTIONAL {{ ?e rr:im ?c_im }}
  OPTIONAL {{ ?e rr:speed ?c_speed }}
  OPTIONAL {{ ?e rr:geom ?geom }}
  OPTIONAL {{ ?e rr:at ?c_at }}
}}"""
)


def window_network(start: str) -> str:
    """The pgr:Network of the validity window that starts on ``start`` (issue #92)."""
    return f"{HYBRID}/{start}"


def dated_edge_query(day: str) -> str:
    """NET_EDGE_QUERY with only the edges valid on ``day`` (an ISO date): an edge without
    rr:validFrom or rr:validUntil is open on that side."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError(f"not an ISO date: {day!r}")
    d = f'"{day}"^^<http://www.w3.org/2001/XMLSchema#date>'
    return NET_EDGE_QUERY[: NET_EDGE_QUERY.rindex("}")] + (
        f"  OPTIONAL {{ ?e rr:validFrom ?vf }} OPTIONAL {{ ?e rr:validUntil ?vu }}\n"
        f"  FILTER((!BOUND(?vf) || ?vf <= {d}) && (!BOUND(?vu) || ?vu >= {d}))\n}}"
    )


def query(name: str, **params: str) -> str:
    """A whole query file (track-behind-element, neighbours) with its placeholders filled."""
    return PREFIXES + render(name, **params)
