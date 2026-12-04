"""Find the track behind each micro element of one graph and list the edge cases (issue #16).

    python spikes/network/track_behind_edge.py --tt http://localhost:7878 --dataset prod \
        --graph http://data.europa.eu/949/graph/0076 --out out/track-behind-edge.json \
        --fixture spikes/network/fixtures/norway-tracks.ttl

First lists how tracks reference the topology at all (which predicates lead from a track to a
linear element), so a reference form the query misses shows up. Then classifies every element:

- one-line-track      one running track of a section of line
- one-station-track   one track (running track or siding) of an operational point
- one-line-and-station-track  one track that is part of a section and of a point
- one-other           one track with no section or point as parent
- several             two or more tracks (which kinds, how often)
- none                no track references the element
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from tt import TripleTrail

Q = Path(__file__).parent / "queries" / "track-behind-element.rq"
ERA = "http://data.europa.eu/949/"


def short(iri: str | None) -> str:
    return iri.replace(ERA, "era:") if iri else "-"


def reference_forms(tt: TripleTrail, graph: str) -> list[dict]:
    """Paths of length 1 to 3 from a track's net reference to a linear element."""
    rows = tt.select(f"""PREFIX era: <{ERA}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
SELECT ?refType ?p1 ?p2 (COUNT(DISTINCT ?t) AS ?tracks) WHERE {{ GRAPH <{graph}> {{
  ?t a era:Track ; era:netReference ?ref . OPTIONAL {{ ?ref a ?refType }}
  ?ref ?p1 ?x .
  OPTIONAL {{ ?x ?p2 ?y . ?y a era:LinearElement }}
  FILTER(?p1 != rdf:type)
}} }} GROUP BY ?refType ?p1 ?p2 ORDER BY DESC(?tracks)""")
    return [{"refType": short(r.get("refType")), "p1": short(r.get("p1")), "p2": short(r.get("p2")),
             "tracks": int(r["tracks"])} for r in rows]


def untracked_neighbours(tt: TripleTrail, graph: str) -> dict[str, int]:
    """For elements without a track: do their navigable neighbours share one track (a gap the
    router could fill), sit on several, or have none?"""
    tr = "a era:Track ; era:netReference/era:hasSequence/rdf:rest*/rdf:first"
    rows = tt.select(f"""PREFIX era: <{ERA}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
SELECT ?case (COUNT(DISTINCT ?e) AS ?n) WHERE {{ GRAPH <{graph}> {{
  ?e a era:LinearElement . FILTER NOT EXISTS {{ ?t0 {tr} ?e }}
  OPTIONAL {{ SELECT ?e (COUNT(DISTINCT ?nt) AS ?tracks) WHERE {{
    ?r a era:NetRelation ; era:navigability ?nav . FILTER(?nav != <{ERA}concepts/navigabilities/None>)
    {{ ?r era:elementA ?e ; era:elementB ?nb }} UNION {{ ?r era:elementB ?e ; era:elementA ?nb }}
    ?nt {tr} ?nb }} GROUP BY ?e }}
  BIND(IF(!BOUND(?tracks), "no tracked neighbour", IF(?tracks = 1, "neighbours share one track",
       "neighbours on several tracks")) AS ?case) }} }} GROUP BY ?case""")
    return {r["case"]: int(r["n"]) for r in rows}


def classify(rows: list[dict]) -> dict[str, dict]:
    """Per element: its tracks, each as [kind, parent kinds joined by '+'], and a category."""
    kinds: dict[str, dict[str, str]] = defaultdict(dict)
    parents: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in rows:
        e = r["e"]
        kinds.setdefault(e, {})
        if r.get("track"):
            t = r["track"]
            if r.get("kind") or t not in kinds[e]:
                kinds[e][t] = short(r.get("kind"))
            if r.get("parentKind"):
                parents[e][t].add(short(r["parentKind"]))
    out = {}
    for e, ts in kinds.items():
        tracks = {t: [k, "+".join(sorted(parents[e][t])) or "-"] for t, k in ts.items()}
        if not tracks:
            cat = "none"
        elif len(tracks) > 1:
            cat = "several"
        else:
            cat = {
                "era:SectionOfLine": "one-line-track",
                "era:OperationalPoint": "one-station-track",
                "era:OperationalPoint+era:SectionOfLine": "one-line-and-station-track",
            }.get(next(iter(tracks.values()))[1], "one-other")
        out[e] = {"category": cat, "tracks": tracks}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tt", default="http://localhost:7878")
    ap.add_argument("--dataset", default="prod")
    ap.add_argument("--token")
    ap.add_argument("--graph", default="http://data.europa.eu/949/graph/0076")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fixture", type=Path, help="write a Turtle sample: up to 3 elements per category")
    ap.add_argument("--seed", type=int, default=20261204)
    args = ap.parse_args()

    tt = TripleTrail(args.tt, args.dataset, args.token)
    forms = reference_forms(tt, args.graph)
    rows = tt.select(Q.read_text().replace("{{graph}}", f"<{args.graph}>"))
    elements = classify(rows)
    cats = Counter(v["category"] for v in elements.values())
    several = Counter(
        " + ".join(sorted(f"{k}/{p}" for k, p in v["tracks"].values()))
        for v in elements.values() if v["category"] == "several"
    )
    rng = random.Random(args.seed)
    samples = {}
    for cat in sorted(cats):
        members = sorted(e for e, v in elements.items() if v["category"] == cat)
        samples[cat] = [{"element": e, **elements[e]} for e in rng.sample(members, min(5, len(members)))]
    report = {"graph": args.graph, "elements": len(elements), "reference_forms": forms,
              "categories": dict(cats), "untracked_neighbours": untracked_neighbours(tt, args.graph), "several_combinations": dict(several.most_common(20)), "samples": samples}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != "samples"}, indent=2))

    if args.fixture:
        picked = [s["element"] for cat in samples.values() for s in cat[:3]]
        values = " ".join(f"<{e}>" for e in picked)
        ttl = tt.http.post(f"{tt.base}/{tt.dataset}/query", headers={"Accept": "text/turtle"}, data={"query": f"""
PREFIX era: <{ERA}>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
CONSTRUCT {{ ?e a era:LinearElement ; era:lengthOfNetLinearElement ?len .
  ?t a ?tk ; era:netReference ?ref . ?ref a ?rt ; era:hasSequence ?seq .
  ?node rdf:first ?first ; rdf:rest ?rest . ?t era:isPartOf ?p . ?p a ?pk . }}
WHERE {{ GRAPH <{args.graph}> {{ VALUES ?e {{ {values} }}
  ?e a era:LinearElement . OPTIONAL {{ ?e era:lengthOfNetLinearElement ?len }}
  OPTIONAL {{ ?t a era:Track ; era:netReference ?ref . ?ref era:hasSequence ?seq . ?seq rdf:rest*/rdf:first ?e .
    ?t a ?tk . OPTIONAL {{ ?ref a ?rt }}
    ?seq rdf:rest* ?node . ?node rdf:first ?first ; rdf:rest ?rest .
    OPTIONAL {{ ?t (^era:hasPart|era:isPartOf) ?p . ?p a ?pk . FILTER(?pk IN (era:SectionOfLine, era:OperationalPoint)) }} }} }} }}"""})
        ttl.raise_for_status()
        args.fixture.parent.mkdir(parents=True, exist_ok=True)
        args.fixture.write_text(f"# Sample of {args.graph} for issue #16: up to 3 elements per category.\n" + ttl.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
