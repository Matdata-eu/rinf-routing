"""Spike #201: a cost matrix under a vehicle profile in TripleTrail 0.3.4 (ADR 0015, item B1).

Staged journeys need the cost between every pair of candidate handover points for one train.
This measures, on a built net-{env}:

1. ``pgr_dijkstraCostMatrix`` over N points without a filter (tier 5);
2. the same under the train's vehicle profile and a tier's rule graph (``pgr:vehicle``,
   ``pgr:rules``, ``pgr:focus "c_track"``), cold (first call after the profile is written) and warm;
3. the fallback: one ``pgr_dijkstraCost`` one-to-many query per point, in sequence and in parallel.

Points are operational points that are vertices of the dated network (a section-of-line vertex
is the OP itself, a micro one ``<op>#dep``), sampled with a seed, optionally within one country.

    python spikes/cost-matrix/spike.py --url http://127.0.0.1:7878 --token ... --env prod -n 40

Nothing here is production code. Results: README.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "planner"))

from rinf_routing.config import Settings  # noqa: E402
from rinf_routing.engine.tt_router import TripleTrailRouter  # noqa: E402
from rinf_routing.models import GroupKind, Train, Vehicle, VehicleGroup, VehicleRole  # noqa: E402
from rinf_routing.network import build, tiers, validity  # noqa: E402
from rinf_routing.network.queries import PGR, RR, net_dataset  # noqa: E402
from rinf_routing.tripletrail import TripleTrail  # noqa: E402

ERA = "http://data.europa.eu/949/"
G1435 = ERA + "concepts/nominal-track-gauges/30"
SERVICE = "http://w3id.org/tripletrail/pgr"


def train(energy: str) -> Train:
    """An electric 1435 mm locomotive with a raised pantograph: the common case on PROD."""
    loco = Vehicle(
        id="v",
        label="Electric 1435",
        values={"wheelSetGauge": [G1435], "energySupplySystem": [ERA + "concepts/energy-supply-systems/" + energy]},
    )
    roles = [VehicleRole.LEADING_CAB, VehicleRole.PANTOGRAPH_RAISED]
    return Train(
        id="t", label="T", vehicles=[loco], groups=[VehicleGroup(vehicle="v", kind=GroupKind.TRACTION, roles=roles)]
    )


def points_query(country: str | None) -> str:
    within = f"?e rr:country <{country}> ." if country else ""
    return f"""PREFIX rr: <{RR}>
SELECT DISTINCT ?v WHERE {{
  ?e a rr:Edge . {{ ?e rr:source ?v }} UNION {{ ?e rr:target ?v }} {within}
  FILTER((!CONTAINS(STR(?v), "#") || STRENDS(STR(?v), "#dep")) && !STRSTARTS(STR(?v), "urn:"))
}}"""


def filt(vehicle: str | None, rules: str | None) -> str:
    return f'pgr:vehicle <{vehicle}> ; pgr:rules <{rules}> ; pgr:focus "c_track" ; ' if vehicle and rules else ""


def matrix_query(network: str, points: list[str], vehicle: str | None, rules: str | None) -> str:
    vs = ", ".join(json.dumps(p) for p in points)
    return f"""PREFIX pgr: <{PGR}>
SELECT ?s ?t ?c WHERE {{ SERVICE <{SERVICE}> {{
  [] pgr:function pgr:pgr_dijkstraCostMatrix ; pgr:network <{network}> ; pgr:directed true ;
     pgr:start_vid {vs} ; pgr:end_vid {vs} ; {filt(vehicle, rules)}
     pgr:start_vid ?s ; pgr:end_vid ?t ; pgr:agg_cost ?c . }} }}"""


def one_to_many_query(network: str, start: str, points: list[str], vehicle: str | None, rules: str | None) -> str:
    vs = ", ".join(json.dumps(p) for p in points if p != start)
    return f"""PREFIX pgr: <{PGR}>
