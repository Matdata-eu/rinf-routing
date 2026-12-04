"""FastAPI app. Endpoints are thin: validate, call the engine and journey modules, return models."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query

from . import __version__, datasets
from .config import get_settings
from .models import DatasetList, Environment, Health, JourneyRequest, JourneyResponse, Meta
from .network import sync
from .tripletrail import TripleTrail


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.tt = TripleTrail(settings)
    watcher = lock = None
    if settings.network_watch_s > 0 and (lock := sync.single_watcher(settings.network_lock_path)):
        # Rebuild each environment's routing network after a data sync (network/sync.py); one
        # uvicorn worker only.
        watcher = asyncio.create_task(
            sync.watch(
                app.state.tt,
                settings.atlas_dataset,
                settings.environments,
                settings.network_watch_s,
                routing_dataset=settings.app_dataset,
            )
        )
    yield
    if watcher:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
    if lock:
        lock.close()
    await app.state.tt.aclose()


app = FastAPI(
    title="RINF Routing planner",
    version=__version__,
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)


@app.get("/api/health", response_model=Health)
async def health() -> Health:
    ok = await app.state.tt.healthy()
    return Health(status="ok" if ok else "degraded", tripletrail=ok)


@app.get("/api/meta", response_model=Meta)
async def meta() -> Meta:
    s = app.state.settings
    return Meta(
        version=__version__,
        environments=[Environment(id=e, label=e.upper()) for e in s.environments],
        rules=[],  # filled from rules/rules.ttl by the rules module (phase 0 issue)
    )


@app.get("/api/datasets", response_model=DatasetList)
async def list_datasets(env: str = Query(description="Environment: prod or uat")) -> DatasetList:
    """The datasets of an environment, with the routing column (docs/api.md)."""
    s = app.state.settings
    if env not in s.environments:
        raise HTTPException(status_code=404, detail=f"Unknown environment {env!r}")
    return await datasets.datasets(app.state.tt, env, s.atlas_dataset, s.app_dataset)


@app.post("/api/journeys", response_model=JourneyResponse)
async def journeys(req: JourneyRequest) -> JourneyResponse:
    """Ranked plans from origin to destination (docs/api.md). Implemented in rinf_routing/journeys/."""
    raise HTTPException(status_code=501, detail="Not implemented yet")
