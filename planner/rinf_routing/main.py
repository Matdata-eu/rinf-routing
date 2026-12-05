"""FastAPI app. Endpoints are thin: validate, call the engine and journey modules, return models."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import __version__, api, datasets, drivers, eratv, limits, ops, warmup
from .config import get_settings
from .engine.snapper import NetworkSnapper
from .engine.stopgap.diagnoser import StopgapDiagnoser
from .engine.stopgap.reporter import StopgapReporter, TrainValueError
from .engine.stopgap.staged import StopgapStagedSearch
from .engine.tt_router import DateOutOfRange, TripleTrailRouter
from .journeys import candidates, compare, search
from .meta import MetaBuilder, etag
from .models import (
    ChangeDates,
    CombinedTrain,
    CompareRequest,
    CompareResponse,
    CoverRequest,
    CoverResponse,
    DatasetList,
    Diagnosis,
    Environment,
    ErrorBody,
    Facility,
    Health,
    JourneyRequest,
    JourneyResponse,
    Limits,
    Meta,
    NetworkEdge,
    NetworkEdgeRequest,
    NetworkLevels,
    NetworkLevelsRequest,
    NetworkReady,
    Place,
    Ready,
    RejectedBuild,
    Train,
)
from .network import build, facilities, pacing, places, rule_data, sync, validity, view
from .network.build import SCHEMA_VERSION
from .network.queries import HYBRID, RR, net_dataset, network_graph, rejected_graph
from .rules import load_rules
from .train import TrainError, combine
from .tripletrail import TripleTrail, TripleTrailError

log = logging.getLogger("rinf_routing")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    ops.configure_logging(settings.log_format, settings.log_level)
    app.state.settings = settings
    app.state.heavy = limits.Heavy(settings.max_heavy_requests, settings.heavy_wait_s)
    app.state.networks_read = 0.0  # when /metrics last read the network builds (time.monotonic)
    app.state.tt = TripleTrail(settings)
    app.state.engine = None  # snapper, router and reporter, made on the first journey request
    watcher = lock = None
    pacing.Pacing()  # a malformed RR_BUILD_WINDOW stops the start, not every rebuild (#436)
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
    # Warm up before taking requests (#394): uvicorn only hands a worker connections once this
    # startup has returned, so a cold worker stays out of rotation.
    app.state.warm = await _warm_up()
    rewarm = asyncio.create_task(_rewarm()) if settings.network_watch_s > 0 else None
    yield
    for task in (watcher, rewarm):
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    if lock:
        lock.close()
    await app.state.tt.aclose()


app = FastAPI(
    license_info={"name": "Proprietary. Copyright Matdata, all rights reserved."},
    title="RINF Routing planner",
    version=__version__,
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)


def _openapi() -> dict:
    """The OpenAPI document, versioned and marked by the API contract (#404, api.py)."""
    if app.openapi_schema is None:
        app.openapi_schema = api.mark(FastAPI.openapi(app))
    return app.openapi_schema


app.openapi = _openapi
app.include_router(eratv.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """A 422 says where and why a value is wrong, never the value: FastAPI's default copies each
    invalid value into ``input`` (and some into ``ctx``), and a driver's name or competence must
    never come back in an error (ADR 0007, 0016; #381). Applies to every route: a request body
    is the user's, and errors can end up in logs."""
    detail = [{k: e[k] for k in ("type", "loc", "msg") if k in e} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(detail)})


# Outermost last: the access log and metrics also see what the limits refuse (#289).
app.add_middleware(limits.BodyLimit)
app.add_middleware(limits.RateLimit)
app.middleware("http")(ops.access_middleware)


# The endpoints that route or evaluate: a few at a time per worker (RR_MAX_HEAVY_REQUESTS, #289).
HEAVY = Depends(limits.heavy)
# The 503s, each with a machine-readable reason (docs/api.md "Errors", #411).
UNAVAILABLE = {503: {"model": ErrorBody, "description": "reason busy, tripletrail or not_built; with Retry-After"}}
NOT_BUILT_RETRY_S = 60


@app.exception_handler(limits.ApiError)
async def _api_error(request: Request, exc: limits.ApiError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail, "reason": exc.reason}, exc.status_code, headers=exc.headers)


