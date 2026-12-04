"""Rebuild each environment's network after a data sync (issue #17).

The worker (RINF Atlas's, ADR 0002) records every graph it loads in its own dataset as a
``dcat:Dataset`` with ``atlas:env``, ``atlas:graph``, ``atlas:status`` and ``atlas:fingerprint``.
The data version of an environment is a hash of the (graph, fingerprint) pairs it has loaded.
The watcher compares it with the version the network was built from and rebuilds when they
differ, one environment at a time, logging the report. Without worker records (a dataset loaded
by hand, the test fixtures) the version is ``manual``: the network is built once and then kept.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import logging

from ..tripletrail import TripleTrail
from . import build

log = logging.getLogger(__name__)

ATLAS = "https://rinf-atlas.matdata.eu/ns#"
MANUAL = "manual"


def version_of(pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return MANUAL
    h = hashlib.sha256("\n".join(f"{g} {f}" for g, f in sorted(pairs)).encode()).hexdigest()
    return f"sha256:{h[:16]}"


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
    except Exception as e:  # no worker dataset: hand-loaded data
        log.debug("no worker state for %s: %s", env, e)
        return MANUAL
    return version_of([(r["graph"], r["fp"]) for r in rows])


async def refresh(tt: TripleTrail, atlas_dataset: str, env: str, **kw) -> build.BuildReport | None:
    """Rebuild the network of ``env`` when its data changed since the last build. Returns the
    report of a build, or None when the network was up to date."""
    current = await data_version(tt, atlas_dataset, env)
    built = await build.built_version(tt, env)
    if built == current:
        return None
    log.info("network %s: data version %s, built from %s: rebuilding", env, current, built)
    return await build.build(tt, env, current, **kw)


async def watch(tt: TripleTrail, atlas_dataset: str, envs: tuple[str, ...], every_s: float) -> None:
    """Refresh every environment now and then every ``every_s`` seconds, until cancelled."""
    while True:
        for env in envs:
            try:
                await refresh(tt, atlas_dataset, env)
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
