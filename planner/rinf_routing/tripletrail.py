"""The only module that talks HTTP to TripleTrail (ADR 0006).

Everything else in the planner goes through the engine interfaces in engine/, which use this
client. Keep it thin: SPARQL query/update and the Graph Store protocol, nothing domain-specific.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import Settings


class TripleTrailError(RuntimeError):
    pass


class TripleTrail:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._s = settings
        self._client = client or httpx.AsyncClient(timeout=settings.request_timeout_s)

    def _url(self, dataset: str, path: str) -> str:
        base = self._s.tripletrail_url.rstrip("/") + self._s.tripletrail_base_path.rstrip("/")
        return f"{base}/{dataset}/{path.lstrip('/')}"

    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._s.tripletrail_token}"} if self._s.tripletrail_token else {}

    async def select(self, dataset: str, query: str) -> list[dict[str, Any]]:
        """Run a SPARQL SELECT and return the bindings as plain dicts of values."""
        r = await self._client.post(
            self._url(dataset, "query"),
            data={"query": query},
            headers={"Accept": "application/sparql-results+json", **self._auth()},
        )
        if r.status_code != 200:
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}")
        rows = r.json()["results"]["bindings"]
        return [{k: v.get("value") for k, v in row.items()} for row in rows]

    async def update(self, dataset: str, update: str) -> None:
        r = await self._client.post(self._url(dataset, "update"), data={"update": update}, headers=self._auth())
        if r.status_code not in (200, 204):
            raise TripleTrailError(f"{r.status_code}: {r.text[:500]}")

    async def healthy(self) -> bool:
        try:
            r = await self._client.get(self._s.tripletrail_url.rstrip("/") + self._s.tripletrail_base_path + "/health")
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    async def aclose(self) -> None:
        await self._client.aclose()
