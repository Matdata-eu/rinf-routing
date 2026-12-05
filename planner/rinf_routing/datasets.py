"""The datasets of an environment and whether routing works on each (issue #60).

One row per provider graph (one infrastructure manager's RINF data):

- what it is: from RINF Atlas's worker records in the ``atlas`` dataset (title, provider, country,
  ERA's publication date, status, triples), as RINF Atlas's Datasets dialog shows them. Without
  worker records (data loaded by hand) the graphs of the environment are listed with their
  triple counts only;
- what a network can be built from: sections of line (and how many have tracks the rules can
  judge), operational points, micro topology (linear elements and net relations), counted over
  the environment's union;
- the routing column, from the last network build (``urn:rr:network:{env}`` in ``routing``,
  ADR 0009): the level the graph is routed on, the micro quality gate's numbers, and why not.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import defaultdict

import httpx

from .models import ChangeDate, ChangeDates, DatasetInfo, DatasetList, DatasetRouting, DatasetUsed, NetworkLevel
from .network import validity
from .network.curated import CURATED_GRAPH
from .network.queries import HYBRID, RR, is_iri, network_graph
from .network.sync import ATLAS
from .tripletrail import TripleTrail, TripleTrailError

# A provider graph is named by the publisher's four-character code (0076, P02A, ...); the shared graphs
# (ontology, skos, countries, nuts, ...) are lower case.
PROVIDER = re.compile(r"^http://data\.europa\.eu/949/graph/[0-9A-Z]{4}$")
ERA = "http://data.europa.eu/949/"
DCT = "http://purl.org/dc/terms/"
CACHE_S = 60.0
CHANGES_TIMEOUT_S = 300.0

log = logging.getLogger(__name__)

_cache: dict[tuple, tuple[float, DatasetList]] = {}

RECORD_FIELDS = {
    "kind": f"<{ATLAS}kind>",
    "title": f"<{DCT}title>",
    "provider": f"<{ATLAS}provider>",
    "country": f"<{ATLAS}country>",
    "modified": f"<{DCT}modified>",
    "status": f"<{ATLAS}status>",
    "triples": f"<{ATLAS}triples>",
}

CENSUS = {
    "sections_of_line": f"?x a <{ERA}SectionOfLine>",
    "operational_points": f"?x a <{ERA}OperationalPoint>",
    "linear_elements": f"?x a <{ERA}LinearElement>",
    "net_relations": f"?x a <{ERA}NetRelation>",
    # Sections with a running track: the rules' focus node on the section-of-line level.
    "sections_with_tracks": f"""?x a <{ERA}SectionOfLine> . ?t (^<{ERA}hasPart>|<{ERA}isPartOf>) ?x .
      ?t a ?kind . FILTER(?kind IN (<{ERA}Track>, <{ERA}RunningTrack>))""",
}


async def _records(tt: TripleTrail, atlas_dataset: str, env: str) -> dict[str, dict]:
    opt = " ".join(f"OPTIONAL {{ ?d {p} ?{k} }}" for k, p in RECORD_FIELDS.items())
    try:
        rows = await tt.select(
            atlas_dataset,
            f"""SELECT ?graph {" ".join("?" + k for k in RECORD_FIELDS)} WHERE {{
  ?d a <http://www.w3.org/ns/dcat#Dataset> ; <{ATLAS}env> {json.dumps(env)} ; <{ATLAS}graph> ?graph . {opt} }}""",
        )
    except TripleTrailError as e:
        if e.status != 404:
            raise
        return {}  # no worker dataset: data loaded by hand
    return {r["graph"]: r for r in rows if r.get("kind") in (None, "provider") and r.get("status") != "removed"}


async def _census(tt: TripleTrail, env: str) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for key, pattern in CENSUS.items():
        rows = await tt.select(
            env, f"SELECT ?g (COUNT(DISTINCT ?x) AS ?n) WHERE {{ GRAPH ?g {{ {pattern} }} }} GROUP BY ?g"
        )
        for r in rows:
            out[r["g"]][key] = int(r["n"])
    return out


async def _graph_sizes(tt: TripleTrail, env: str) -> dict[str, int]:
    rows = await tt.select(env, "SELECT ?g (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } } GROUP BY ?g")
    return {r["g"]: int(r["n"]) for r in rows}


async def _build_report(tt: TripleTrail, routing_dataset: str, env: str) -> tuple[dict | None, str | None]:
    try:
        rows = await tt.select(
            routing_dataset,
            f"""SELECT ?report ?at WHERE {{ GRAPH <{network_graph(env)}> {{
  <{HYBRID}> <{RR}buildReport> ?report . OPTIONAL {{ <{HYBRID}> <{RR}builtAt> ?at }} }} }}""",
        )
    except TripleTrailError as e:
        if e.status != 404:
            raise
        return None, None
    if not rows:
        return None, None
    return json.loads(rows[0]["report"]), rows[0].get("at")


def _pct(x: float) -> str:
    return f"{round(100 * x)} %"


def routing_of(graph: str, counts: dict[str, int], report: dict | None) -> DatasetRouting:
    """The routing column of one graph, from its counts and the last build report."""
    micro_published = counts.get("linear_elements", 0) > 0 and counts.get("net_relations", 0) > 0
    sections = counts.get("sections_of_line", 0)
    gate = (report or {}).get("gate", {}).get(graph)
    shares = dict(placed_points=gate["points"], micro_share=gate["micro"], sol_share=gate["sol"]) if gate else {}
    if report is None:
        return DatasetRouting(
            micro_published=micro_published, routable=False, reason="The routing network has not been built yet."
        )
    if graph in report.get("micro_graphs", []):
        return DatasetRouting(
            micro_published=True,
            level=NetworkLevel.MICRO,
            routable=True,
            reason=None,
            **shares,
        )
    if sections == 0:
        return DatasetRouting(
            micro_published=micro_published,
            routable=False,
            reason="No sections of line: there is nothing to route on.",
            **shares,
        )
    if micro_published and gate and gate["points"] == 0:
        reason = (
            "Micro topology is published, but no operational point is placed on it, so routing uses sections of line."
        )
    elif micro_published and gate:
        reason = (
            f"Micro topology is published, but connects {_pct(gate['micro'])} of sample pairs against "
            f"{_pct(gate['sol'])} on sections of line, so routing uses sections of line."
        )
    elif counts.get("sections_with_tracks", 0) == 0:
        reason = "Sections of line have no running tracks, so the rules find no track values on them."
    else:
        reason = None
    return DatasetRouting(
        micro_published=micro_published, level=NetworkLevel.SECTION_OF_LINE, routable=True, reason=reason, **shares
    )


async def datasets(
    tt: TripleTrail, env: str, atlas_dataset: str, routing_dataset: str, cache_s: float = CACHE_S
) -> DatasetList:
    key = (id(tt), env, atlas_dataset, routing_dataset)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < cache_s:
        return hit[1]
    records = await _records(tt, atlas_dataset, env)
    sizes = {} if records else await _graph_sizes(tt, env)
    census = await _census(tt, env)
    report, built_at = await _build_report(tt, routing_dataset, env)
    graphs = sorted(g for g in (records or sizes) if PROVIDER.match(g))
    rows = []
    for g in graphs:
        rec = records.get(g, {})
        counts = census.get(g, {})
        triples = rec.get("triples") or sizes.get(g)
        rows.append(
            DatasetInfo(
                graph=g,
                title=rec.get("title"),
                provider=rec.get("provider"),
                country=rec.get("country"),
                published=rec.get("modified"),
                status=rec.get("status") or "loaded",
                triples=int(triples) if triples is not None else None,
                sections_of_line=counts.get("sections_of_line", 0),
                sections_with_tracks=counts.get("sections_with_tracks", 0),
                operational_points=counts.get("operational_points", 0),
                routing=routing_of(g, counts, report),
            )
        )
    out = DatasetList(
        env=env,
        network_built_at=built_at,
        network_data_version=(report or {}).get("data_version"),
        datasets=rows,
    )
    _cache[key] = (time.monotonic(), out)
    return out


async def used(tt: TripleTrail, env: str, atlas_dataset: str, places: list[str]) -> list[DatasetUsed]:
    """The RINF datasets that publish ``places`` (the operational points a plan passes), with their
    title and ERA's publication date from RINF Atlas's records when there are any (issue #93)."""
    iris = [p for p in dict.fromkeys(places) if is_iri(p)]
    if not iris:
        return []
    values = " ".join(f"<{p}>" for p in iris)
    try:
        rows = await tt.select(
            env,
            f"SELECT DISTINCT ?g WHERE {{ VALUES ?op {{ {values} }} GRAPH ?g {{ ?op a <http://data.europa.eu/949/OperationalPoint> }} }}",
        )
    except TripleTrailError as e:  # the plans stand without the list of datasets (PR 163 review)
        log.warning("datasets used not read: %s", e)
        return []
    graphs = sorted(g for g in {r["g"] for r in rows} if PROVIDER.match(g))
    if not graphs:
        return []
    records = await _records(tt, atlas_dataset, env)
    return [
        DatasetUsed(
            graph=g,
            label=records.get(g, {}).get("title") or records.get(g, {}).get("provider") or g.rsplit("/", 1)[-1],
            published=records.get(g, {}).get("modified"),
        )
        for g in graphs
    ]


async def of_elements(tt: TripleTrail, env: str, net: str, elements: list[str]) -> dict[str, str]:
    """{element: the RINF graph that publishes it} for the tracks and sections findings name, so a
    finding can say which dataset it comes from (#269). A curated element (not RINF) is in the
    network dataset's curated graph instead. Batched and side by side; a failed read leaves the
    findings without a dataset (#275 review)."""
    iris = [e for e in dict.fromkeys(elements) if is_iri(e)]
    if not iris:
        return {}
    batches = [iris[i : i + ELEMENTS_BATCH] for i in range(0, len(iris), ELEMENTS_BATCH)]

    def values(batch: list[str]) -> str:
        return " ".join(f"<{e}>" for e in batch)

    out: dict[str, str] = {}
    try:
        found = await asyncio.gather(
            *(
                tt.select(env, f"SELECT ?e ?g WHERE {{ VALUES ?e {{ {values(b)} }} GRAPH ?g {{ ?e a ?t }} }}")
                for b in batches
            ),
            tt.select(net, f"SELECT ?e WHERE {{ GRAPH <{CURATED_GRAPH}> {{ ?e a ?t }} }}"),
        )
        for rows in found[:-1]:
            for r in rows:
                if PROVIDER.match(r["g"]):
                    out.setdefault(r["e"], r["g"])
        wanted = set(iris)
        out.update({r["e"]: CURATED_GRAPH for r in found[-1] if r["e"] in wanted and r["e"] not in out})
    except (TripleTrailError, httpx.HTTPError) as e:  # the plans stand without it
        log.warning("finding datasets not read: %s", e)
        return {}
    return out


ELEMENTS_BATCH = 500  # IRIs per VALUES block

_changes: dict[tuple, list] = {}


async def change_dates(
    tt: TripleTrail, env: str, routing_dataset: str, frm: str, until: str = validity.CHANGE_DATES_UNTIL
) -> ChangeDates:
    """The dates the network of ``env`` changes on from ``frm`` to ``until`` (#94): from the last
    build's report, else (a network built before the report kept them) from RINF's validities,
    kept per data version."""
    report, _ = await _build_report(tt, routing_dataset, env)
    changes = ((report or {}).get("validity") or {}).get("changes")
    if changes is None:
        key = (id(tt), env, (report or {}).get("data_version"))
        if key not in _changes:
            periods = await validity.load(tt, env, timeout=CHANGES_TIMEOUT_S)
            _changes.clear()
            _changes[key] = validity.change_dates(periods.values(), "0001-01-01", "9999-12-31")
        changes = _changes[key]
    dates = [ChangeDate(date=d, starts=s, ends=e) for d, s, e in changes if frm <= d <= until]
    return ChangeDates.model_validate({"env": env, "from": frm, "until": until, "dates": dates})
