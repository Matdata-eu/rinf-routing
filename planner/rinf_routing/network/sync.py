"""Rebuild each environment's network after a data sync (issue #17).

The worker (RINF Atlas's, ADR 0002) records every graph it loads in its own dataset as a
``dcat:Dataset`` with ``atlas:env``, ``atlas:graph``, ``atlas:status`` and ``atlas:fingerprint``.
The data version of an environment is a hash of the (graph, fingerprint) pairs it has loaded.
The watcher compares it with the version the network was built from and rebuilds when they
differ, one environment at a time, logging the report. A date needs no rebuild: the network
holds every version, with one pgr:Network per validity window (issue #92).

Without worker records (no ``atlas`` dataset, or none for this environment: data loaded by hand,
the test fixtures) the version is a hash of the triple count of each data graph instead, so a
network built before a hand load is rebuilt after it. An environment without data graphs is not
built. Any other error reading the worker's records is raised, so the watcher retries next cycle
instead of building from a wrong version.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import logging
from datetime import datetime

from ..tripletrail import TripleTrail, TripleTrailError
from . import build, guard, pacing

log = logging.getLogger(__name__)

ATLAS = "https://rinf-atlas.matdata.eu/ns#"
EMPTY = "empty"


def version_of(pairs: list[tuple[str, str]], prefix: str = "sha256") -> str:
    if not pairs:
        return EMPTY
    h = hashlib.sha256("\n".join(f"{g} {f}" for g, f in sorted(pairs)).encode()).hexdigest()
    return f"{prefix}:{h[:16]}"


async def hand_loaded_version(tt: TripleTrail, env: str) -> str:
    """Version of data loaded without the worker: (graph, triple count) of every data graph."""
    rows = await tt.select(
        env,
        """SELECT ?g (COUNT(*) AS ?n) WHERE {
  GRAPH ?g { ?s ?p ?o }
} GROUP BY ?g""",
        timeout=build.BUILD_TIMEOUT_S,
    )
    return version_of([(r["g"], r["n"]) for r in rows], prefix="hand")


async def data_version(tt: TripleTrail, atlas_dataset: str, env: str) -> str:
    try:
        rows = await tt.select(
            atlas_dataset,
            f"""PREFIX atlas: <{ATLAS}>
PREFIX dcat: <http://www.w3.org/ns/dcat#>
SELECT ?graph ?fp WHERE {{
  ?d a dcat:Dataset ; atlas:env {json.dumps(env)} ; atlas:graph ?graph ;
     atlas:status "loaded" ; atlas:fingerprint ?fp .
}}""",
        )
    except TripleTrailError as e:
        if e.status != 404:
            raise
        rows = []  # no worker dataset
    if not rows:
        return await hand_loaded_version(tt, env)
    return version_of([(r["graph"], r["fp"]) for r in rows])


async def refresh(
    tt: TripleTrail,
    atlas_dataset: str,
    env: str,
    routing_dataset: str = build.ROUTING_DATASET,
    now: datetime | None = None,
    **kw,
) -> build.BuildReport | None:
    """Rebuild the network of ``env`` when its data changed since the last build. Returns the
    report of a build, or None when the network was up to date or the rebuild waits for the
    build window (RR_BUILD_WINDOW, #436; ``now`` is for tests)."""
    current = await data_version(tt, atlas_dataset, env)
    if current == EMPTY:
        log.debug("network %s: no data graphs yet, nothing to build", env)
        return None
    built = await build.built_version(tt, env, routing_dataset)
    if built == current:
        return None
    pace = kw.get("pace") or pacing.Pacing()
    if built is not None and not pace.in_window(now):
        log.debug("network %s: data version %s waits for the build window %s", env, current, pace.window)
        return None
    # A build the guard rejected is not tried again for the same data, unless forced (#431).
    if not guard.Thresholds().force and await build.built_version(tt, env, routing_dataset, rejected=True) == current:
        log.debug("network %s: the build of %s was rejected; waiting for new data or RR_BUILD_FORCE", env, current)
        return None
    log.info("network %s: data version %s, built from %s: rebuilding", env, current, built)
    return await build.build(tt, env, current, routing_dataset=routing_dataset, **kw)


async def watch(
    tt: TripleTrail,
    atlas_dataset: str,
    envs: tuple[str, ...],
    every_s: float,
    routing_dataset: str = build.ROUTING_DATASET,
) -> None:
    """Refresh every environment now and then every ``every_s`` seconds, until cancelled."""
    while True:
        for env in envs:
            try:
                await refresh(tt, atlas_dataset, env, routing_dataset)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("network %s: refresh failed, retrying in %.0f s", env, every_s)
        await asyncio.sleep(every_s)


def single_watcher(lock_path: str):
    """An open, exclusively locked file when this process should run the watcher, else None.

    uvicorn runs several worker processes; only the one holding the lock rebuilds networks. The
    lock is released when the process exits (keep the returned file open until then).
    """
    f = open(lock_path, "w")  # noqa: SIM115 - held for the life of the process
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f