def _tripletrail_down() -> limits.ApiError:
    return limits.ApiError(503, "TripleTrail is unreachable", "tripletrail", headers={"Retry-After": "10"})


async def _unless_not_built(env: str) -> None:
    """A place that does not snap, or a date before the first network, may only mean that the
    environment has no routing network yet (a new stack before its first build, #299): then a
    503 with reason not_built, not a 404 or 422 that blames the request."""
    try:
        built = await build.any_network(app.state.tt, env)
    except (TripleTrailError, httpx.HTTPError):
        return
    if not built:
        raise limits.ApiError(
            503,
            f"the routing network of {env} is not built yet",
            "not_built",
            headers={"Retry-After": str(NOT_BUILT_RETRY_S)},
        )


@app.get("/healthz", tags=["operations"])
async def healthz() -> dict[str, str]:
    """Liveness (#288): the process answers. TripleTrail is not asked; see /readyz."""
    return {"status": "ok", "version": __version__}


async def _networks(fresh: bool = False) -> list[NetworkReady]:
    """Each environment's network build, read from the routing dataset; sets the network gauges.
    With ``fresh``, also whether it was built from the data TripleTrail holds now (#299)."""
    s = app.state.settings
    out = []
    for env in s.environments:
        rows = await app.state.tt.select(
            s.app_dataset,
            f"""SELECT ?v ?s ?at ?report WHERE {{ GRAPH <{network_graph(env)}> {{ <{HYBRID}> <{RR}dataVersion> ?v
  OPTIONAL {{ <{HYBRID}> <{RR}schemaVersion> ?s }} OPTIONAL {{ <{HYBRID}> <{RR}builtAt> ?at }}
  OPTIONAL {{ <{HYBRID}> <{RR}buildReport> ?report }} }} }}""",
        )
        if not rows:
            out.append(NetworkReady(env=env, built=False))
            continue
        r = rows[0]
        try:
            seconds = json.loads(r["report"]).get("seconds") if r.get("report") else None
        except ValueError:
            seconds = None
        schema = int(r["s"]) if (r.get("s") or "").isdigit() else None
        ops.observe_network(env, seconds, r.get("at"))
        rejected = await _rejected(env, r.get("at"))
        ops.observe_rejected(env, bool(rejected and rejected.latest))
        up_to_date = None
        if fresh:
            up_to_date = schema == SCHEMA_VERSION and r["v"] == await sync.data_version(
                app.state.tt, s.atlas_dataset, env
            )
        out.append(
            NetworkReady(
                env=env,
                built=True,
                data_version=r["v"],
                schema_version=schema,
                current_schema=schema == SCHEMA_VERSION,
                built_at=r.get("at"),
                build_seconds=seconds,
                up_to_date=up_to_date,
                last_rejected=rejected,
            )
        )
    return out


async def _rejected(env: str, built_at: str | None) -> RejectedBuild | None:
    """The last build the build guard rejected (#431), from its report in the routing dataset."""
    rows = await app.state.tt.select(
        app.state.settings.app_dataset,
        f"""SELECT ?report WHERE {{ GRAPH <{rejected_graph(env)}> {{ <{HYBRID}> <{RR}buildReport> ?report }} }}""",
    )
    try:
        report = json.loads(rows[0]["report"]) if rows else None
    except ValueError:
        report = None
    if not report:
        return None
    started = report.get("started_at")
    return RejectedBuild(
        data_version=report.get("data_version", ""),
        schema_version=report.get("schema_version"),
        started_at=started,
        reasons=report.get("rejected") or [],
        latest=bool(started and (not built_at or _instant(started) > _instant(built_at))),
    )


def _instant(iso: str) -> datetime:
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


