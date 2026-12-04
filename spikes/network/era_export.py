"""Export every provider graph of ERA's rinf-plus repository as N-Triples, one file per graph.

Spike 1 and 2 (issues #15, #16) work on a local copy, as the app does. The RDF4J statements
endpoint streams a whole graph in one request; when ERA's proxy cuts a large graph off (seen
for Germany and France in TripleTrail's phase 0), the graph is exported again per predicate.

    python spikes/network/era_export.py --env prod --out data/prod
    python spikes/network/era_export.py --env prod --out data/prod --graph http://data.europa.eu/949/graph/0076

Writes `<out>/<graph id>.nt` and `<out>/manifest.json` (graph, triples, bytes, seconds, date).
Existing files are kept unless --force, so an interrupted export resumes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

ENDPOINTS = {
    "prod": "https://graph.data.era.europa.eu/repositories/rinf-plus",
    "uat": "https://graph.uat.data.test-era.europa.eu/repositories/rinf-plus",
}
UA = {"User-Agent": "rinf-routing-spike/0.1 (+https://github.com/Matdata-eu/rinf-routing)"}
PROVIDER_PREFIX = "http://data.europa.eu/949/graph/"


def client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=30), headers=UA, follow_redirects=True)


def retry(fn, what: str, attempts: int = 4):
    delay = 5
    for i in range(attempts):
        try:
            return fn()
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            if i == attempts - 1:
                raise
            print(f"  {what} failed ({e}), retrying in {delay}s", file=sys.stderr)
            time.sleep(delay)
            delay *= 3


def list_graphs(sparql: str) -> list[str]:
    def go():
        with client(120) as c:
            r = c.get(f"{sparql}/contexts", headers={"Accept": "application/sparql-results+json"})
            r.raise_for_status()
            return [next(iter(b.values()))["value"] for b in r.json()["results"]["bindings"]]

    return sorted(g for g in retry(go, "list graphs") if g.startswith(PROVIDER_PREFIX))


def graph_size(sparql: str, graph: str) -> int:
    def go():
        with client(120) as c:
            r = c.get(f"{sparql}/size", params={"context": f"<{graph}>"})
            r.raise_for_status()
            return int(r.text.strip())

    return retry(go, f"size {graph}")


def stream_to(c: httpx.Client, method: str, url: str, dest: Path, **kw) -> int:
    n = 0
    with c.stream(method, url, **kw) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                n += len(chunk)
    return n


def count_lines(path: Path) -> int:
    with path.open("rb") as f:
        return sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(1 << 20), b""))


def export_whole(sparql: str, graph: str, dest: Path) -> None:
    def go():
        with client(1800) as c:
            stream_to(c, "GET", f"{sparql}/statements", dest,
                      params={"context": f"<{graph}>", "infer": "false"},
                      headers={"Accept": "application/n-triples"})

    retry(go, f"export {graph}")


def export_per_predicate(sparql: str, graph: str, dest: Path) -> None:
    q = f"SELECT DISTINCT ?p WHERE {{ GRAPH <{graph}> {{ ?s ?p ?o }} }}"
    with client(600) as c:
        r = c.post(sparql, data={"query": q}, headers={"Accept": "application/sparql-results+json"})
        r.raise_for_status()
        preds = [b["p"]["value"] for b in r.json()["results"]["bindings"]]
    part = dest.with_suffix(".part")
    with dest.open("wb") as out:
        for p in preds:
            def go(p=p):
                with client(1800) as c:
                    stream_to(c, "GET", f"{sparql}/statements", part,
                              params={"context": f"<{graph}>", "pred": f"<{p}>", "infer": "false"},
                              headers={"Accept": "application/n-triples"})

            retry(go, f"export {graph} {p}")
            out.write(part.read_bytes())
    part.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", choices=sorted(ENDPOINTS), default="prod")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--graph", action="append", help="only these graphs (repeat)")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    sparql = ENDPOINTS[args.env]
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"graphs": {}}
    manifest.update(env=args.env, endpoint=sparql)

    graphs = args.graph or list_graphs(sparql)
    print(f"{len(graphs)} graphs")
    for g in graphs:
        dest = args.out / f"{g.rsplit('/', 1)[-1]}.nt"
        if dest.exists() and not args.force and g in manifest["graphs"]:
            continue
        expected = graph_size(sparql, g)
        t0 = time.monotonic()
        export_whole(sparql, g, dest)
        got = count_lines(dest)
        method = "statements"
        if got < expected:
            print(f"  {g}: {got} of {expected} triples, exporting per predicate")
            export_per_predicate(sparql, g, dest)
            got = count_lines(dest)
            method = "per predicate"
        manifest["graphs"][g] = {
            "file": dest.name, "triples": got, "expected": expected, "bytes": dest.stat().st_size,
            "seconds": round(time.monotonic() - t0, 1), "method": method,
            "exported": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        print(f"{g}: {got} triples, {manifest['graphs'][g]['seconds']} s")
        manifest_path.write_text(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
