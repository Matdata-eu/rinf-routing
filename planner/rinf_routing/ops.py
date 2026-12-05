"""Running the planner in production (#288): liveness and readiness, Prometheus metrics and
structured JSON logs.

Privacy (ADR 0016): nothing here logs or labels a request body, a query string, a train, a
vehicle or a driver. Access logs carry the route template (``/api/datasets/{env}/change-dates``),
never the raw path; metric labels come from fixed sets (route templates, stage names, TripleTrail
operations, environments from the settings).
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
)
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_OK = re.compile(r"[A-Za-z0-9._-]{1,64}")

log = logging.getLogger("rinf_routing.access")

# --- Metrics -----------------------------------------------------------------------------
# With several uvicorn workers, set PROMETHEUS_MULTIPROC_DIR (the Docker image does) so that
# /metrics adds up every worker; gauges then keep the most recent value of any worker.

_LATENCY = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 10, 30, 60)

HTTP_REQUESTS = Counter("rr_http_requests", "HTTP requests by route template and status", ["method", "route", "status"])
HTTP_SECONDS = Histogram(
    "rr_http_request_duration_seconds", "HTTP request time by route template", ["method", "route"], buckets=_LATENCY
)
SEARCH_STAGE_SECONDS = Histogram(
    "rr_search_stage_seconds",
    "Journey search stages: snap, tier_1 to tier_5, route, report (the Reporter), staged, total",
    ["stage"],
    buckets=_LATENCY,
)
TT_SECONDS = Histogram(
    "rr_tripletrail_request_seconds",
    "TripleTrail requests by operation (query, update, shacl, data) and outcome (ok, error, unreachable)",
    ["operation", "outcome"],
    buckets=_LATENCY,
)
NETWORK_BUILD_SECONDS = Gauge(
    "rr_network_build_seconds", "How long the last network build took", ["env"], multiprocess_mode="mostrecent"
)
NETWORK_BUILT_AT = Gauge(
    "rr_network_built_timestamp_seconds",
    "When the network in use was built (Unix time); its age is time() minus this",
    ["env"],
    multiprocess_mode="mostrecent",
)

NETWORK_BUILD_REJECTED = Gauge(
    "rr_network_build_rejected",
    "1 when the last network build was rejected as clearly worse than the network in use (#431)",
    ["env"],
    multiprocess_mode="mostrecent",
)

# Search timings that become metrics; the others (train_<id>, ...) name what the user sent.
STAGES = {
    "snap": "snap",
    **{f"tier_{t}": f"tier_{t}" for t in range(1, 6)},
    "route": "route",
    "report": "report",
    "staged_search": "staged",
    "total": "total",
}


def observe_search(timings_ms: dict[str, float]) -> None:
    for key, stage in STAGES.items():
        if key in timings_ms:
            SEARCH_STAGE_SECONDS.labels(stage).observe(timings_ms[key] / 1000)


def observe_network(env: str, seconds: float | None, built_at: str | None) -> None:
    if seconds is not None:
        NETWORK_BUILD_SECONDS.labels(env).set(seconds)
    if built_at:
        try:
            when = datetime.fromisoformat(built_at.replace("Z", "+00:00"))
        except ValueError:
            return
        NETWORK_BUILT_AT.labels(env).set((when if when.tzinfo else when.replace(tzinfo=UTC)).timestamp())


def observe_rejected(env: str, rejected: bool) -> None:
    NETWORK_BUILD_REJECTED.labels(env).set(1 if rejected else 0)


def metrics_response() -> Response:
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
        body = generate_latest(registry)
    else:
        body = generate_latest()
    return Response(body, media_type=CONTENT_TYPE_LATEST)


# --- Logs --------------------------------------------------------------------------------

# Extra record fields a log line may carry; anything else passed as ``extra`` is left out.
_FIELDS = ("method", "route", "status", "duration_ms", "env")


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message, request_id and the access fields."""

    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if rid := REQUEST_ID.get():
            out["request_id"] = rid
        for f in _FIELDS:
            if f in record.__dict__:
                out[f] = record.__dict__[f]
        if record.exc_info:
            out["error"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging(fmt: str = "json", level: str = "INFO") -> None:
    """Root logger to stderr, as JSON (``RR_LOG_FORMAT=json``, the default) or as text. Uvicorn's
    own loggers go through it; its access log is off, because it logs the raw path and query
    string: ``access_middleware`` logs the route template instead."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        JsonFormatter() if fmt == "json" else logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    handler._rr = True  # type: ignore[attr-defined]  # ours: replaced on the next call, others kept
    root = logging.getLogger()
    root.handlers[:] = [h for h in root.handlers if not getattr(h, "_rr", False)] + [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    access = logging.getLogger("uvicorn.access")
    access.handlers[:] = []
    access.propagate = False
    access.disabled = True


def _route(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


async def access_middleware(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """A request id (the caller's X-Request-ID when it is a plain token, else a new one) on every
    log line and on the response; request metrics; one access log line per request."""
    given = request.headers.get(REQUEST_ID_HEADER, "")
    rid = given if _REQUEST_ID_OK.fullmatch(given) else uuid.uuid4().hex
    token = REQUEST_ID.set(rid)
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers[REQUEST_ID_HEADER] = rid
        return response
    finally:
        seconds = time.perf_counter() - t0
        route = _route(request)
        if route not in ("/metrics", "/healthz"):  # probes would drown the rest
            HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
            HTTP_SECONDS.labels(request.method, route).observe(seconds)
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "route": route,
                    "status": status,
                    "duration_ms": round(seconds * 1000, 1),
                },
            )
        REQUEST_ID.reset(token)