@app.get("/readyz", response_model=Ready, tags=["operations"], responses={503: {"model": Ready}})
async def readyz(
    response: Response,
    fresh: bool = Query(
        False,
        description="Also require every network to be built by this planner's code from the data "
        "TripleTrail holds now, i.e. no rebuild is due or running (#299). Costs a data version "
        "query per environment, so leave it off for frequent health checks.",
    ),
) -> Ready:
    """Readiness (#288): TripleTrail answers and every environment has a routing network, with
    the versions it was built from. 503 when not ready."""
    ok = await app.state.tt.healthy()
    networks: list[NetworkReady] = []
    if ok:
        try:
            networks = await _networks(fresh)
        except (TripleTrailError, httpx.HTTPError):
            ok = False
    ready = ok and all(n.built and (not fresh or n.up_to_date) for n in networks)
    if not ready:
        response.status_code = 503
    return Ready(status="ready" if ready else "not_ready", version=__version__, tripletrail=ok, networks=networks)


@app.get("/metrics", tags=["operations"], include_in_schema=False)
async def metrics() -> Response:
    """Prometheus metrics (#288, docs/operations.md). The network gauges are refreshed from
    TripleTrail at most once a minute."""
    if time.monotonic() - getattr(app.state, "networks_read", 0.0) > 60:
        app.state.networks_read = time.monotonic()
        with contextlib.suppress(TripleTrailError, httpx.HTTPError):
            await _networks()
    return ops.metrics_response()


@app.get("/api/health", response_model=Health)
async def health() -> Health:
    ok = await app.state.tt.healthy()
    return Health(status="ok" if ok else "degraded", tripletrail=ok)


def _meta_builder() -> MetaBuilder:
    if getattr(app.state, "meta", None) is None:
        app.state.meta = MetaBuilder(rule_data.read_rules())
    return app.state.meta


REBUILDING_TTL_S = 30


async def _rebuilding() -> dict[str, bool]:
    """Per environment, whether its network is not built or not up to date (/readyz?fresh=true),
    read at most every REBUILDING_TTL_S per worker: it costs a data version query each (#411).
    Unknown (TripleTrail down) counts as not rebuilding."""
    now = time.monotonic()
    cached = getattr(app.state, "rebuilding", None)
    if cached and now - cached[0] < REBUILDING_TTL_S:
        return cached[1]
    try:
        out = {n.env: not (n.built and n.up_to_date) for n in await _networks(fresh=True)}
    except (TripleTrailError, httpx.HTTPError):
        out = {}
    app.state.rebuilding = (now, out)
    return out


@app.get("/api/meta", response_model=Meta)
async def meta(request: Request, response: Response) -> Meta | Response:
    """Environments and rules, with the vehicle parameters each rule reads (docs/api.md).
    Served with an ETag; the ERA code lists are added once TripleTrail answers."""
    s = app.state.settings
    builder = _meta_builder()
    if s.environments:
        await builder.load_vocabulary(app.state.tt, s.environments[0])
    rebuilding = await _rebuilding()
    out = Meta(
        version=__version__,
        api_version=api.API_VERSION,
        demo=s.demo,
        environments=[
            Environment(
                id=e,
                label=e.upper(),
                rebuilding=rebuilding.get(e, False),
                describe_url=s.describe_url(e),
                routebook_url=s.routebook_url(e),
            )
            for e in s.environments
        ],
        rules=builder.rule_infos(),
        inputs=builder.input_infos(),
        limits=Limits(
            max_handovers=s.limit_max_handovers,
            compare_trains=s.limit_compare_trains,
            drivers=s.drivers_enabled,
            exports=s.exports_enabled,
        ),
    )
    tag = etag(out)
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers={"ETag": tag})
    response.headers["ETag"] = tag
    return out


@app.get("/api/datasets", response_model=DatasetList)
async def list_datasets(env: str = Query(description="Environment: prod or uat")) -> DatasetList:
    """The datasets of an environment, with the routing column (docs/api.md)."""
    s = app.state.settings
    if env not in s.environments:
        raise HTTPException(status_code=404, detail=f"Unknown environment {env!r}")
    return await datasets.datasets(app.state.tt, env, s.atlas_dataset, s.app_dataset)


