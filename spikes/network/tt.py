"""Small TripleTrail client for the network spikes: SPARQL query, update and timing."""

from __future__ import annotations

import time

import httpx


class TripleTrail:
    def __init__(self, base: str, dataset: str, token: str | None = None, timeout: float = 600):
        self.base = base.rstrip("/")
        self.dataset = dataset
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.Client(timeout=httpx.Timeout(timeout, connect=10), headers=headers)

    def select(self, query: str) -> list[dict[str, str]]:
        r = self.http.post(f"{self.base}/{self.dataset}/query", data={"query": query},
                           headers={"Accept": "application/sparql-results+json"})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:2000]}\n--- query ---\n{query}")
        return [{k: v["value"] for k, v in b.items()} for b in r.json()["results"]["bindings"]]

    def timed_select(self, query: str) -> tuple[list[dict[str, str]], float]:
        t0 = time.monotonic()
        rows = self.select(query)
        return rows, time.monotonic() - t0

    def update(self, update: str) -> None:
        r = self.http.post(f"{self.base}/{self.dataset}/update", data={"update": update})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:2000]}")

    def put_graph(self, graph: str, turtle: str) -> None:
        r = self.http.put(f"{self.base}/{self.dataset}/data", params={"graph": graph},
                          content=turtle.encode(), headers={"Content-Type": "text/turtle"})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:2000]}")
