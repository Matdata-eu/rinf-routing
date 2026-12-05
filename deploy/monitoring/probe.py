"""The outside probe of the public demo (#434): what a visitor needs works through the public URL.

    python deploy/monitoring/probe.py https://demo.example.org [--attempts 2] [--gap 60]

Checks, through the reverse proxy, TLS and nginx:
1. ``GET /api/health`` answers 200 with ``tripletrail: true``;
2. the first journey of ``data/warmup.json`` (Oslo S to Bergen, a public test train, no personal
   data): ``GET /api/places`` for both ends, then ``POST /api/journeys``, which must answer 200
   with at least one plan within 30 s.

A miss is retried after ``--gap`` seconds; the probe fails (exit 1) only after ``--attempts``
misses in a row, so one dropped request does not page anyone. Standard library only, so it
runs on any machine with Python 3.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WARMUP = Path(__file__).resolve().parents[2] / "data" / "warmup.json"
AGENT = "rinf-routing-probe/1"


def _call(url: str, body: dict | None = None, timeout: float = 30) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": AGENT, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def _place(base: str, env: str, name: str) -> str:
    q = urllib.parse.urlencode({"env": env, "q": name, "limit": 5})
    status, hits = _call(f"{base}/api/places?{q}")
    if status != 200 or not hits:
        raise RuntimeError(f"/api/places found no {name!r} ({status})")
    exact = [h for h in hits if (h.get("label") or "").casefold() == name.casefold()]
    return (exact or hits)[0]["iri"]


def check(base: str) -> list[str]:
    """What failed; empty when everything works."""
    status, health = _call(f"{base}/api/health", timeout=10)
    if status != 200 or not (health or {}).get("tripletrail"):
        return [f"/api/health answered {status}: {health}"]
    entry = json.loads(WARMUP.read_text())[0]
    env = entry.get("env", "prod")
    try:
        request = {
            "env": env,
            "origin": {"iri": _place(base, env, entry["origin"])},
            "destination": {"iri": _place(base, env, entry["destination"])},
            "trains": [entry["train"]],
        }
    except RuntimeError as e:
        return [str(e)]
    t0 = time.monotonic()
    status, plans = _call(f"{base}/api/journeys", request)
    seconds = time.monotonic() - t0
    found = (plans or {}).get("plans") if isinstance(plans, dict) else None
    if status != 200 or not found:
        return [f"POST /api/journeys {entry['origin']} to {entry['destination']} answered {status} in {seconds:.1f} s"]
    print(f"ok: health, places and {entry['origin']} to {entry['destination']} ({len(found)} plans, {seconds:.1f} s)")
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base", help="the demo's public URL, e.g. https://demo.example.org")
    ap.add_argument("--attempts", type=int, default=2)
    ap.add_argument("--gap", type=float, default=60)
    args = ap.parse_args()
    base = args.base.rstrip("/")
    for attempt in range(1, args.attempts + 1):
        try:
            failed = check(base)
        except (OSError, ValueError) as e:  # DNS, TLS, refused, timeout, not JSON
            failed = [f"{type(e).__name__}: {e}"]
        if not failed:
            return 0
        print(f"miss {attempt}/{args.attempts}: {'; '.join(failed)}", file=sys.stderr)
        if attempt < args.attempts:
            time.sleep(args.gap)
    return 1


if __name__ == "__main__":
    sys.exit(main())