@app.get("/api/datasets/{env}/change-dates", response_model=ChangeDates, response_model_by_alias=True)
async def change_dates(
    env: str,
    from_date: str | None = Query(None, alias="from", description="YYYY-MM-DD, default today (UTC)"),
    until: str = Query(validity.CHANGE_DATES_UNTIL, description="YYYY-MM-DD, last date covered"),
) -> ChangeDates:
    """The dates on which the network changes (an element, point or track becomes or stops being
    valid), each with how many entities start and end: a date picker marks them (docs/api.md, #94)."""
    s = app.state.settings
    if env not in s.environments:
        raise HTTPException(status_code=404, detail=f"Unknown environment {env!r}")
    frm, last = _day(from_date) or validity.today(), _day(until)
    return await datasets.change_dates(app.state.tt, env, s.app_dataset, frm, last)


@app.post("/api/trains/combine", response_model=CombinedTrain)
async def trains_combine(train: Train) -> CombinedTrain:
    """A train's vehicles combined into one profile, with the vehicles that set each value
    (docs/api.md). Nothing is stored or logged (ADR 0007)."""
    try:
        return combine(load_rules(app.state.settings.rules_path), train)
    except TrainError as e:
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from None


def _engine() -> tuple[NetworkSnapper, TripleTrailRouter, StopgapReporter]:
    """The journey engine, made on first use and kept for the process: the rules file is read
    once, so a changed rules.ttl takes a restart (as a network rebuild does)."""
    s = app.state
    if s.engine is None:
        rules_ttl = Path(s.settings.rules_path).read_text()
        s.engine = (
            NetworkSnapper(s.tt),
            TripleTrailRouter(s.tt, rules_ttl),
            StopgapReporter(s.tt, rules_ttl, s.settings.app_dataset),
        )
    return s.engine


async def _warm_up() -> dict[str, str | None]:
    """Plan the warm-up journeys (#394) on every environment whose network is built. Returns the
    build time of each environment warmed, so that ``_rewarm`` sees the next build."""
    s = app.state.settings
    entries = warmup.read(s.warmup_path)
    if not entries or s.warmup_timeout_s <= 0:
        return {}
    try:
        built = {n.env: n.built_at for n in await _networks() if n.built}
    except (TripleTrailError, httpx.HTTPError) as e:
        log.warning("warm-up skipped: %s", e)
        return {}

    async def find(env: str, name: str) -> list[Place]:
        return await places.search(app.state.tt, env, name, 10)

    async def journey(req: JourneyRequest) -> object:
        return await search.search(req, *_engine(), staging=_staging(), changes=search.Changes(app.state.tt))

    await warmup.run(entries, built, find, journey, s.warmup_timeout_s)
    return built


async def _rewarm() -> None:
    """Warm up again after a network build (#394): the build changes the network that
    TripleTrail pages in and drops the Reporter cache (#365). Every worker checks for itself,
    every RR_NETWORK_WATCH_S."""
    while True:
        await asyncio.sleep(app.state.settings.network_watch_s)
        try:
            built = {n.env: n.built_at for n in await _networks() if n.built}
        except (TripleTrailError, httpx.HTTPError):
            continue
        if any(at != app.state.warm.get(env) for env, at in built.items()):
            app.state.warm = await _warm_up()


@app.post("/api/journeys", response_model=JourneyResponse, dependencies=[HEAVY], responses=UNAVAILABLE)
async def journeys(req: JourneyRequest) -> JourneyResponse:
    """Ranked plans from origin to destination, best first, the shortest route always included
    (docs/api.md, ADR 0014)."""
    _within_limits(req)
    try:
        resp = await search.search(req, *_engine(), staging=_staging(), changes=search.Changes(app.state.tt))
        ops.observe_search(resp.timings_ms)
        stops = [p for plan in resp.plans for leg in plan.legs for p in leg.places]
        found = [f for plan in resp.plans for leg in plan.legs for seg in leg.segments for f in seg.findings]
        tt = app.state.tt
        resp.datasets, graphs = await asyncio.gather(  # side by side (#275)
            datasets.used(tt, req.env, app.state.settings.atlas_dataset, stops),
            datasets.of_elements(tt, req.env, net_dataset(req.env), [e for f in found for e in f.elements[:1]]),
        )
        for f in found:
            f.dataset = graphs.get(f.elements[0]) if f.elements else None
        return resp
    except places.NotSnappable as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=404, detail=str(e)) from e
    except DateOutOfRange as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=422, detail=str(e)) from e
    except (TrainError, TrainValueError) as e:  # a vehicle value a rule cannot take (a deceleration of 0)
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from e
    except httpx.TransportError as e:
        raise _tripletrail_down() from e


