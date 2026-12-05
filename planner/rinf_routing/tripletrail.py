"""The only module that talks HTTP to TripleTrail (ADR 0006).

Everything else in the planner goes through the engine interfaces in engine/, which use this
client. Keep it thin: SPARQL query/update and the Graph Store protocol, nothing domain-specific.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class TripleTrailError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class TripleTrail:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._s = settings
        self._client = client or httpx.AsyncClient(timeout=settings.request_timeout_s)

    def _url(self, *parts: str) -> str:
        # The planner calls TripleTrail directly, not through nginx: no /tt prefix. TripleTrail's
        # --base-path only changes the links it writes (its docs/guide/13-production.md).
        return "/".join([self._s.tripletrail_url.rstrip("/"), *(p.strip("/") for p in parts)])

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._s.tripletrail_token}"} if self._s.tripletrail_token else {}

    async def select(self, dataset: str, query: str, timeout: float | None = None) -> list[dict[str, Any]]:
        """Run a SPARQL SELECT and return the bindings as plain dicts of values.

        ``timeout`` (seconds) overrides the default for slow background work such as a network build.
        """
        r = await self._client.post(
            self._url(dataset, "query"),
            data={"query": query},
            headers={"Accept": "application/sparql-results+json", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code != 200:
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)
        rows = r.json()["results"]["bindings"]
        return [{k: v.get("value") for k, v in row.items()} for row in rows]

    async def construct(self, dataset: str, query: str, timeout: float | None = None) -> str:
        """Run a SPARQL CONSTRUCT and return the graph as N-Triples."""
        r = await self._client.post(
            self._url(dataset, "query"),
            data={"query": query},
            headers={"Accept": "application/n-triples", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code != 200:
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)
        return r.text

    async def shacl(self, dataset: str, shapes: str, timeout: float | None = None) -> str:
        """Validate the dataset against ``shapes`` (N-Triples, with their targets) and return the
        validation report as N-Triples."""
        r = await self._client.post(
            self._url(dataset, "shacl"),
            content=shapes.encode(),
            headers={"Content-Type": "application/n-triples", "Accept": "application/n-triples", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code != 200:
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)
        return r.text

    async def update(self, dataset: str, update: str, timeout: float | None = None) -> None:
        r = await self._client.post(
            self._url(dataset, "update"),
            data={"update": update},
            headers=self._auth(),
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code not in (200, 204):
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)

    async def put_graph(self, dataset: str, graph: str, turtle: str, timeout: float | None = None) -> None:
        """Replace one named graph with a Turtle document (Graph Store Protocol PUT)."""
        r = await self._client.put(
            self._url(dataset, "data"),
            params={"graph": graph},
            content=turtle.encode(),
            headers={"Content-Type": "text/turtle", **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code not in (200, 201, 204):
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)

    async def post_graph(
        self, dataset: str, graph: str, data: str, content_type: str = "text/turtle", timeout: float | None = None
    ) -> None:
        """Add a document to one named graph (Graph Store Protocol POST)."""
        r = await self._client.post(
            self._url(dataset, "data"),
            params={"graph": graph},
            content=data.encode(),
            headers={"Content-Type": content_type, **self._auth()},
            **({"timeout": timeout} if timeout else {}),
        )
        if r.status_code not in (200, 201, 204):
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}", r.status_code)

    async def healthy(self) -> bool:
        try:
            r = await self._client.get(self._url("$", "ready"))
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def aclose(self) -> None:
        await self._client.aclose()
