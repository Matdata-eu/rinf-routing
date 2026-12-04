"""Spike #37: what a request-scoped vehicle does to TripleTrail's filter caches.

The planner gets a train from the browser (ADR 0007), but TripleTrail 0.3.4 reads `pgr:vehicle`
from the store. The stopgap is: write a temporary vehicle node to a scratch graph, route with it,
delete it. This script measures what that costs, on a synthetic grid network with the rules of
rules/rules.ttl (gauge and power supply), through `pgr:networkInfo`'s `pgr:filters` (how many
filtered graphs are cached) and query times.

    python spikes/vehicle-cache/spike.py --tt http://127.0.0.1:7899 --dataset spike --token spike

Nothing here is production code. Results: README.md; decision: planning/decisions/0013-routing-datasets.md.
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
NETWORK = "urn:spike:network/grid"
RULES = "urn:spike:rules"
SCRATCH = "urn:spike:scratch"
UNRELATED = "urn:spike:unrelated"
ERA = "http://data.europa.eu/949/"
STD = "http://data.europa.eu/949/concepts/nominal-track-gauges/30"
BROAD = "http://data.europa.eu/949/concepts/nominal-track-gauges/50"
AC25 = "http://data.europa.eu/949/concepts/energy-supply-systems/rinf/AC25000"
DC3 = "http://data.europa.eu/949/concepts/energy-supply-systems/rinf/DC3000"
NONE = "http://data.europa.eu/949/concepts/contact-line-systems/40"

PREFIXES = f"""PREFIX era: <{ERA}>
PREFIX pgr: <http://w3id.org/tripletrail/pgr#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
"""
EDGES = f"""{PREFIXES}SELECT ?id ?source ?target ?cost ?reverse_cost ?c_track WHERE {{
  ?id a era:SectionOfLine ; era:opStart ?source ; era:opEnd ?target ;
      era:lengthOfSectionOfLine ?km . ?c_track era:isPartOf ?id .
  BIND(?km * 1000 AS ?cost) BIND(?cost AS ?reverse_cost) }}"""


class TT:
    def __init__(self, base: str, dataset: str, token: str):
        self.q = f"{base.rstrip('/')}/{dataset}"
        self.http = httpx.Client(timeout=600, headers={"Authorization": f"Bearer {token}"})

    def select(self, query: str) -> list[dict[str, str]]:
        r = self.http.post(
            f"{self.q}/query", data={"query": query}, headers={"Accept": "application/sparql-results+json"}
        )
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:1500]}")
        return [{k: v["value"] for k, v in b.items()} for b in r.json()["results"]["bindings"]]

    def update(self, update: str) -> None:
        r = self.http.post(f"{self.q}/update", data={"update": update})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:1500]}")

    def put(self, graph: str | None, turtle: str) -> None:
        params = {"graph": graph} if graph else {"default": ""}
        r = self.http.put(
            f"{self.q}/data", params=params, content=turtle.encode(), headers={"Content-Type": "text/turtle"}
        )
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:1500]}")


def grid(n: int, seed: int) -> str:
    """n x n operational points, a section of line with one track between neighbours. Most tracks
    are standard gauge AC 25 kV; some DC 3 kV, some not electrified, a few broad gauge."""
    rnd = random.Random(seed)
    lines = [f"@prefix era: <{ERA}> ."]
    k = 0
    for i in range(n):
        for j in range(n):
            for di, dj in ((1, 0), (0, 1)):
                if i + di >= n or j + dj >= n:
                    continue
                k += 1
                s, t = f"<urn:op:{i}_{j}>", f"<urn:op:{i + di}_{j + dj}>"
                gauge = BROAD if rnd.random() < 0.02 else STD
                x = rnd.random()
                energy = NONE if x < 0.10 else DC3 if x < 0.25 else AC25
                lines.append(
                    f"<urn:sol:{k}> a era:SectionOfLine ; era:opStart {s} ; era:opEnd {t} ; "
                    f"era:lengthOfSectionOfLine {rnd.randint(2, 30)} .\n"
                    f"<urn:track:{k}> era:isPartOf <urn:sol:{k}> ; era:wheelSetGauge <{gauge}> ; "
                    f"era:contactLineSystem <urn:cls:{k}> .\n"
                    f"<urn:cls:{k}> era:energySupplySystem <{energy}> ."
                )
    return "\n".join(lines)


def vehicle_ttl(iri: str, gauge: list[str], energy: list[str]) -> str:
    vals = [f"era:wheelSetGauge <{g}>" for g in gauge] + [f"era:energySupplySystem <{e}>" for e in energy]
    return f"<{iri}> a era:VehicleType ; " + " ; ".join(vals) + " ."


def route(tt: TT, vehicle: str, a: str, b: str) -> tuple[float | None, float]:
    q = f"""{PREFIXES}SELECT ?c WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:pgr_dijkstraCost ; pgr:network <{NETWORK}> ; pgr:directed false ;
     pgr:start_vid <{a}> ; pgr:end_vid <{b}> ;
     pgr:vehicle <{vehicle}> ; pgr:rules <{RULES}> ; pgr:focus "c_track" ; pgr:agg_cost ?c . }} }}"""
    t0 = time.monotonic()
    rows = tt.select(q)
    return (float(rows[0]["c"]) if rows else None), time.monotonic() - t0


def filters(tt: TT) -> int:
    rows = tt.select(f"""{PREFIXES}SELECT ?f WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:networkInfo ; pgr:network <{NETWORK}> ; pgr:filters ?f . }} }}""")
    return int(rows[0]["f"]) if rows else -1


def insert(tt: TT, iri: str, gauge: list[str], energy: list[str]) -> float:
    t0 = time.monotonic()
    tt.update(f"{PREFIXES}INSERT DATA {{ {vehicle_ttl(iri, gauge, energy)} }}")
    return time.monotonic() - t0


def delete(tt: TT, iri: str) -> float:
    t0 = time.monotonic()
    tt.update(f"DELETE WHERE {{ <{iri}> ?p ?o }}")
    return time.monotonic() - t0


def ms(x: float) -> float:
    return round(x * 1000, 1)


def setup(tt: TT, n: int, seed: int) -> dict:
    t0 = time.monotonic()
    tt.update("DROP SILENT DEFAULT")
    tt.put(None, grid(n, seed))
    tt.put(RULES, (ROOT / "rules" / "rules.ttl").read_text())
    tt.update(
        f"{PREFIXES}INSERT DATA {{ "
        + vehicle_ttl("urn:vehicle:stored-ac", [STD], [AC25])
        + "\n"
        + vehicle_ttl("urn:vehicle:stored-dc", [STD], [DC3])
        + " }"
    )
    tt.update(f"""{PREFIXES}INSERT DATA {{ <{NETWORK}> a pgr:Network ; pgr:edgeQuery {json.dumps(EDGES)} }}""")
    load = time.monotonic() - t0
    info = tt.select(f"""{PREFIXES}SELECT ?v ?e ?t WHERE {{ SERVICE <http://w3id.org/tripletrail/pgr> {{
  [] pgr:function pgr:networkInfo ; pgr:network <{NETWORK}> ; pgr:vertices ?v ; pgr:edges ?e ;
     pgr:build_time ?t . }} }}""")[0]
    return {
        "grid": n,
        "vertices": int(info["v"]),
        "edges": int(info["e"]),
        "load_s": round(load, 2),
        "network_build_s": round(float(info["t"]), 2),
    }


def run(tt: TT, n: int, seed: int, repeat: int) -> dict:
    out: dict = {"setup": setup(tt, n, seed)}
    a, b = "urn:op:0_0", f"urn:op:{n - 1}_{n - 1}"
    log: list[dict] = []

    def step(name: str, **kw) -> None:
        row = {"step": name, **kw, "filters": filters(tt)}
        log.append(row)
        print(json.dumps(row), file=sys.stderr)

    # 1. a stored vehicle: first and repeated journey
    c, t1 = route(tt, "urn:vehicle:stored-ac", a, b)
    step("stored AC vehicle, first journey", ms=ms(t1), cost=c)
    c, t2 = route(tt, "urn:vehicle:stored-ac", a, b)
    step("stored AC vehicle, repeated", ms=ms(t2), cost=c)
    c3, t3 = route(tt, "urn:vehicle:stored-dc", a, b)
    step("stored DC vehicle, first journey", ms=ms(t3), cost=c3)

    # 1b. TripleTrail 0.3.4 reads the vehicle from the default graph only: one in a named graph has
    # no values, so no rule is checked and the route is the unfiltered one
    tt.update(
        f"{PREFIXES}INSERT DATA {{ GRAPH <{SCRATCH}> {{ {vehicle_ttl('urn:vehicle:named-dc', [STD], [DC3])} }} }}"
    )
    c_named, t = route(tt, "urn:vehicle:named-dc", a, b)
    tt.update(f"DROP GRAPH <{SCRATCH}>")
    step("DC vehicle stored in a named graph (not read)", ms=ms(t), cost=c_named, same_as_dc=c_named == c3)

    # 2. a write to an unrelated graph, with predicates no rule reads
    tt.update(f"INSERT DATA {{ GRAPH <{UNRELATED}> {{ <urn:x> <urn:note> 'hello' }} }}")
    step("after a write to an unrelated graph")
    c, t = route(tt, "urn:vehicle:stored-ac", a, b)
    step("stored AC vehicle after the unrelated write", ms=ms(t), cost=c)

    # 3. the stopgap: insert a temporary vehicle, route, delete
    tmp = f"urn:vehicle:tmp:{uuid.uuid4().hex}"
    ti = insert(tt, tmp, [STD], [AC25])
    step("after inserting a temporary AC vehicle", insert_ms=ms(ti))
    c, t = route(tt, tmp, a, b)
    step("temporary AC vehicle, first journey", ms=ms(t), cost=c)
    c, t = route(tt, tmp, a, b)
    step("temporary AC vehicle, repeated (still stored)", ms=ms(t), cost=c)
    td = delete(tt, tmp)
    step("after deleting the temporary vehicle", delete_ms=ms(td))
    c, t = route(tt, "urn:vehicle:stored-ac", a, b)
    step("stored AC vehicle after the temporary vehicle came and went", ms=ms(t), cost=c)

    # 4. the same train again as a new temporary IRI, and with a reused IRI
    def cycle(iri: str, energy: str) -> dict:
        ti = insert(tt, iri, [STD], [energy])
        c, t = route(tt, iri, a, b)
        td = delete(tt, iri)
        return {"insert_ms": ms(ti), "route_ms": ms(t), "delete_ms": ms(td), "cost": c}

    same_new = [cycle(f"urn:vehicle:tmp:{uuid.uuid4().hex}", AC25) for _ in range(repeat)]
    step("same train, new IRI each time", runs=same_new)
    same_iri = [cycle("urn:vehicle:tmp:fixed", AC25) for _ in range(repeat)]
    step("same train, same IRI each time", runs=same_iri)
    other = [cycle("urn:vehicle:tmp:fixed", e) for e in [DC3, AC25] * (repeat // 2 or 1)]
    step("alternating AC and DC trains, same IRI", runs=other)

    # 5. two concurrent requests with different temporary trains
    results: dict[str, list] = {"ac": [], "dc": []}
    errors: list[str] = []

    def worker(name: str, energy: str) -> None:
        for _ in range(repeat):
            iri = f"urn:vehicle:tmp:{uuid.uuid4().hex}"
            try:
                insert(tt_thread[name], iri, [STD], [energy])
                c, t = route(tt_thread[name], iri, a, b)
                delete(tt_thread[name], iri)
                results[name].append({"route_ms": ms(t), "cost": c})
            except Exception as e:  # noqa: BLE001 - the spike records failures
                errors.append(f"{name}: {e}")

    tt_thread = {k: TT(tt.q.rsplit("/", 1)[0], tt.q.rsplit("/", 1)[1], "spike") for k in results}
    threads = [threading.Thread(target=worker, args=(k, AC25 if k == "ac" else DC3)) for k in results]
    t0 = time.monotonic()
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    step(
        "two concurrent users, new temporary trains",
        wall_ms=ms(time.monotonic() - t0),
        runs=results,
        errors=errors,
        costs_consistent=len({r["cost"] for r in results["ac"]}) <= 1 and len({r["cost"] for r in results["dc"]}) <= 1,
    )

    # 6. the recommended stopgap: a content-addressed IRI, inserted on every request (restating
    # triples that are there already), never deleted per request
    content = "urn:vehicle:content:" + uuid.uuid4().hex
    ti = insert(tt, content, [STD], [AC25])
    c, t = route(tt, content, a, b)
    step("content IRI, first journey", insert_ms=ms(ti), ms=ms(t), cost=c)
    c, t = route(tt, content, a, b)
    step("content IRI, second journey of the same request", ms=ms(t), cost=c)
    ti = insert(tt, content, [STD], [AC25])
    c, t = route(tt, content, a, b)
    step("content IRI, next request restates the same triples", insert_ms=ms(ti), ms=ms(t), cost=c)
    c, t = route(tt, "urn:vehicle:stored-dc", a, b)
    step("another vehicle meanwhile", ms=ms(t), cost=c)
    c, t = route(tt, content, a, b)
    step("content IRI again: filters of several vehicles coexist", ms=ms(t), cost=c)
    other = "urn:vehicle:content:" + uuid.uuid4().hex
    insert(tt, other, [STD], [DC3])
    c, t = route(tt, content, a, b)
    step("content IRI after another user's new train was written", ms=ms(t), cost=c)

    out["steps"] = log
    firsts = [r["route_ms"] for r in same_new]
    out["summary"] = {
        "stored_first_ms": ms(t1),
        "stored_repeated_ms": ms(t2),
        "stopgap_route_median_ms": statistics.median(firsts),
        "stopgap_cycle_median_ms": statistics.median(r["insert_ms"] + r["route_ms"] + r["delete_ms"] for r in same_new),
    }
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tt", default="http://127.0.0.1:7899")
    p.add_argument("--dataset", default="spike")
    p.add_argument("--token", default="spike")
    p.add_argument("--grid", type=int, default=150, help="operational points per side")
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--repeat", type=int, default=5)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    res = run(TT(a.tt, a.dataset, a.token), a.grid, a.seed, a.repeat)
    text = json.dumps(res, indent=1)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