@app.post("/api/journeys/compare", response_model=CompareResponse, dependencies=[HEAVY], responses=UNAVAILABLE)
async def journeys_compare(req: CompareRequest) -> CompareResponse:
    """One journey for up to five trains: each train's best plan and level, and the rules whose
    result differs between them (docs/api.md, #160)."""
    _within_limits(req)
    s = app.state.settings
    if len(req.trains) > s.limit_compare_trains:
        raise HTTPException(status_code=403, detail=f"This instance compares at most {s.limit_compare_trains} trains")
    try:
        return await compare.compare(req, *_engine())
    except places.NotSnappable as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=404, detail=str(e)) from e
    except DateOutOfRange as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=422, detail=str(e)) from e
    except (TrainError, TrainValueError) as e:
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from e
    except httpx.TransportError as e:
        raise _tripletrail_down() from e


def _within_limits(req: JourneyRequest) -> None:
    """403 for a journey past what this instance offers (#361, RR_LIMIT_*; /api/meta lists them)."""
    most = app.state.settings.limit_max_handovers
    if req.options.max_handovers > most:
        raise HTTPException(status_code=403, detail=f"This instance plans journeys with at most {most} handovers")


def _staging() -> search.Staging:
    """The staged search (ADR 0015): one cost matrix per train, handover places near the route."""
    snapper, router, _ = _engine()
    tt, settings = app.state.tt, app.state.settings

    async def handover_places(env, origin, destination, line, req):
        return await candidates.candidates(
            tt,
            snapper,
            env,
            origin,
            destination,
            line,
            req.options,
            settings.handover_corridor_km,
            day=req.date,
            user=req.facilities,
        )

    return search.Staging(StopgapStagedSearch(tt, router, settings), handover_places)


def _diagnoser() -> tuple[NetworkSnapper, StopgapDiagnoser]:
    snapper, router, reporter = _engine()
    return snapper, StopgapDiagnoser(app.state.tt, router, reporter)


@app.post("/api/journeys/diagnose", response_model=Diagnosis, dependencies=[HEAVY], responses=UNAVAILABLE)
async def journeys_diagnose(req: JourneyRequest) -> Diagnosis:
    """Where and why the network is cut for the main train, at the search tier the options
    accept (docs/api.md). Stopgap until tripletrail#945."""
    _within_limits(req)
    try:
        return await search.diagnose(req, *_diagnoser(), app.state.tt)
    except places.NotSnappable as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=404, detail=str(e)) from e
    except DateOutOfRange as e:
        await _unless_not_built(req.env)
        raise HTTPException(status_code=422, detail=str(e)) from e
    except (TrainError, TrainValueError) as e:  # a vehicle value a rule cannot take (a deceleration of 0)
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from e
    except httpx.TransportError as e:
        raise _tripletrail_down() from e


@app.post("/api/network/levels", response_model=NetworkLevels, dependencies=[HEAVY])
async def network_levels(req: NetworkLevelsRequest) -> NetworkLevels:
    """The Network view (#158): the routed edges in a bbox on a date, each with the train's level
    on its track (docs/api.md)."""
    try:
        view.bbox_polygon(req.bbox)  # refuses a bbox that is not [west, south, east, north]
    except view.BadBox as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    try:
        # The profile is the same for every tier (only the rules graph differs); tier 2 is any
        # tier below 5, for which vehicle() writes it and returns its IRI.
        profile = await _engine()[1].vehicle(req.env, req.train, 2) if req.train else None
        out = await view.levels(app.state.tt, req.env, profile, req.bbox, req.date or validity.today(), req.limit)
        return NetworkLevels.model_validate(out)
    except (TrainError, TrainValueError) as e:
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from e
    except httpx.TransportError as e:
        raise _tripletrail_down() from e
    except TripleTrailError as e:  # a query or the SHACL validation failed upstream
        raise HTTPException(status_code=502, detail=f"TripleTrail: {e}") from e