SELECT ?t ?c WHERE {{ SERVICE <{SERVICE}> {{
  [] pgr:function pgr:pgr_dijkstraCost ; pgr:network <{network}> ; pgr:directed true ;
     pgr:start_vid {json.dumps(start)} ; pgr:end_vid {vs} ; {filt(vehicle, rules)}
     pgr:end_vid ?t ; pgr:agg_cost ?c . }} }}"""


async def timed(coro) -> tuple[float, object]:
    t0 = time.perf_counter()
    out = await coro
    return round(time.perf_counter() - t0, 3), out


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default="http://127.0.0.1:7878")
    ap.add_argument("--token", default="")
    ap.add_argument("--env", default="prod")
    ap.add_argument("--date", default=None, help="journey date (default today)")
    ap.add_argument("-n", type=int, default=40, help="points in the matrix")
    ap.add_argument("--seed", type=int, default=201)
    ap.add_argument("--tier", type=int, default=2)
    ap.add_argument("--country", default=None, help="IRI of a country: sample points from its edges only")
    ap.add_argument(
        "--energy", default="AC25", help="energy supply code of the train (concepts/energy-supply-systems/…)"
    )
    ap.add_argument("--repeat", type=int, default=3, help="warm runs")
    ap.add_argument("--timeout", type=float, default=600.0)
    a = ap.parse_args()

    tt = TripleTrail(Settings(tripletrail_url=a.url, tripletrail_token=a.token, request_timeout_s=a.timeout))
    day = a.date or validity.today()
    network = await build.network_for(tt, a.env, day)
    if network is None:
        sys.exit(f"no network for {day} in {a.env}")
    ds = net_dataset(a.env)
    all_points = sorted(r["v"] for r in await tt.select(ds, points_query(a.country), timeout=a.timeout))
    points = random.Random(a.seed).sample(all_points, min(a.n, len(all_points)))

    report: dict = {"env": a.env, "date": day, "network": network, "n": len(points), "candidates": len(all_points)}
    report["tier"], report["country"], report["energy"] = a.tier, a.country, a.energy

    secs, rows = await timed(tt.select(ds, matrix_query(network, points, None, None), timeout=a.timeout))
    report["matrix_unfiltered"] = {"s": secs, "pairs": len(rows)}

    router = TripleTrailRouter(tt)
    secs, vehicle = await timed(router.vehicle(a.env, train(a.energy), a.tier))
    rules = tiers.graph(a.tier)
    report["profile"] = {"s": secs, "vehicle": vehicle, "rules": rules}

    q = matrix_query(network, points, vehicle, rules)
    cold, rows = await timed(tt.select(ds, q, timeout=a.timeout))
    warm = [(await timed(tt.select(ds, q, timeout=a.timeout)))[0] for _ in range(a.repeat)]
    matrix = {(r["s"], r["t"]): float(r["c"]) for r in rows}
    report["matrix_filtered"] = {
        "cold_s": cold,
        "warm_s": warm,
        "warm_median_s": statistics.median(warm) if warm else None,
        "pairs": len(rows),
        "of_pairs": len(points) * (len(points) - 1),
    }

    queries = [one_to_many_query(network, p, points, vehicle, rules) for p in points]
    seq = time.perf_counter()
    for oq in queries:
        await tt.select(ds, oq, timeout=a.timeout)
    report["one_to_many_sequential_s"] = round(time.perf_counter() - seq, 3)
    secs, answers = await timed(asyncio.gather(*(tt.select(ds, oq, timeout=a.timeout) for oq in queries)))
    report["one_to_many_parallel_s"] = secs
    fallback = {(p, r["t"]): float(r["c"]) for p, rs in zip(points, answers, strict=True) for r in rs}
    report["one_to_many_pairs"] = len(fallback)
    report["agree"] = all(abs(matrix.get(k, -1) - c) < 1e-6 for k, c in fallback.items()) and len(fallback) == len(
        matrix
    )

    print(json.dumps(report, indent=2))
    await tt.aclose()


if __name__ == "__main__":
    asyncio.run(main())
