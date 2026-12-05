"""report.md from run.sh's results: per stage and request, p50, p95 and error rate (Locust's
stage-<n>_stats.csv), the peak memory and CPU per container (stats-<n>.tsv), and the first stage
where a single-train journey's p95 passes the 2 s budget (RINF-02, steady state)."""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

BUDGET_S = 2.0
UNITS = {"B": 1, "KiB": 2**10, "MiB": 2**20, "GiB": 2**30, "kB": 1e3, "MB": 1e6, "GB": 1e9}


def _bytes(s: str) -> float:
    m = re.match(r"([\d.]+)\s*([A-Za-z]+)", s.strip())
    return float(m.group(1)) * UNITS.get(m.group(2), 1) if m else 0.0


def stats(out: Path, n: str) -> list[dict]:
    p = out / f"stage-{n}_stats.csv"
    return list(csv.DictReader(p.open())) if p.exists() else []


def memory(out: Path, n: str) -> dict[str, tuple[float, float]]:
    peak: dict[str, tuple[float, float]] = {}
    p = out / f"stats-{n}.tsv"
    if not p.exists():
        return peak
    for line in p.read_text().splitlines():
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        _, name, mem, cpu = parts
        used = _bytes(mem.split("/")[0])
        pct = float(cpu.rstrip("%") or 0)
        old = peak.get(name, (0.0, 0.0))
        peak[name] = (max(old[0], used), max(old[1], pct))
    return peak


def unavailable(out: Path, n: str) -> dict[tuple[str, str], int]:
    """The 503 answers per request, from Locust's failures file (its Error names the status)."""
    p = out / f"stage-{n}_failures.csv"
    found: dict[tuple[str, str], int] = {}
    if not p.exists():
        return found
    with p.open(newline="") as f:
        for r in csv.DictReader(f):
            if "503" in r.get("Error", ""):
                k = (r["Method"], r["Name"])
                found[k] = found.get(k, 0) + int(r["Occurrences"])
    return found


def main() -> None:
    out, users = Path(sys.argv[1]), sys.argv[2:]
    print("# Load test results\n")
    print("Times in ms. Errors are failed requests (HTTP status >= 400 or no answer) over all requests; "
          "503 counts the requests the heavy-request cap or a TripleTrail timeout turned away.\n")
    broke = None
    for n in users:
        rows = [r for r in stats(out, n) if r["Name"] != "Aggregated"]
        agg = next((r for r in stats(out, n) if r["Name"] == "Aggregated"), None)
        print(f"## {n} users\n")
        if not rows:
            print("No results (the stage did not run).\n")
            continue
        busy = unavailable(out, n)
        print("| Request | Count | p50 | p95 | Max | Errors | 503 |")
        print("|---|--:|--:|--:|--:|--:|--:|")
        for r in sorted(rows, key=lambda r: r["Name"]):
            count, fails = int(r["Request Count"]), int(r["Failure Count"])
            err = f"{fails / count:.1%}" if count else "-"
            print(f"| {r['Type']} {r['Name']} | {count} | {r['50%']} | {r['95%']} | {float(r['Max Response Time']):.0f} | {err} | {busy.get((r['Type'], r['Name']), 0)} |")
            if r["Name"].startswith("journey ") and r["95%"] not in ("N/A", "") and float(r["95%"]) > BUDGET_S * 1000:
                broke = broke or n
        if agg:
            print(f"\nAll requests: {agg['Request Count']}, {float(agg['Requests/s']):.2f} per second, "
                  f"p50 {agg['50%']} ms, p95 {agg['95%']} ms, {agg['Failure Count']} failed.\n")
        peak = memory(out, n)
        if peak:
            print("| Container | Peak memory | Peak CPU |")
            print("|---|--:|--:|")
            for name, (mem, cpu) in sorted(peak.items()):
                print(f"| {name} | {mem / 2**30:.2f} GiB | {cpu:.0f} % |")
            print()
    print("## The 2 s budget\n")
    if broke:
        print(f"A single-train journey's p95 first passes {BUDGET_S:g} s at **{broke} users**.")
    else:
        print(f"No single-train journey's p95 passed {BUDGET_S:g} s at {', '.join(users)} users.")


if __name__ == "__main__":
    main()
