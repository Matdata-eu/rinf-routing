"""The only module that talks HTTP to TripleTrail (ADR 0006).

Everything else in the planner goes through the engine interfaces in engine/, which use this
client. Keep it thin: SPARQL query/update and the Graph Store protocol, nothing domain-specific.
"""

from __future__ import annotations

import math
import time
from typing import Any

import httpx

from .config import Settings
from .ops import TT_SECONDS


class TripleTrailError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TripleTrail:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._s = settings
        # Every call has a timeout (RR_TIMEOUT_S; a network build passes longer ones) and the
        # connections open at once are capped (#289).
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.request_timeout_s, connect=settings.tripletrail_connect_timeout_s),
            limits=httpx.Limits(max_connections=settings.tripletrail_max_connections),
        )

    def _url(self, *parts: str) -> str:
        # The planner calls TripleTrail directly, not through nginx: no /tt prefix. TripleTrail's
        # --base-path only changes the links it writes (its docs/guide/13-production.md).
        return "/".join([self._s.tripletrail_url.rstrip("/"), *(p.strip("/") for p in parts)])

    async def _send(self, operation: str, method: str, url: str, ok: tuple[int, ...], **kw: Any) -> httpx.Response:
        """One request, timed for the rr_tripletrail_request_seconds metric (#288); raises
        TripleTrailError unless the status is in ``ok``."""
        # TripleTrail stops a query or update after its default timeout (compose: 120 s, in
        # deploy/tripletrail-limits.json) unless the request asks for another, up to maxTimeout
        # (1800 s). Ask for what this call waits: a network build's MOVE of ~7M triples takes
        # minutes and was cut at 120 s on staging, so the build never finished; an API query
        # TripleTrail keeps running after the planner gave up stops at the planner's timeout.
        wait = kw.get("timeout") or self._s.request_timeout_s
        kw["params"] = {**kw.get("params", {}), "timeout": str(math.ceil(wait))}
        t0 = time.perf_counter()
        outcome = "unreachable"
        try:
            r = await self._client.request(method, url, **kw)
            outcome = "ok" if r.status_code in ok else "error"
        finally:
            TT_SECONDS.labels(operation, outcome).observe(time.perf_counter() - t0)
        if outcome == "error":
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)
        return r

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._s.tripletrail_token}"} if self._s.tripletrail_token else {}

    async def select(self, dataset: str, query: str, timeout: float | None = None) -> list[dict[str, Any]]:
        """Run a SPARQL SELECT and return the bindings as plain dicts of values.

        ``timeout`` (seconds) overrides the default for slow background work such as a network build.
        """
        r = await self._send(
            "query",
            "POST",
            self._url(dataset, "query"),
            (200,),
            data={"query": query},
            headers={"Accept": "application/sparql-results+json", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        rows = r.json()["results"]["bindings"]
        return [{k: v.get("value") for k, v in row.items()} for row in rows]

    async def construct(self, dataset: str, query: str, timeout: float | None = None) -> str:
        """Run a SPARQL CONSTRUCT and return the graph as N-Triples."""
        r = await self._send(
            "query",
            "POST",
            self._url(dataset, "query"),
            (200,),
            data={"query": query},
            headers={"Accept": "application/n-triples", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        return r.text

    async def shacl(self, dataset: str, shapes: str, timeout: float | None = None) -> str:
        """Validate the dataset against ``shapes`` (N-Triples, with their targets) and return the
        validation report as N-Triples."""
        r = await self._send(
            "shacl",
            "POST",
            self._url(dataset, "shacl"),
            (200,),
            content=shapes.encode(),
            headers={"Content-Type": "application/n-triples", "Accept": "application/n-triples", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        return r.text

    async def update(self, dataset: str, update: str, timeout: float | None = None) -> None:
        await self._send(
            "update",
            "POST",
            self._url(dataset, "update"),
            (200, 204),
            data={"update": update},
            headers=self._auth(),
            **({"timeout": timeout} if timeout else {}),
        )

    async def put_graph(self, dataset: str, graph: str, turtle: str, timeout: float | None = None) -> None:
        """Replace one named graph with a Turtle document (Graph Store Protocol PUT)."""
        await self._send(
            "data",
            "PUT",
            self._url(dataset, "data"),
            (200, 201, 204),
            params={"graph": graph},
            content=turtle.encode(),
            headers={"Content-Type": "text/turtle", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )

    async def post_graph(
        self, dataset: str, graph: str, data: str, content_type: str = "text/turtle", timeout: float | None = None
    ) -> None:
        """Add a document to one named graph (Graph Store Protocol POST)."""
        await self._send(
            "data",
            "POST",
            self._url(dataset, "data"),
            (200, 201, 204),
            params={"graph": graph},
            content=data.encode(),
            headers={"Content-Type": content_type, **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )

    async def healthy(self) -> bool:
        try:
            r = await self._client.get(self._url("$", "ready"))
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def aclose(self) -> None:
        await self._client.aclose()