@app.post("/api/network/edge", response_model=NetworkEdge, dependencies=[HEAVY])
async def network_edge(req: NetworkEdgeRequest) -> NetworkEdge:
    """One edge of the Network view explained for a train (#222): its level and findings, as a
    plan's segment over that edge shows them (docs/api.md)."""
    _, _, reporter = _engine()
    try:
        out = await view.edge(app.state.tt, reporter, req.env, req.id, req.train, req.date or validity.today())
        return NetworkEdge.model_validate(out)
    except view.NoSuchEdge as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (TrainError, TrainValueError) as e:
        raise HTTPException(status_code=422, detail=f"bad train: {e}") from e
    except httpx.TransportError as e:
        raise _tripletrail_down() from e
    except TripleTrailError as e:
        raise HTTPException(status_code=502, detail=f"TripleTrail: {e}") from e


def _env(env: str) -> str:
    if env not in app.state.settings.environments:
        raise HTTPException(status_code=422, detail=f"unknown environment {env!r}")
    return env


def _day(date: str | None) -> str | None:
    if date is None:
        return None
    try:
        return validity.iso_day(date)
    except validity.InvalidDate as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


DATE_QUERY = Query(
    None, description="ISO date (YYYY-MM-DD): only places valid that day, as the journey's network (default today)"
)


@app.get("/api/places", response_model=list[Place])
async def search_places(
    q: str = Query(min_length=1, max_length=100, description="Name or code (UOPID) of an operational point"),
    env: str = "prod",
    limit: int = Query(10, ge=1, le=50),
    date: str | None = DATE_QUERY,
) -> list[Place]:
    """Operational points by name or code valid on the date, best first; an exact code ranks first."""
    return await places.search(app.state.tt, _env(env), q, limit, _day(date))


@app.get("/api/places/nearest", response_model=Place)
async def nearest_place(
    lon: float = Query(ge=-180, le=180),
    lat: float = Query(ge=-90, le=90),
    env: str = "prod",
    date: str | None = DATE_QUERY,
) -> Place:
    """The operational point on the routing network nearest a map position (a map click), valid on the date."""
    try:
        snap = await places.snap_position(app.state.tt, _env(env), lon, lat, _day(date))
    except places.NotSnappable as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return snap.place


@app.get("/api/facilities", response_model=list[Facility])
async def list_facilities(env: str = "prod") -> list[Facility]:
    """Curated facilities matched to the environment's operational points by the last network
    build (ADR 0015, docs/api.md)."""
    _env(env)
    try:
        return [Facility.model_validate(f) for f in await facilities.listed(app.state.tt, env)]
    except httpx.TransportError as e:
        raise _tripletrail_down() from e
    except TripleTrailError as e:
        raise HTTPException(status_code=502, detail=f"TripleTrail: {e}") from e


def _drivers_offered() -> None:
    """403 where this instance does not offer the driver analysis (#361, RR_DRIVERS=0), before the
    body is read, so that no driver data is even parsed."""
    if not app.state.settings.drivers_enabled:
        raise HTTPException(status_code=403, detail="This instance does not offer the driver analysis")


@app.post("/api/drivers/cover", response_model=CoverResponse, dependencies=[Depends(_drivers_offered), HEAVY])
async def drivers_cover(req: CoverRequest) -> CoverResponse:
    """Which drivers can take which part of a plan (ADR 0016, #233). Driver records are personal
    data: the body is never logged, stored or cached, and no error names a driver."""
    _env(req.env)
    return drivers.cover(req)
