"""Single-user timings before the load stages (#323): where the time of one journey goes.

For Oslo S to Bergen (electric) and Antwerp to Milan, one cold request and then WARM sequential
ones, each with the planner's own stage timings (timings_ms): snap, the TripleTrail route search
per tier (route = all tiers in parallel), the Reporter (report: reading the tracks' data from
TripleTrail, parsing and evaluating), and the rest (total minus those). "wall" is measured on
the runner, so it includes the SSH tunnel's round trip; "total" is the planner's own.

    python3 tests/load/profile.py <planner url> <out dir> [warm runs, default 5]
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import locustfile  # noqa: E402

KEYS = ["oslo-bergen-electric", "antwerp-milan"]
STAGES = ["snap", "route", "report", "total"]


def main(host: str, out: Path, warm: int) -> None:
    locustfile._resolve(host)
    rows = []
    with httpx.Client(base_url=host, timeout=300) as c:
        for key in KEYS:
            for i in range(warm + 1):
                t0 = time.perf_counter()
                r = c.post("/api/journeys", json=locustfile.BODIES[key]).raise_for_status().json()
                wall = (time.perf_counter() - t0) * 1000
                rows.append(
                    {"key": key, "run": "cold" if i == 0 else "warm", "wall": round(wall, 1), **r.get("timings_ms", {})}
                )
    out.mkdir(parents=True, exist_ok=True)
    (out / "profile.json").write_text(json.dumps(rows, indent=1))
    lines = [
        "## Single user, stage timings (ms)",
        "",
        "| journey | run | wall | " + " | ".join(STAGES) + " | rest |",
        "|---|---|---|" + "---|" * (len(STAGES) + 1),
    ]
    for key in KEYS:
        for run in ("cold", "warm"):
            got = [r for r in rows if r["key"] == key and r["run"] == run]
            med = {k: statistics.median([g.get(k, 0) for g in got]) for k in ["wall", *STAGES]}
            rest = med["total"] - med["snap"] - med["route"] - med["report"]
            label = run if run == "cold" else f"warm (median of {len(got)})"
            lines.append(
                f"| {key} | {label} | {med['wall']:.0f} | "
                + " | ".join(f"{med[s]:.0f}" for s in STAGES)
                + f" | {rest:.0f} |"
            )
        tiers = sorted({k for r in rows for k in r if k.startswith("tier_")})
        warm_rows = [r for r in rows if r["key"] == key and r["run"] == "warm"]
        if tiers and warm_rows:
            lines.append(
                f"| {key} | warm, per tier | | "
                + ", ".join(f"{t} {statistics.median([r.get(t, 0) for r in warm_rows]):.0f}" for t in tiers)
                + " | | | | |"
            )
    (out / "profile.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 5)
