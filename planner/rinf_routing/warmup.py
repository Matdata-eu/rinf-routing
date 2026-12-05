"""Warm-up (#394): before a uvicorn worker takes requests, and again after each network build, it
plans a few representative journeys (data/warmup.json), so that TripleTrail's store pages and the
worker's own Reporter cache (#365) are warm and the first user does not wait for them.

A worker only accepts connections once the app's startup has finished, so a warm-up that runs
inside the startup keeps a cold worker out of rotation. It is bounded (RR_WARMUP_TIMEOUT_S) and
skips an environment whose network is not built yet, so a fresh stack starts at once."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from .models import JourneyRequest, Place, PlaceRef, Train

log = logging.getLogger("rinf_routing.warmup")


@dataclass(frozen=True)
class Entry:
    """One warm-up journey: place names, resolved with the planner's own place search."""

    env: str
    origin: str
    destination: str
    train: Train


def read(path: str | Path) -> list[Entry]:
    """The warm-up journeys of a JSON file: a list of {env, origin, destination, train}. A missing
    file is no warm-up."""
    p = Path(path)
    if not p.is_file():
        return []
    return [
        Entry(e.get("env", "prod"), e["origin"], e["destination"], Train.model_validate(e["train"]))
        for e in json.loads(p.read_text())
    ]


Search = Callable[[str, str], Awaitable[list[Place]]]  # (env, name) -> places, best first
Journey = Callable[[JourneyRequest], Awaitable[object]]


async def _place(search: Search, env: str, name: str) -> str:
    hits = await search(env, name)
    if not hits:
        raise LookupError(f"no place called {name!r} on {env}")
    exact = [h for h in hits if (h.label or "").casefold() == name.casefold()]
    return (exact or hits)[0].iri


async def run(
    entries: Iterable[Entry], envs: Iterable[str], search: Search, journey: Journey, timeout_s: float
) -> list[dict]:
    """Plan each entry whose environment is in ``envs`` (those with a built network), one after
    the other, within ``timeout_s`` in all. Returns what each took; a failure is logged and
    skipped, never raised: a warm-up must not keep the planner from starting."""
    todo = [e for e in entries if e.env in set(envs)]
    out: list[dict] = []
    if not todo or timeout_s <= 0:
        return out

    async def all_of() -> None:
        for e in todo:
            t0 = time.perf_counter()
            row = {"env": e.env, "journey": f"{e.origin} to {e.destination}", "train": e.train.id}
            try:
                req = JourneyRequest(
                    env=e.env,
                    origin=PlaceRef(iri=await _place(search, e.env, e.origin)),
                    destination=PlaceRef(iri=await _place(search, e.env, e.destination)),
                    trains=[e.train],
                )
                await journey(req)
                row["ok"] = True
            except Exception as err:  # noqa: BLE001 - logged; the planner starts anyway
                row.update(ok=False, error=f"{type(err).__name__}: {err}"[:300])
            row["seconds"] = round(time.perf_counter() - t0, 2)
            out.append(row)

    try:
        await asyncio.wait_for(all_of(), timeout_s)
    except TimeoutError:
        out.append({"ok": False, "error": f"warm-up stopped after {timeout_s:g} s"})
    for row in out:
        log.info("warm-up", extra={"warmup": row})
    return out


def first_requests(url: str, entries: list[Entry], repeat: int, timeout_s: float = 120) -> list[dict]:
    """Time each warm-up journey through the planner's API, ``repeat`` times, each on a new
    connection, so that the requests spread over the uvicorn workers. For the staging gate: the
    first requests after a restart, which a warmed worker answers at steady-state speed (#394)."""
    import httpx

    rows = []
    for e in entries:
        for n in range(repeat):
            with httpx.Client(base_url=url, timeout=timeout_s) as c:
                t0 = time.perf_counter()
                ends = []
                for name in (e.origin, e.destination):
                    hits = c.get("/api/places", params={"q": name, "env": e.env}).raise_for_status().json()
                    exact = [h for h in hits if h["label"].casefold() == name.casefold()]
                    ends.append({"iri": (exact or hits)[0]["iri"]})
                body = {
                    "env": e.env,
                    "origin": ends[0],
                    "destination": ends[1],
                    "trains": [e.train.model_dump(mode="json", exclude_none=True)],
                }
                t1 = time.perf_counter()
                r = c.post("/api/journeys", json=body)
                rows.append(
                    {
                        "journey": f"{e.origin} to {e.destination}",
                        "train": e.train.id,
                        "request": n + 1,
                        "status": r.status_code,
                        "places_s": round(t1 - t0, 2),
                        "journey_s": round(time.perf_counter() - t1, 2),
                    }
                )
    return rows


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description=first_requests.__doc__)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--file", default="/app/data/warmup.json")
    ap.add_argument("--repeat", type=int, default=1, help="requests per journey; use RR_WORKERS or more")
    ap.add_argument("--budget", type=float, default=0, help="fail when a journey takes longer (s); 0: report only")
    a = ap.parse_args(argv)
    rows = first_requests(a.url, read(a.file), a.repeat)
    print("| journey | train | request | status | places s | journey s |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print(
            f"| {r['journey']} | {r['train']} | {r['request']} | {r['status']} | {r['places_s']} | {r['journey_s']} |"
        )
    bad = [r for r in rows if r["status"] != 200 or (a.budget and r["journey_s"] > a.budget)]
    if bad:
        print(f"\n{len(bad)} request(s) failed or took longer than {a.budget:g} s")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
