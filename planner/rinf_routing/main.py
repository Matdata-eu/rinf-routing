"""FastAPI app. Endpoints are thin: validate, call the engine and journey modules, return models."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from . import __version__
from .config import get_settings
from .models import CombinedTrain, Environment, Health, JourneyRequest, JourneyResponse, Meta, Train
from .rules import load_rules
from .train import TrainError, combine
from .tripletrail import TripleTrail


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    app.state.tt = TripleTrail(settings)
    yield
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


@app.post("/api/trains/combine", response_model=CombinedTrain)
async def trains_combine(train: Train) -> CombinedTrain:
    """A train's vehicles combined into one profile, with the vehicles that set each value
    (docs/api.md). Nothing is stored or logged (ADR 0007)."""
    try:
        return combine(load_rules(app.state.settings.rules_path), train)
    except TrainError as e:
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from None


@app.post("/api/journeys", response_model=JourneyResponse)
async def journeys(req: JourneyRequest) -> JourneyResponse:
    """Ranked plans from origin to destination (docs/api.md). Implemented in rinf_routing/journeys/."""
    raise HTTPException(status_code=501, detail="Not implemented yet")
